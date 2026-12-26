# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# macOS port by fbizot, https://github.com/fbizot/macrocky
"""
xtts_mlx.py -- XTTS-v2 on the GPU of a Mac, through MLX.

Why: with PyTorch (MPS), an M1 Pro synthesized the voice at 0.7x real time,
too slow to talk without gaps. The two networks that do the work, the GPT
(text -> sound codes, one at a time) and the HiFi-GAN decoder (-> sound), are
rewritten here for MLX, with the same weights and the same calculation. The
rest of XTTS (text, voices, chunks) stays the original code, on the CPU.

Second gain: while streaming, XTTS decodes everything again from the start of
the sentence for each new chunk. Here only the end is decoded, with enough
context (DECODE_MARGIN) to give the same sound.

    install(model)   replaces the two networks inside a loaded XTTS model
"""
import concurrent.futures
import types

import mlx.core as mx
import mlx.nn as nn
import numpy as np
import torch

import accel

# Decoder frames (256 samples each) of context before the first useful one:
# more than what the network can see on one side (~14), plus the 1024 samples
# (4 frames) XTTS cross-fades between two chunks.
DECODE_MARGIN = 20
CODES_AT_ONCE = 4    # codes computed per trip to the GPU thread
CACHE_STEP = 256     # the attention cache grows by this many positions


def _mx(tensor, dtype=mx.float32):
    return mx.array(tensor.detach().float().cpu().numpy()).astype(dtype)


class Gpt:
    """The GPT-2 of XTTS, with its attention cache. Batch of one."""

    def __init__(self, gpt, dtype=mx.float16):
        self.dtype = dtype
        self.dim, self.heads = gpt.model_dim, gpt.heads
        self.start, self.stop = gpt.start_audio_token, gpt.stop_audio_token
        self.max_codes = gpt.max_gen_mel_tokens
        w = lambda t: _mx(t, dtype)   # noqa: E731
        norm = lambda m: (w(m.weight), w(m.bias))   # noqa: E731
        # (transformers' Conv1D keeps its weights as (in, out))
        lin = lambda m: (w(m.weight), w(m.bias))   # noqa: E731
        self.layers = [types.SimpleNamespace(ln_1=norm(b.ln_1), qkv=lin(b.attn.c_attn), out=lin(b.attn.c_proj),
                                             ln_2=norm(b.ln_2), up=lin(b.mlp.c_fc), down=lin(b.mlp.c_proj))
                       for b in gpt.gpt.h]
        self.ln_f, self.final_norm = norm(gpt.gpt.ln_f), norm(gpt.final_norm)
        self.head = (w(gpt.mel_head.weight.T), w(gpt.mel_head.bias))
        self.codes, self.positions = w(gpt.mel_embedding.weight), w(gpt.mel_pos_embedding.emb.weight)
        mx.eval([vars(b) for b in self.layers], self.ln_f, self.final_norm, self.head, self.codes, self.positions)

    def _forward(self, x, cache, offset):
        """x (1, n, dim) -> hidden state of the last position (1, dim)."""
        n = x.shape[1]
        for i, b in enumerate(self.layers):
            h = mx.fast.layer_norm(x, *b.ln_1, 1e-5)
            q, k, v = (t.reshape(1, n, self.heads, -1).transpose(0, 2, 1, 3)
                       for t in mx.split(h @ b.qkv[0] + b.qkv[1], 3, axis=-1))
            end = offset + n
            if cache[i] is None or cache[i][0].shape[2] < end:
                room = (end // CACHE_STEP + 1) * CACHE_STEP
                old, cache[i] = cache[i], [mx.zeros((1, self.heads, room, k.shape[-1]), self.dtype) for _ in "kv"]
                if old is not None:
                    for new, o in zip(cache[i], old):
                        new[:, :, :offset] = o[:, :, :offset]
            cache[i][0][:, :, offset:end] = k
            cache[i][1][:, :, offset:end] = v
            a = mx.fast.scaled_dot_product_attention(
                q, cache[i][0][:, :, :end], cache[i][1][:, :, :end], scale=q.shape[-1] ** -0.5,
                mask="causal" if n > 1 else None)
            x = x + (a.transpose(0, 2, 1, 3).reshape(1, n, self.dim) @ b.out[0] + b.out[1])
            h = mx.fast.layer_norm(x, *b.ln_2, 1e-5)
            x = x + (nn.gelu_approx(h @ b.up[0] + b.up[1]) @ b.down[0] + b.down[1])
        return mx.fast.layer_norm(mx.fast.layer_norm(x[:, -1], *self.ln_f, 1e-5), *self.final_norm, 1e-5)

    def _logits(self, latent):
        return (latent @ self.head[0] + self.head[1]).astype(mx.float32)[0]

    @staticmethod
    def _sample(logits, seen, s):
        """Same filters, in the same order, as transformers: repetition,
        temperature, top k, top p."""
        logits = mx.where(seen, mx.where(logits < 0, logits * s["repetition_penalty"],
                                         logits / s["repetition_penalty"]), logits) / s["temperature"]
        k = min(int(s["top_k"]), logits.shape[0])
        best = mx.argpartition(-logits, k - 1)[:k]
        best = best[mx.argsort(-logits[best])]
        top = logits[best]
        probs = mx.softmax(top)
        top = mx.where(mx.cumsum(probs) - probs < s["top_p"], top, -mx.inf)
        return best[mx.random.categorical(top)]

    def stream(self, prefix, **settings):
        """(code, latent) one by one, the stop code included. prefix: voice and
        text embeddings (1, n, dim), numpy."""
        prefix = mx.array(prefix).astype(self.dtype)
        n = prefix.shape[1]
        cache = [None] * len(self.layers)
        # XTTS fills the prefix with code 1, which its repetition penalty sees
        seen = mx.zeros(self.codes.shape[0], mx.bool_)
        seen[mx.array([1, self.start])] = True
        first = (self.codes[self.start] + self.positions[0])[None, None]

        def step(x, offset, seen):
            latent = self._forward(x, cache, offset)
            code = self._sample(self._logits(latent), seen, settings)
            return code, latent
        code, latent = step(mx.concatenate([prefix, first], axis=1), 0, seen)
        mx.async_eval(code, latent)
        for i in range(1, self.max_codes + 1):
            # the next code is prepared while this one is read
            if i < self.max_codes:
                seen = mx.where(mx.arange(seen.shape[0]) == code, True, seen)
                following = step((self.codes[code] + self.positions[i])[None, None], n + i, seen)
                mx.async_eval(*following)
            value = code.item()
            yield value, np.array(latent.astype(mx.float32))
            if value == self.stop or i >= self.max_codes:
                return
            code, latent = following


class Decoder:
    """The HiFi-GAN of XTTS: frames (1, t, 1024) -> sound (t * 256)."""

    def __init__(self, gen):
        def conv(m, transpose=False):
            # PyTorch (out, in, width), or (in, out, width) transposed -> MLX (out, width, in)
            weight = m.weight.permute(1, 2, 0) if transpose else m.weight.permute(0, 2, 1)
            return types.SimpleNamespace(w=_mx(weight), b=None if m.bias is None else _mx(m.bias), stride=m.stride[0],
                                         padding=m.padding[0], dilation=m.dilation[0])
        self.pre, self.post = conv(gen.conv_pre), conv(gen.conv_post)
        self.cond, self.conds = conv(gen.cond_layer), [conv(c) for c in gen.conds]
        self.ups = [conv(u, transpose=True) for u in gen.ups]
        self.kernels = gen.num_kernels
        self.blocks = [[(conv(a), conv(b)) for a, b in zip(r.convs1, r.convs2)] for r in gen.resblocks]
        for c in [self.pre, self.post, self.cond, *self.conds, *self.ups, *(c for r in self.blocks for p in r for c in p)]:
            mx.eval(c.w, *([] if c.b is None else [c.b]))

    @staticmethod
    def _conv(x, c):
        y = mx.conv1d(x, c.w, stride=c.stride, padding=c.padding, dilation=c.dilation)
        return y if c.b is None else y + c.b

    def __call__(self, z, g):
        g = mx.array(g)
        x = self._conv(mx.array(z), self.pre) + self._conv(g, self.cond)
        for i, up in enumerate(self.ups):
            x = nn.leaky_relu(x, 0.1)
            x = mx.conv_transpose1d(x, up.w, stride=up.stride, padding=up.padding) + up.b + self._conv(g, self.conds[i])
            total = 0
            for block in self.blocks[i * self.kernels:(i + 1) * self.kernels]:
                y = x
                for a, b in block:
                    y = y + self._conv(nn.leaky_relu(self._conv(nn.leaky_relu(y, 0.1), a), 0.1), b)
                total = total + y
            x = total / self.kernels
        return np.array(mx.tanh(self._conv(nn.leaky_relu(x, 0.01), self.post))[0, :, 0])


class Engine:
    """Both networks, on a GPU thread of their own: MLX ties its queue to one
    thread, while Rocky speaks from a new thread for each reply."""

    def __init__(self, model):
        self._pool = concurrent.futures.ThreadPoolExecutor(1, thread_name_prefix="mlx-voice")
        self._pool.submit(self._load, model).result()
        self._frames = 0   # decoder frames of the sentence already turned into sound

    def _load(self, model):
        mx.set_cache_limit(accel.MLX_CACHE_MB * 2 ** 20)
        self.gpt = Gpt(model.gpt)
        self.decoder = Decoder(model.hifigan_decoder.waveform_decoder)

    def codes(self, prefix, settings):
        """Replaces GPT.get_generator: (code, latent) as PyTorch tensors."""
        self._frames = 0   # a new sentence
        gen = self.gpt.stream(prefix, **settings)

        def some():
            out = []
            for item in gen:
                out.append(item)
                if len(out) == CODES_AT_ONCE:
                    break
            return out
        try:
            while batch := self._pool.submit(some).result():
                for code, latent in batch:
                    yield torch.tensor([code]), torch.from_numpy(latent)
        finally:
            self._pool.submit(gen.close)

    def decode(self, frames, g):
        """Replaces the generator of HifiDecoder.forward. frames (1, 1024, t):
        those of the whole sentence so far. Returns the whole sound, but silent
        before the part XTTS has not used yet."""
        frames = frames.reshape(1, -1, frames.shape[-1])   # (XTTS drops the batch dimension)
        total = frames.shape[-1]
        start = max(0, self._frames - DECODE_MARGIN)
        self._frames = total
        z = frames[:, :, start:].transpose(1, 2).contiguous().numpy()
        wav = self._pool.submit(self.decoder, z, g.transpose(1, 2).contiguous().numpy()).result()
        out = np.zeros(total * 256, np.float32)
        out[start * 256:] = wav
        return torch.from_numpy(out)[None, None]


def install(model):
    """Replaces the two networks of a loaded XTTS model (on the CPU, fp32) and
    frees their PyTorch weights. Only streaming synthesis works afterwards
    (see voice_core.render_full)."""
    engine = Engine(model)
    gpt = model.gpt

    def compute_embeddings(cond_latents, text_inputs):
        text = torch.nn.functional.pad(text_inputs, (0, 1), value=gpt.stop_text_token)
        text = torch.nn.functional.pad(text, (1, 0), value=gpt.start_text_token)
        return torch.cat([cond_latents, gpt.text_embedding(text) + gpt.text_pos_embedding(text)], dim=1)

    def get_generator(fake_inputs, top_k=50, top_p=0.85, temperature=0.75, repetition_penalty=10.0, **_):
        return engine.codes(fake_inputs.float().numpy(), {"top_k": top_k, "top_p": top_p, "temperature": temperature,
                                                          "repetition_penalty": repetition_penalty})
    gpt.compute_embeddings, gpt.get_generator = compute_embeddings, get_generator
    # the frames are still computed by HifiDecoder.forward; only its network changes
    del model.hifigan_decoder.waveform_decoder
    object.__setattr__(model.hifigan_decoder, "waveform_decoder", lambda z, g=None: engine.decode(z, g))
    gpt.gpt_inference = None
    gpt.gpt.h = torch.nn.ModuleList()
    model.mlx = engine
    return model

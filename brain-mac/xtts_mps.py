# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# macOS port by fbizot, https://github.com/fbizot/macrocky
"""
xtts_mps.py -- XTTS through PyTorch on a Mac's GPU, when MLX is missing.
"""
import torch


def place_decoder(model):
    """Tries XTTS's HiFi-GAN decoder on the GPU with a dummy sentence. If
    Metal refuses it (macOS before 15.1, for instance) or returns garbage, it
    goes to the CPU, where it is small enough to keep up."""
    dec = model.hifigan_decoder
    decode = dec.forward
    dim = model.gpt.text_embedding.weight.shape[1]
    try:
        with torch.inference_mode():
            wav = decode(torch.randn(1, 20, dim, device=model.device),
                         g=torch.randn(1, model.args.d_vector_dim, 1, device=model.device))
            if torch.isfinite(wav).all().item():
                return
        reason = "invalid sound"
    except (RuntimeError, NotImplementedError) as e:
        reason = str(e).splitlines()[0]
    print(f"[init] XTTS decoder on the CPU ({reason})")
    dec.cpu()
    dec.forward = lambda latents, g=None: decode(latents.float().cpu(), g=None if g is None else g.float().cpu())

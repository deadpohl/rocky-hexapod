#!/bin/sh
# Télécharge ce que l'app embarque : la bibliothèque sherpa-onnx, l'écoute (Kroko) et la voix (Kyutai). Environ 250 Mo.
# Il faut ffmpeg, et python3 avec : pip install onnx sentencepiece numpy
set -e
cd "$(dirname "$0")"
B=https://github.com/k2-fsa/sherpa-onnx/releases/download
E=sherpa-onnx-streaming-zipformer-fr-kroko-2025-08-06
T=$(mktemp -d)
mkdir -p libs src/main/assets/ecoute
curl -fL -o libs/sherpa-onnx-1.13.8.aar $B/v1.13.8/sherpa-onnx-1.13.8.aar
curl -fL $B/asr-models/$E.tar.bz2 | tar xj -C "$T"
cp "$T/$E/encoder.onnx" "$T/$E/decoder.onnx" "$T/$E/joiner.onnx" "$T/$E/tokens.txt" src/main/assets/ecoute/
K=src/main/assets/voixk
mkdir -p $K/timbres "$T/k"
for f in bos_before_voice.npy flow_lm_flow_int8.onnx flow_lm_main_int8.onnx mimi_decoder_int8.onnx mimi_encoder.onnx text_conditioner.onnx tokenizer.model; do
    curl -fL -o "$T/k/$f" https://huggingface.co/stephvax/pocket-tts-onnx/resolve/main/onnx/french/$f
done
python3 outils/prepare-kyutai.py "$T/k" $K
sh outils/timbres.sh $K/timbres
rm -r "$T"

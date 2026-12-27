#!/bin/sh
# Télécharge ce que l'app embarque : la bibliothèque sherpa-onnx, l'écoute (Kroko) et les voix (Pierre et Kyutai). Environ 350 Mo.
# Il faut ffmpeg, et python3 avec : pip install onnx sentencepiece numpy
set -e
cd "$(dirname "$0")"
B=https://github.com/k2-fsa/sherpa-onnx/releases/download
E=sherpa-onnx-streaming-zipformer-fr-kroko-2025-08-06
V=vits-piper-fr_FR-upmc-medium
# Supertonic est facultatif : SUPERTONIC=1 ./recupere-modeles.sh
S=sherpa-onnx-supertonic-3-tts-int8-2026-05-11
T=$(mktemp -d)
mkdir -p libs src/main/assets/ecoute src/main/assets/voix
curl -fL -o libs/sherpa-onnx-1.13.8.aar $B/v1.13.8/sherpa-onnx-1.13.8.aar
curl -fL $B/asr-models/$E.tar.bz2 | tar xj -C "$T"
curl -fL $B/tts-models/$V.tar.bz2 | tar xj -C "$T"
cp "$T/$E/encoder.onnx" "$T/$E/decoder.onnx" "$T/$E/joiner.onnx" "$T/$E/tokens.txt" src/main/assets/ecoute/
cp "$T/$V/fr_FR-upmc-medium.onnx" src/main/assets/voix/voix.onnx
cp -R "$T/$V/tokens.txt" "$T/$V/espeak-ng-data" src/main/assets/voix/
if [ "$SUPERTONIC" = 1 ]; then
mkdir -p src/main/assets/voix10
curl -fL $B/tts-models/$S.tar.bz2 | tar xj -C "$T"
cp "$T/$S/"*.onnx "$T/$S/tts.json" "$T/$S/"*.bin src/main/assets/voix10/
fi
K=src/main/assets/voixk
mkdir -p $K/timbres "$T/k"
for f in bos_before_voice.npy flow_lm_flow_int8.onnx flow_lm_main_int8.onnx mimi_decoder_int8.onnx mimi_encoder.onnx text_conditioner.onnx tokenizer.model; do
    curl -fL -o "$T/k/$f" https://huggingface.co/stephvax/pocket-tts-onnx/resolve/main/onnx/french/$f
done
python3 outils/prepare-kyutai.py "$T/k" $K
sh outils/timbres.sh $K/timbres
rm -r "$T"

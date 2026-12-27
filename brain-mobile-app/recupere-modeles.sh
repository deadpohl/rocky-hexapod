#!/bin/sh
# Télécharge ce que l'app embarque : la bibliothèque sherpa-onnx, l'écoute (Kroko) et la voix (Pierre). Environ 190 Mo.
set -e
cd "$(dirname "$0")"
B=https://github.com/k2-fsa/sherpa-onnx/releases/download
E=sherpa-onnx-streaming-zipformer-fr-kroko-2025-08-06
V=vits-piper-fr_FR-upmc-medium
T=$(mktemp -d)
mkdir -p libs src/main/assets/ecoute src/main/assets/voix
curl -fL -o libs/sherpa-onnx-1.13.8.aar $B/v1.13.8/sherpa-onnx-1.13.8.aar
curl -fL $B/asr-models/$E.tar.bz2 | tar xj -C "$T"
curl -fL $B/tts-models/$V.tar.bz2 | tar xj -C "$T"
cp "$T/$E/encoder.onnx" "$T/$E/decoder.onnx" "$T/$E/joiner.onnx" "$T/$E/tokens.txt" src/main/assets/ecoute/
cp "$T/$V/fr_FR-upmc-medium.onnx" src/main/assets/voix/voix.onnx
cp -R "$T/$V/tokens.txt" "$T/$V/espeak-ng-data" src/main/assets/voix/
rm -r "$T"

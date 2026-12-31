#!/bin/sh
# Prépare le timbre de remplacement (Estelle) : 12 s de son, plus aigu. Il faut ffmpeg.
# Enregistrements : https://huggingface.co/kyutai/tts-voices (Estelle : CC0).
set -e
C=$1
T=$(mktemp -d)
R=https://huggingface.co/kyutai/tts-voices/resolve/main
timbre() {
    curl -fsL -o "$T/x.wav" "$R/$1"
    ffmpeg -v error -y -i "$T/x.wav" -t 12 -af "aresample=48000,asetrate=48000*$2,aresample=24000,atempo=1/$2,loudnorm=I=-20:TP=-2,aresample=24000" -ac 1 -f s16le "$C/$3.pcm"
}
E=unmute-prod-website/developpeuse-3.wav
timbre $E 1.15 estelle_jeune
rm -r "$T"

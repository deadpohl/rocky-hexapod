#!/bin/sh
# Prépare les timbres de référence des voix Kyutai : 12 s de son, plus aiguës pour les voix jeunes. Il faut ffmpeg.
# Enregistrements : https://huggingface.co/kyutai/tts-voices (Estelle : CC0 ; cml-tts/fr : CC BY 4.0, jeu CML-TTS).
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
L=cml-tts/fr
timbre $L/577_394_000070-0001_enhanced.wav 1.0001 posee
rm -r "$T"

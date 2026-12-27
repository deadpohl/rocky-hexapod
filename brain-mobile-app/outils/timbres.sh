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
timbre $E 1.0001 estelle
timbre $E 1.15 estelle_jeune
timbre $E 1.25 enfant1
timbre $E 1.35 enfant2
L=cml-tts/fr
timbre $L/10179_11051_000005-0001_enhanced.wav 1.0001 claire
timbre $L/3267_1902_000075-0001_enhanced.wav 1.0001 vive
timbre $L/12080_11650_000047-0001_enhanced.wav 1.0001 douce
timbre $L/577_394_000070-0001_enhanced.wav 1.0001 posee
timbre $L/928_486_000075-0001_enhanced.wav 1.45 garcon1
timbre $L/4724_3731_000031-0001_enhanced.wav 1.6 garcon2
rm -r "$T"

# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
voices.py -- Try voices for Rocky, WITHOUT playing anything: each voice says
the same sentence into a file logs/voices/<voice>.wav, for you to listen to.

Possible voices: the 58 "studio" voices shipped with XTTS-v2 (all speak
French), or a clip of your voice / of a character (.wav file).

Usage:
    .venv-tts\\Scripts\\python voices.py --list
    .venv-tts\\Scripts\\python voices.py --page                           # all of them, + a page to open
    .venv-tts\\Scripts\\python voices.py --voices "Damien Black,Viktor Eka"
    .venv-tts\\Scripts\\python voices.py --voices mon_extrait.wav --text "Bonjour ami !"

Then, to talk with Rocky in one of these voices:
    .venv-tts\\Scripts\\python rocky_voice.py --mode fr --speaker-wav "builtin:Damien Black"
"""
import argparse
import os
import re

os.environ.setdefault("COQUI_TOS_AGREED", "1")

import soundfile as sf

import voice_core as vc
from rocky_speak import rocky_line

TEXT_FR = ("Ami ! Tu es revenu. Bien bien bien. Cette machine, beaucoup de boutons, question ? "
           "Moi pas comprendre. On trouve ensemble.")
OUT_DIR = os.path.join(vc.SCRIPT_DIR, "logs", "voices")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true", help="list the studio voices and exit")
    ap.add_argument("--voices", default=None,
                    help="comma-separated studio voices, or .wav files (default: all studio voices)")
    ap.add_argument("--text", default=TEXT_FR)
    ap.add_argument("--language", default="fr")
    ap.add_argument("--speed", type=float, default=0.9, help="speech rate (1.0 = normal; 0.9 by default, calmer)")
    ap.add_argument("--page", action="store_true",
                    help="also write logs/voices/index.html: all rendered voices, to listen to in the browser")
    ap.add_argument("--tts-temperature", type=float, default=0.65)
    args = ap.parse_args()

    tts = vc.TTS("tts_models/multilingual/multi-dataset/xtts_v2")
    names = list(tts.synthesizer.tts_model.speaker_manager.speakers)
    if args.list:
        print("\n".join(names))
        return
    model = tts.to("cuda").synthesizer.tts_model
    settings = vc.tts_settings(model, args)
    wanted = [v.strip() for v in args.voices.split(",")] if args.voices else names
    os.makedirs(OUT_DIR, exist_ok=True)
    text = rocky_line(args.text, True, args.language) if args.language in ("fr", "en") else args.text
    print(f"sentence: {text}")
    for v in wanted:
        source = v if v.lower().endswith(".wav") else vc.BUILTIN_PREFIX + v
        if not vc.voice_exists(source) or (not v.lower().endswith(".wav") and v not in names):
            print(f"  ?? {v}: unknown voice (--list)")
            continue
        voice = vc.load_voice(model, source)[:2]
        audio = vc.render_full(model, voice, text, args.language, settings, 0.35)
        out = os.path.join(OUT_DIR, re.sub(r"[^\w-]+", "_", os.path.splitext(os.path.basename(v))[0]) + ".wav")
        sf.write(out, audio, vc.TTS_RATE)
        print(f"  {v:24s} -> {out} ({len(audio) / vc.TTS_RATE:.1f}s)")
    print(f"\nListen to them in: {OUT_DIR}")
    if args.page:
        print(f"Page: {write_page(text, names, args.speed)}")


def write_page(text, names, speed):
    """One row per rendered voice (studio or clip), audio player + the command
    to start Rocky with it. Local page, opened in the browser."""
    import html
    rows = []
    for f in sorted(os.listdir(OUT_DIR)):
        if not f.endswith(".wav"):
            continue
        stem = f[:-4]
        name = next((n for n in names if re.sub(r"[^\w-]+", "_", n) == stem), None)
        arg = f'builtin:{name}' if name else os.path.join(OUT_DIR, f)
        rows.append(f"<tr><td>{html.escape(name or stem)}</td><td><audio controls preload=\"none\" src=\"{f}\"></audio>"
                    f"</td><td><code>--speaker-wav \"{html.escape(arg)}\" --speed {speed}</code></td></tr>")
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Voices for Rocky</title>
<style>body{{font-family:system-ui,sans-serif;margin:16px;background:#111;color:#eee}}
table{{border-collapse:collapse;width:100%}}td{{padding:6px 8px;border-bottom:1px solid #333}}
code{{font-size:12px;color:#9cf}}audio{{height:32px}}</style></head><body>
<h1>Voices for Rocky ({len(rows)})</h1><p>Sentence: <em>{html.escape(text)}</em> -- speed {speed}</p>
<table>{''.join(rows)}</table></body></html>"""
    path = os.path.join(OUT_DIR, "index.html")
    with open(path, "w", encoding="utf-8", newline="\n") as fp:
        fp.write(page)
    return path


if __name__ == "__main__":
    main()

<!-- Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_) -->
<!-- SPDX-License-Identifier: CC-BY-NC-4.0 -->
# 02. Talking with Rocky

*Brain guide: part 3, the AI brain. Optional and experimental; the robot works without it.*

Goal: a conversation with Rocky, with the robot moving on its own.

Remember: **you talk to the PC's microphone**, the voice comes out of a
speaker (the robot's, or the PC's).

## Steps

1. Robot on, `main_serial.py` running, robot **standing**.
2. Start `Rocky.bat` (French) or `Rocky_EN.bat` (English) on the PC.
3. **Hand over control:** hold **L1** and press **B** on the gamepad. It is
   refused if the robot is lying down or if the PC heartbeat is missing.
   Hold L1 and press **Y** instead to start a fresh session (Rocky forgets
   the conversation).
4. Say **"Rocky"** and talk. The session stays open for 30 s after each
   exchange (`--session-timeout`); when he speaks up on his own, you can
   answer for 15 s without his name (`--follow-up`). `--wake always` makes
   him answer everything.
5. **Ask what he sees:** press **X** on the gamepad while he drives: he
   describes what his camera sees right now and keeps control (in manual
   mode X is still the crossing hold).
6. **Take control back:** **A** is STOP (he stops dead for 3 s but keeps
   talking); any other button gives you manual control; pushing a stick
   overrides him while you drive.

## Another name

Say "Rocky, maintenant tu t'appelles Caillou" (or "your new name is ..."), or
write `ROCKY_NAME=Caillou` in `brain/settings.conf` (the extended simulator
does it too), then restart him. One word of 2 to 20 letters; two or three
clear syllables are heard best. He keeps answering to "Rocky" as well, in case
the new name is misheard.

## Language modes

| `--mode` | You speak | Rocky answers |
|---|---|---|
| `fr` (`Rocky.bat`) | French | French |
| `en` (`Rocky_EN.bat`) | English | English |
| `mix` (default of `rocky_voice.py`) | French | English |

Rocky works very well in both French and English (wake word, prompts and
voice in both languages). He speaks in his own broken style (rewritten
by `brain/rocky_speak.py`), with a built-in XTTS-v2 studio voice
(`--speaker-wav "builtin:<name>"` to change it; `brain/voices.py --page`
renders samples of all of them).

## What he can do

Everything below can be switched off in `brain/features.txt` (`name = off`,
then restart) or for one session with `--off name1,name2`.

- **Body:** breathes before speaking (`inspiration`), raises his nose to
  see you (`nose_up`), turns toward your face (`body_follows`), nods
  (`nods`), leans back if you get too close (`personal_space`), copies
  your head tilt (`imitation`), finds you when you leave the frame
  (`follow_offscreen`), startles at sudden noises (`startle`), examines
  what you show him (`examine`), laughs with you (`laugh`), waves back
  (`wave_back`), repeats a rhythm you tap (`rhythm`).
- **Eyes:** look at what he looks at, look up when thinking, follow
  movement, react to your words, wink, turn into an equalizer with music.
- **Music:** reacts and dances (`dance`).
- **Initiative:** comments on scene changes, describes new things like an
  alien engineer, looks around when nobody talks, gets impatient when
  ignored, goes to look at a new object.
- **Requests:** timers (`timer`), photos (`photo`, saved under
  `VIDEOS_DIR`), louder or slower voice, the time and date, look at a known
  person, hide and seek, "make your bored face".
- **Objects:** remembers objects you show him and can walk to one
  (`go_to`).
- **Recognition:** your face (`brain/faces.py`) and your voice
  (`known_voice`).

## Useful options

| Option | Effect |
|---|---|
| `--mic <name>` | Microphone (see `--list-devices`) |
| `--voice-out robot/pc` | Where the voice plays |
| `--no-initiative` | He only talks when you talk to him |
| `--forget` / `--no-memory` | Clear his memory / a session without memory |
| `--no-faces` | No face recognition |
| `--off a,b` | Switch features off for this session |
| `--check` | Preflight check, then exit |


## Check it works

- L1 + B: the eye changes and Rocky greets you.
- "Rocky, what do you see?": he describes the scene and may point with a
  front leg.
- X: Rocky describes what he sees, and still has control.
- A: the robot stops at once, Rocky keeps talking.
- Close Rocky on the PC: about 8 s later the robot is back under manual
  control.

> **Stuck?** Give this repository's address to your favorite AI assistant and let it guide you: the code and the docs are all in here.

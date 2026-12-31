# Rocky's brain, on an Android phone

Talk to Rocky through your phone: it listens, thinks and speaks by itself, without internet and without a PC, and drives the
robot over Wi-Fi. **It speaks French only, for now.** Experimental, made for a Pixel 8. Full guide, in French: [LISEZMOI.md](LISEZMOI.md).

## Build and install

You need the Android SDK 36, Java 21, Gradle 8.14 and Python 3 with `pip install onnx sentencepiece numpy`.

```bash
cd brain-mobile-app
./recupere-modeles.sh                          # speech, voice and face models, about 250 MB
gradle testReleaseUnitTest assembleRelease     # build/outputs/apk/release/
```

1. Install the APK (about 340 MB). Without your own key (`-Pcle=key.p12 -PmotDePasse=...`, alias `essai`), it is signed with the debug key.
2. In the app, download the model on Wi-Fi: 2.5 GB, once (« Télécharger le modèle »).
3. Unplug the phone, wake him up (« Réveiller »), touch the button and speak.

## Connect it to the robot

Phone and robot on the same Wi-Fi: « Relier un robot », then « Chercher », or type the address. It uses the robot's own ports and
commands (8000, 8080, 8091); nothing changes in `robot/`.

- The on-screen sticks work at once, like the remote on the web page. Hold the phone sideways.
- For gestures and moves asked by voice, first hand over control as for your brain: L1+B (K in the extended simulator).
- **Not tried with a real robot.** For a first try, keep him on a stand, legs in the air, with the emergency stop at hand. He sees
  neither stairs nor small obstacles.

## Battery

The microphone is open only when you touch the button. The app stops at 38 °C, under 10 % of battery, or when the phone is
plugged in. Measured on the Pixel 8, on 44 exchanges with version 0.4: first sound after 1.9 s, 32 J per exchange, 2.2 % of the battery in all.

## Licenses

- `Oeil.kt` reuses the shapes of `robot/display/` (PolyForm Noncommercial 1.0.0); the icon comes from the 3D models (CC BY-NC-SA 4.0).
- `rocky.pcm` is 9 s of synthetic speech made with XTTS-v2 and its "Adde Michal" voice, which the French voice imitates: Coqui Public
  Model License, non-commercial. Without this file, the app uses another voice (Estelle, CC0).
- Models and libraries: the table in [LISEZMOI.md](LISEZMOI.md#ce-quil-y-a-dedans). To settle before giving out a built app: sherpa-onnx
  contains espeak-ng (GPL 3), and the exact license of the Kroko speech model.

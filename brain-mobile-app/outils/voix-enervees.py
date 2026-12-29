"""Fabrique les timbres du paysan. Usage : python voix-enervees.py dossier-des-clips dossier-des-timbres
Clips : Common Voice 22, français (CC0). Il faut ffmpeg, numpy et pyworld."""
import subprocess, sys
import numpy as np, pyworld as pw

SR = 24000
CLIPS = {1: range(39806666, 39806671), 2: [39558199, 39558200, 39558202, 39558203, 39558204]}
# hauteur, ampleur de la mélodie, vitesse, tension : énervé, puis furieux
REGLAGES = {1: [(1.2, 1.5, 1.15, 1), (1.35, 2, 1.25, 1)], 2: [(1.2, 1.5, 1.2, 1), (1.4, 2, 1.3, 1)]}

def lit(f):
    b = subprocess.run(["ffmpeg", "-v", "error", "-i", f, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(b, np.float32)
    i = np.where(np.abs(x) > .03 * np.abs(x).max())[0]
    x = x[max(0, i[0] - 1200):i[-1] + 1200]
    return np.concatenate([x / np.abs(x).max() * .6, np.zeros(3000, np.float32)])

def fache(x, haut, ample, vite, tension):
    x = x.astype(np.float64)
    f, t = pw.harvest(x, SR, 65, 420)
    sp, ap = pw.cheaptrick(x, f, t, SR), pw.d4c(x, f, t, SR)
    v = f > 0
    m = np.exp(np.log(f[v]).mean())
    f[v] = (m * haut * np.exp(np.log(f[v] / m).clip(-.7, .7) * ample)).clip(70, 420)
    k = np.linspace(0, SR / 2, sp.shape[1])
    sp = sp * 10 ** (tension * np.interp(k, [0, 500, 1500, 3500, 5000, 12000], [-3, -1, 3, 6, 4, 0]) / 10)
    y = pw.synthesize(f, sp, ap, SR, 5.0 / vite)
    y = np.tanh(2.2 * y / np.abs(y).max())
    return y / np.abs(y).max() * .7

def ecrit(nom, x):
    (x[:SR * 12] * 32767).astype("<i2").tofile(f"{sys.argv[2]}/{nom}.pcm")

for v, clips in CLIPS.items():
    x = np.concatenate([lit(f"{sys.argv[1]}/common_voice_fr_{c}.mp3") for c in clips])[:SR * 14]
    ecrit(f"paysan_{v}_calme", x)
    for i, r in enumerate(REGLAGES[v]):
        ecrit(f"paysan_{v + 2 * i}", fache(x, *r))

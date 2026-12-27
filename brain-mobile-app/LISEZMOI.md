# Brain de poche

App Android d'essai : on parle au téléphone en français, il répond, sans internet. Prévue pour un Pixel 8.
Code écrit de zéro, sans rien reprendre du code de Rocky.

**État : expérimental.** Essayée sur un Pixel 8 le 27 décembre 2026 : conversation jugée assez fluide et phrases bien
comprises. Vitesse, chauffe et consommation n'ont pas encore été relevées. Pas encore reliée au robot ni au simulateur.

## Installer

1. Construisez l'app (plus bas), mettez l'APK (390 Mo) sur le téléphone et ouvrez-le. Android demande d'autoriser
   l'installation depuis cette source : acceptez, puis retirez l'autorisation ensuite si vous voulez.
2. En Wi-Fi, appuyez sur « Télécharger le modèle » (2,5 Go, prévoir 3,5 Go libres). Le téléphone peut être branché.
3. Débranchez-le. « Réveiller », puis gardez le bouton appuyé en parlant.

Le premier réveil est plus long : un fichier de travail (0,8 Go) est préparé, une seule fois.
Permissions : le micro (au premier appui) et internet (pour ce téléchargement). Désinstaller l'app efface tout.

Le bouton « Voix » change la voix. Les nombres sont écrits en lettres avant d'être lus (`Lettres.kt`).

## Ce qui protège la batterie

- Le micro n'est ouvert que pendant l'appui. Écran noir, rien en arrière-plan.
- Quitter l'app, ou deux minutes sans parler, retire le modèle de la mémoire.
- Arrêt à 38 °C de batterie (reprise à 36 °C), ou si Android signale une chauffe.
- Arrêt sous 25 % de batterie, ou si le téléphone est branché.
- Une séance : 5 points de batterie ou 15 minutes de travail au plus.

« Copier le bilan » donne la vitesse, la mémoire, l'énergie et la température de chaque échange, avec vos questions.

## Ce qu'il y a dedans

| Rôle | Choix | Licence |
|---|---|---|
| Réflexion | Gemma 4 E2B, avec LiteRT-LM 0.21.0, sur le processeur | Apache 2.0 |
| Écoute | Kroko français, avec sherpa-onnx 1.13.8 (Apache 2.0) | voir https://huggingface.co/Banafo/Kroko-ASR |
| Voix 1 | Piper, « Pierre » (UPMC), la plus légère | CC BY-SA 4.0 |
| Voix 2 | [Supertonic 3](https://huggingface.co/Supertone/supertonic-3), cinq femmes et cinq hommes, environ trois fois plus de calcul. Facultatif : sans le dossier `voix10`, l'app fait 145 Mo de moins | OpenRAIL-M |
| Voix 3 | [Pocket TTS français](https://huggingface.co/kyutai/pocket-tts) de Kyutai, export ONNX de [stephvax](https://huggingface.co/stephvax/pocket-tts-onnx), environ huit fois plus de calcul que Pierre | CC BY 4.0 |
| Timbres de la voix 3 | [kyutai/tts-voices](https://huggingface.co/kyutai/tts-voices), voix d'adultes, rendues plus aiguës pour les voix jeunes | Estelle : CC0 ; autres : CC BY 4.0 (CML-TTS) |
| Voix « Rocky » | imite une phrase dite par la voix d'origine de Rocky (Adde Michal, XTTS-v2). Ces timbres ne sont pas dans le dépôt ; sans eux, l'app se construit sans ces deux voix | [CPML](https://huggingface.co/coqui/XTTS-v2) : non commercial |
| Prononciation de Pierre | espeak-ng, inclus dans sherpa-onnx | GPL 3 : à revoir avant de distribuer l'app |
| Calculs simples | `Calcul.kt` : le modèle se trompe sur 7 fois 8 | |

Le processeur, car LiteRT-LM a des pannes signalées avec la puce graphique des Pixel 8
([1850](https://github.com/google-ai-edge/LiteRT-LM/issues/1850), [1860](https://github.com/google-ai-edge/LiteRT-LM/issues/1860)).

## Construire

SDK Android 36, Java 21, Gradle 8.14 : `./recupere-modeles.sh`, puis
`gradle testReleaseUnitTest assembleRelease`.
Pour signer avec sa propre clé (alias `essai`) : `-Pcle=chemin.p12 -PmotDePasse=...`.
Gardez la même clé : une autre obligerait à désinstaller, donc à tout retélécharger.

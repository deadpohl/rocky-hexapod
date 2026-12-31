# Rocky's brain

(Appelée « Brain de poche » jusqu'à la 2.2.)

App Android d'essai : on parle au téléphone en français, il répond, sans internet, et il fait bouger le robot ou le
simulateur étendu par le Wi-Fi. Prévue pour un Pixel 8.
Code écrit de zéro, sauf l'œil (`Oeil.kt`), qui reprend les formes et les réglages de `robot/display/` (PolyForm Noncommercial 1.0.0), et l'icône,
tirée des modèles 3D (CC BY-NC-SA 4.0).

**État : expérimental.** Essayée sur un Pixel 8 le 27 décembre 2026, reliée au simulateur étendu, avec la 0.4.x : 44 échanges,
premier son en 1,9 s en moyenne (2,3 au plus), 18,5 jetons/s, 32 J par échange, soit 2,2 % de batterie en tout.
La batterie est passée de 31,8 à 35,1 °C. Mémoire : 2,1 Go. Pas encore essayée avec un vrai robot.

## Installer

1. Construisez l'app (plus bas), mettez l'APK (300 Mo) sur le téléphone et ouvrez-le. Android demande d'autoriser
   l'installation depuis cette source : acceptez, puis retirez l'autorisation ensuite si vous voulez.
2. En Wi-Fi, appuyez sur « Télécharger le modèle » (2,5 Go, prévoir 3,5 Go libres). Le téléphone peut être branché.
3. Débranchez-le. « Réveiller », puis touchez le bouton et parlez : il répond au silence. Ou gardez-le appuyé en parlant.

Le premier réveil est plus long : un fichier de travail (0,8 Go) est préparé, une seule fois.
Permissions : le micro (au premier appui) et internet (pour ce téléchargement). Désinstaller l'app efface tout.

« Options », puis « Voix » change la voix. Les nombres sont écrits en lettres avant d'être lus (`Lettres.kt`).

## Le relier au robot ou au simulateur

1. Sur l'ordinateur : `python sim/extended/run.py --lan` (ou `Simulator.command --lan`), sur le même Wi-Fi que le téléphone.
   Il n'y a pas de mot de passe : seulement sur un réseau de confiance.
2. Dans l'app : « Relier un robot », puis « Chercher », ou tapez l'adresse affichée par le simulateur.
3. « Se lever ». Téléphone couché, les manettes le conduisent tout de suite, comme celle du robot.
4. Pour qu'il bouge de lui-même, donnez-lui la main : touche K dans la page `/sim`, ou L1+B sur la manette. Le robot refuse
   sinon les gestes et les déplacements demandés à la voix.

## L'écran

- **Son œil** est le même que sur le robot (`Oeil.kt`, `VueOeil.kt`). Relié au simulateur étendu, l'app dessine exactement ce que montre l'écran rond simulé :
  il envoie chaque nouveau dessin sur `/sim/eye` (branche `full-test`), et rien quand l'œil ne bouge pas. Un vrai robot n'envoie pas son œil : l'app l'anime alors elle-même, avec les
  mêmes formes et d'après les mêmes ordres ; seuls les coups d'œil au hasard ne tombent pas au même moment.
- **Couché** : une manette (marcher et tourner) ou deux (marcher dans toutes les directions, tourner), au choix dans les options.
- **« Œil »** cache tout le reste : toucher l'écran lui parle.
- **L'effet hologramme** suit l'inclinaison du téléphone, comme si l'œil était au fond d'un tube. Il s'éteint dans les options.
- **« Options »** réunit le caractère, la voix, les manettes, les expressions à essayer, la curiosité, le micro et le son du robot, ce qu'il retient et le bilan. Tout en bas, « Qui m'a fabriqué ? » ouvre
  les crédits (`Credits.kt`) ; il répond aussi quand on le lui demande à voix haute.

Les gestes se lancent par le bouton « Gestes », même sans réveiller le modèle, ou à la voix : « danse », « tourne à gauche », « dis
bonjour », « tape du pied », « montre tes muscles », « lève-toi », « stop »... Ils sont reconnus par le code (`Ordres.kt`).
« Stop » arrête la marche et la danse ; une emote commencée va jusqu'au bout. « Couper les moteurs » (dans « Gestes ») les coupe : il tombe.

Dit autrement, un déplacement est traduit en ordre par le modèle (`Plans.CONSIGNE`). « Va vers elle », « oui » ou « recommence »
reprennent le dernier objet. S'il prétend bouger sans le faire, l'app remplace sa phrase. Le bilan note ses réponses et ses trajets.

Les ordres s'enchaînent : « tourne à gauche, avance et décris ce que tu vois ». Pour « va vers la balle jaune », « viens vers moi »
ou « cherche la porte » (sans avancer), il prend une image, demande au modèle où est l'objet, tourne ou avance un peu, et
recommence jusqu'à 35 cm (`Pilote.kt`, deux minutes au plus). « Stop » ou le gros bouton l'arrête. **Il ne voit ni les marches ni les
petits obstacles : à n'essayer qu'au sol, sous surveillance.** Réglé dans le simulateur ; un vrai robot demandera un réglage.

« Options », « Sa voix sort » choisit où sort la voix : le robot (port 8091) ou le téléphone. Si le robot ne la prend pas, elle sort du
téléphone. L'œil montre s'il écoute, réfléchit ou parle. Le micro est encore celui du téléphone : le protocole actuel
([docs/protocol.md](https://github.com/fbizot/macrocky/blob/full-test/docs/protocol.md)) n'a pas de micro côté robot.

## Ce qu'il voit

« Qu'est-ce que tu vois ? », « regarde mon dessin », « c'est quoi ça ? » : l'app prend une seule image de la caméra du robot
(port 8080), la montre dans la conversation et la donne au modèle. Rien n'est filmé en continu, et l'image n'est pas enregistrée.
Dans le simulateur, la page `/sim` doit être ouverte : c'est elle qui filme, dans la pièce virtuelle ou avec la webcam.
L'image compte pour 70 jetons, le plus petit budget du modèle. Sur le Pixel 8, il commence à répondre en 2,1 s en
moyenne (six images), pour environ 50 J par échange.

« Options », puis « Curiosité » (éteinte au départ) : il regarde de lui-même après un déplacement, puis toutes les vingt secondes.
L'image est d'abord comparée aux six dernières, sans le modèle, qui ne sert que si elle est nouvelle. Quand rien n'a changé et
qu'il a la main, il tourne la tête d'un côté puis de l'autre, sans quitter sa place. Il s'en souvient pour la question suivante et
en parle au plus une fois par minute. 
« Il joue », dans le même menu, remplace ces coups d'œil par des jeux (`Jeu.kt`) : quand il a la main et que le téléphone est sous 37 °C, il
choisit un objet, va le toucher deux fois de la patte (`curious_hold`), fait un ou deux autres gestes (taper du pied, pousser, tourner autour,
pencher la tête, danser, reculer), puis se tourne et cherche un autre objet, différent des deux derniers. Il parle peu. Le modèle ne sert qu'à
choisir et à trouver l'objet. **Au sol seulement, sous surveillance** : il ne voit ni les marches ni les petits obstacles.
- Entre deux gestes, il regarde où l'objet est parti et le rattrape : dans la pièce 3D comme en vrai, un ballon touché roule.
- « Qu'est-ce que tu fais ? », « pourquoi tu joues avec ça ? » : il raconte ses jeux des dix dernières minutes.
- « On joue ensemble ? », « joue avec la balle » : il y va, joue, puis dit « à ton tour ».
- « C'est interdit », « ne touche pas au vase » : c'est noté dans son carnet (« interdit : vase ») ; « tu peux toucher le vase » l'efface.
- « Va voir tous les jouets », « va jouer » : il se met à jouer seul, même si le réglage était éteint.
- « Cet objet, c'est un jeu d'empilement » : il retient le nom de l'objet qu'il a devant lui, dans son carnet.
- Quand il ne voit que ses pattes, il le comprend et se tourne.

Sans qu'on lui parle, il s'endort en le disant : après dix minutes, ou un quart d'heure s'il joue.

## Faire le tour, et jouer de la musique

- « Fais le tour et décris-moi les objets », « combien d'objets dans la pièce ? » : il tourne sur place, s'arrête huit fois et nomme chaque objet. Cela prend une minute et demie environ. Il en manque parfois, cachés par ses pattes, et se trompe parfois de nom.
- « Fais un tour sur toi-même » : il tourne, sans rien raconter.
- « Fais-moi une musique douce » (ou gaie, rapide, triste) : il la joue en se balançant. Les notes sont calculées par le code : aucun enregistrement.

## Lui parler sans toucher le téléphone

« Options », puis « Micro du robot » (éteint au départ) : l'app écoute par le micro du robot (port 8092, voir docs/protocol.md). Le micro du
téléphone, lui, ne s'ouvre toujours que pendant l'appui. Pour l'essayer : `python sim/extended/run.py --lan --mic`, sur la branche `full-test`.
- Le robot n'envoie le son que s'il y a quelque chose à entendre ; dans le silence, le téléphone ne calcule rien.
- Il répond si la phrase contient son nom (« Rocky » ou « robot » s'il n'en a pas), ou dans les trente secondes après sa dernière réponse. Une phrase sans
  son nom s'affiche à l'écran et reste dans le bilan ; le son n'est pas gardé. « Stop » marche toujours.
- Son nom seul : il répond « Oui, je t'écoute ? » et attend la suite. Un simple « ouais » ou « ah d'accord » n'arrête pas son jeu, sauf s'il vient de poser une question.
- Il n'entend pas pendant qu'il parle, sinon il s'écouterait lui-même : pour lui couper la parole, il faut toucher le bouton.
- Pendant sa sieste (dix minutes, écran presque noir), son nom le réveille. Ensuite, il faut toucher « Réveiller ».
- L'écran baisse après 45 secondes sans y toucher.

## La respiration et le sommeil

Quand il a la main, son corps monte et descend doucement (4 mm environ), immobile comme en marche (`Souffle.kt`, commande `rocky_look`). Il retient
son souffle pendant une emote, que le robot refuserait sinon. Après 45 secondes sans rien faire, il s'affaisse un peu, respire plus lentement et
garde les yeux mi-clos. Quand il fait la sieste, le modèle est déchargé et l'écran reste allumé cinq minutes, presque noir, pour garder le lien.

## Aller vers un objet

Le modèle cherche l'objet dans l'image, puis on lui montre cet objet seul, agrandi : « est-ce bien une balle jaune ? ». De loin, il prenait un jouet pour un autre.
S'il le perd en route, il regarde un peu de chaque côté : ses pattes le cachent souvent.

## Les distances

Sans capteur, il estime la distance d'un objet d'après l'endroit où il touche le sol dans l'image : à un quart près environ dans le
simulateur. Le robot prévoit un capteur en option (VL53L1X, `tof_mm` dans le protocole) : s'il est là, l'app s'en sert droit devant, et
le robot s'arrête de lui-même à 25 cm. Pour l'essayer : `python sim/extended/run.py --lan --tof`. « À quelle distance es-tu ? » donne la mesure.

## Ce qu'il retient

Son nom (« tu t'appelles... »), les prénoms (« je m'appelle... ») et quelques faits (« mon chat s'appelle... », « j'aime... »,
« retiens que... »), repérés par le code (`Memoire.kt`). « Options », puis « Ce qu'il retient » les montre, les corrige ou les efface.
Pour « le chat noir s'appelle... » ou « non, c'est... », le modèle remplit un carnet (« chat noir : Moustache ») : l'app refuse un nom
qui n'est pas dans la phrase, et remet les lignes utiles à côté de la question. Tout reste dans un fichier privé de l'app, sur le téléphone : 5 prénoms et 16 faits au plus, les plus récents.

## Les visages

« C'est moi Camille », « voici Léo » ou la réponse à « Qui est-ce ? » lui apprennent un visage, en trois regards. Ensuite il le reconnaît
(« qui est là ? », « tu me reconnais ? »), dit bonjour s'il est curieux, et peut le chercher : « trouve Léo ».
« Tu me vois ? » reçoit une réponse tirée des visages trouvés dans l'image, pas du modèle, qui dit oui trop facilement. Il voit un
visage à partir de 11 points de large et ne l'apprend qu'à partir de 28, soit environ un mètre avec la caméra du robot.
Il ne garde que des empreintes de 128 nombres (`Empreintes.kt`), jamais de photo, dans un fichier privé du téléphone, exclu des
sauvegardes : 8 personnes au plus. « Oublie mon visage », ou « Options » puis « Ce qu'il retient », les efface.
Modèles d'[OpenCV Zoo](https://github.com/opencv/opencv_zoo), à placer dans `src/main/assets/visages` sous les noms `detecte.onnx` et
`reconnait.onnx` : YuNet (`face_detection_yunet_2023mar.onnx`, licence MIT) et SFace
(`face_recognition_sface_2021dec_int8.onnx`, Apache 2.0). Sur 400 paires de photos publiques (LFW) : 91 à 96 % de reconnus,
personne pris pour un autre. Ce sont des adultes : les enfants et les frères et sœurs sont plus difficiles à distinguer.

## Son caractère

Trois au choix, dans « Options », « Caractère » :
- **Le paysan bourru** : `caractere-paysan.txt`, écrit comme celui de Rocky. Il s'emporte pour un rien, défend ses choux et déteste Bobby, l'aspirateur.
  Les fleurs l'apaisent : sa voix se calme aussitôt, comme pour consoler. Dans l'esprit des paysans de comédie comme Guethenoc, dans « Kaamelott » ;
  aucune réplique n'est reprise, et ses voix n'imitent aucun acteur. Pas de gros mots : l'app s'adresse aussi au jeune public. Le reste est dans
  `Caractere.kt` : ses phrases toutes faites, et un rappel au modèle, car en colère il répondait faux. Le choisir met aussi une de ses voix.
- **Rocky, l'ingénieur d'Erid** (au départ), d'après le personnage du roman « Projet Dernière Chance » d'Andy Weir : `caractere-rocky.txt`. Au-dessus
  de la ligne `---`, qui il est ; en dessous, des échanges à imiter (« question | réponse »), donnés au modèle comme déjà vécus. Le petit modèle les
  suit bien mieux que des règles. Textes écrits pour cette app.
- **Le curieux** : l'ancien caractère, `consigne.txt`.

`Coeur.kt` repère la peur, la tristesse, la colère, la joie, le coucher, ce qui est cassé : il glisse au modèle comment réagir, joue un petit air fabriqué
par le code (sur Erid, on parle en musique) et fait un geste. Pour des mots très graves (envie de mourir, violence), la réponse est écrite d'avance, quel que soit
le caractère : en parler à un adulte de confiance, et le 3114 ou le 119. **Ce repérage peut manquer une phrase : il ne remplace pas un adulte.**

## Ce qui protège la batterie

- Le micro n'est ouvert que pendant l'appui, ou jusqu'au silence après un appui bref (six secondes au plus si on ne dit rien). Écran noir, rien en arrière-plan.
- Le lien avec le robot est coupé dès que l'app n'est plus à l'écran. Quand le robot obéit au téléphone, l'écran reste
  allumé jusqu'à cinq minutes après le dernier geste ; s'il s'éteint, le robot reprend la main.
- Quitter l'app, ou deux minutes sans parler, retire le modèle de la mémoire.
- Arrêt à 38 °C de batterie (reprise à 36 °C), ou si Android signale une chauffe.
- Arrêt sous 10 % de batterie, ou si le téléphone est branché.
- L'œil ne se redessine que s'il bouge, sur fond noir, qui ne consomme presque rien sur un écran OLED.
- Une séance : 5 points de batterie ou 15 minutes de travail au plus, puis il faut toucher le bouton pour continuer.

Le gros bouton dit pourquoi l'app est en pause. Les gestes du robot restent utilisables.

« Options », puis « Copier le bilan » donne la vitesse, la mémoire, l'énergie et la température de chaque échange, avec vos questions.

## Ce qu'il y a dedans

| Rôle | Choix | Licence |
|---|---|---|
| Réflexion | Gemma 4 E2B, avec LiteRT-LM 0.21.0, sur le processeur | Apache 2.0 |
| Écoute | Kroko français, avec sherpa-onnx 1.13.8 (Apache 2.0) | voir https://huggingface.co/Banafo/Kroko-ASR |
| Voix | [Pocket TTS français](https://huggingface.co/kyutai/pocket-tts) de Kyutai, export ONNX de [stephvax](https://huggingface.co/stephvax/pocket-tts-onnx) | CC BY 4.0 |
| Timbres « Estelle jeune » (rendue plus aiguë) et « Posée » | [kyutai/tts-voices](https://huggingface.co/kyutai/tts-voices) | Estelle : CC0 ; Posée : CC BY 4.0 (CML-TTS) |
| Timbres « Paysan énervé » et « Paysan furieux » | deux voix d'homme de Savoie et de Haute-Savoie, dans [Common Voice 22](https://huggingface.co/datasets/fsicoli/common_voice_22_0) ; rendues plus hautes, plus rapides et plus tendues par `outils/voix-enervees.py` | CC0 |
| Timbres « Paysan dauphinois » | imitation enregistrée par une personne qui a donné son accord. Ils ne sont pas dans le dépôt ; sans eux, l'app se construit avec les autres voix | privé |
| Timbre « Rocky d'origine » | imite une phrase dite par la voix d'origine de Rocky (Adde Michal, XTTS-v2). Il n'est pas dans le dépôt ; sans lui, l'app se construit avec les deux autres voix | [CPML](https://huggingface.co/coqui/XTTS-v2) : non commercial |
| Lien avec le robot | OkHttp 4.12 | Apache 2.0 |
| Calculs simples | `Calcul.kt` : le modèle se trompe sur 7 fois 8 | |

Le processeur, car LiteRT-LM a des pannes signalées avec la puce graphique des Pixel 8
([1850](https://github.com/google-ai-edge/LiteRT-LM/issues/1850), [1860](https://github.com/google-ai-edge/LiteRT-LM/issues/1860)).

## Construire

SDK Android 36, Java 21, Gradle 8.14 : `./recupere-modeles.sh`, puis
`gradle testReleaseUnitTest assembleRelease`.
Pour signer avec sa propre clé (alias `essai`) : `-Pcle=chemin.p12 -PmotDePasse=...`.
Gardez la même clé : une autre obligerait à désinstaller, donc à tout retélécharger.

sherpa-onnx contient aussi espeak-ng (GPL 3), que l'app n'utilise plus : à revoir avant de la distribuer.

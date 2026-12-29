package fr.essai.brainpoche

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.app.DownloadManager
import android.content.ClipData
import android.content.ClipboardManager
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Bundle
import android.os.Debug
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.text.InputType
import android.text.SpannableString
import android.text.Spanned
import android.text.style.ImageSpan
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowInsets
import android.view.WindowManager
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import java.io.File
import java.util.concurrent.Executors
import kotlin.concurrent.thread

/**
 * Un seul écran. Rien ne tourne quand l'app n'est pas visible : onStop() arrête tout et libère la mémoire.
 */
class MainActivity : Activity() {
    private enum class Phase { ABSENT, TELECHARGE, VERIFIE, DORT, REVEIL, PRET, ECOUTE, REPOND }

    private val ecran = Handler(Looper.getMainLooper())
    private lateinit var gardien: Gardien
    private lateinit var modele: Modele
    private lateinit var jauges: TextView
    private lateinit var info: TextView
    private lateinit var dialogue: TextView
    private lateinit var defile: ScrollView
    private lateinit var bouton: Button
    private lateinit var secondaire: Button
    private lateinit var bilanBouton: Button
    private lateinit var voixBouton: Button
    private lateinit var choix: Choix
    private lateinit var robot: Robot
    private lateinit var memoire: Memoire
    private lateinit var empreintes: Empreintes
    private var inconnu: Vu? = null            // le visage dont il vient de demander le nom, et quand (fil de travail)
    private var inconnuA = 0L
    @Volatile private var rappel = ""         // ce qu'il vient d'apprendre, à glisser dans la prochaine question
    private lateinit var robotBouton: Button
    private lateinit var sonBouton: Button
    private lateinit var urgence: Button
    private lateinit var telecommande: View

    @Volatile private var phase = Phase.DORT
    @Volatile private var microRobot = false   // on lui parle par le micro du robot, sans toucher le téléphone
    @Volatile private var entend = false       // quelqu'un parle devant ce micro
    @Volatile private var conversationA = -CONVERSATION_MS   // la fin du dernier échange
    @Volatile private var attend = false       // il vient de poser une question
    @Volatile private var pretA = 0L           // depuis quand il se tait
    private var enAttente: String? = null      // ce qui l'a réveillé
    private var dernierToucher = 0L
    private var sonRobot = true
    private var curieux = false
    @Volatile private var explore = false      // curieux, et il va voir de plus près
    private var derniereDistance: String? = null
    private val curiosite = Curiosite()
    @Volatile private var regarde = false
    private val jeu = Jeu()
    @Volatile private var caractere = Caractere.ROCKY
    @Volatile private var eveil = 0L
    @Volatile private var finSieste = 0L
    private var prochaineP = 0L                // quand jouer de nouveau tout seul
    private var refuse = false                 // le dernier plan n'a pas pu se faire (utilisé par le fil de travail)
    private var dernierBut: Dernier? = null    // pour « va vers elle », « oui », « recommence »
    private var sansExclamer = 9               // réponses depuis la dernière exclamation
    private val trajet = StringBuilder()       // ces deux-là : seulement le fil de travail
    private var dernierGeste = 0L
    private var arret: String? = null          // pourquoi le gardien a tout coupé
    private var message = ""                   // dernière erreur à montrer
    private var dernierUsage = 0L
    private val bilan = StringBuilder()
    @Volatile private var appuye = Appui.FINI
    private var debutAppui = 0L
    @Volatile private var visible = false
    @Volatile private var tour = 0

    override fun onCreate(etat: Bundle?) {
        super.onCreate(etat)
        gardien = Gardien(this)
        modele = Modele(this)
        memoire = Memoire(File(filesDir, "memoire.json"))
        empreintes = Empreintes(File(filesDir, "visages.json"))
        bilan.append("${Build.MODEL}, Android ${Build.VERSION.RELEASE}, processeur 4 fils\n")
        val voix = Choix.presentes(assets)
        choix = voix.firstOrNull { it.name == reglages.getString("voix", null) } ?: voix.firstOrNull() ?: Choix.JEUNE
        sonRobot = reglages.getBoolean("son_robot", true)
        curieux = reglages.getBoolean("curieux", false)
        microRobot = reglages.getBoolean("micro_robot", false)
        // Avant la version 2.0, seulement deux caractères : oui ou non
        caractere = Caractere.entries.firstOrNull { it.name == reglages.getString("caractere", null) } ?: if (reglages.getBoolean("rocky", true)) Caractere.ROCKY else Caractere.CURIEUX
        jeu.caractere = caractere
        explore = curieux && reglages.getBoolean("explore", false)
        robot = Robot {
            runOnUiThread {
                if (robot.etat.autonome) dernierGeste = SystemClock.elapsedRealtime()
                montre()
            }
        }
        dessine()
    }

    private val reglages get() = getPreferences(MODE_PRIVATE)

    override fun onStart() {
        super.onStart()
        visible = true
        phase = when {
            modele.present() -> Phase.DORT
            modele.enCours() -> Phase.TELECHARGE
            else -> Phase.ABSENT
        }
        // Le lien ne vit que quand l'app est à l'écran
        reglages.getString("robot", null)?.let { Adresse.lis(it) }?.let { robot.relie(it) }
        ecran.post(battement)
        dernierToucher = SystemClock.elapsedRealtime()
        if (microRobot) veille()
    }

    override fun onStop() {
        visible = false
        ecran.removeCallbacks(battement)
        coupe()
        robot.debranche()
        super.onStop()
    }

    override fun onDestroy() {
        robot.ferme()
        super.onDestroy()
    }

    // ------------------------------------------------------------ le rythme

    private val battement = object : Runnable {
        override fun run() {
            surveille()
            montre()
            ecran.postDelayed(this, if (phase == Phase.PRET || phase == Phase.DORT || phase == Phase.ABSENT) 3000 else 1000)
        }
    }

    private fun surveille() {
        val e = gardien.etat()
        arret = gardien.limites.arret(e)
        jauges.text = "Batterie ${e.niveau} %   ·   ${e.temperature} °C" +
            if (e.chauffe > 0) "   ·   alerte chaleur ${e.chauffe}" else ""
        if (arret != null && phase in listOf(Phase.PRET, Phase.ECOUTE, Phase.REPOND, Phase.REVEIL)) {
            bilan.append("arrêt : $arret\n")
            coupe()
        }
        val maintenant = SystemClock.elapsedRealtime()
        val curieux = curieux && robot.etat.relie
        if (phase == Phase.DORT && oreille != null && maintenant > finSieste) travail.execute { if (phase == Phase.DORT) libere() }
        if (phase == Phase.PRET && maintenant - dernierUsage > (if (curieux && explore) EXPLORE_MS else if (curieux || (microRobot && robot.etat.relie)) CURIEUX_MS else VEILLE_MS)) {
            bilan.append("sieste : personne ne lui a parlé depuis ${(maintenant - dernierUsage) / 60_000} min\n")
            if (curieux || microRobot) faitLaSieste((if (explore) "J'ai bien joué ! " else "") + "Je fais une petite sieste. Réveille-moi quand tu veux.") else coupe()
        }
        // Rien à faire : ses yeux se ferment à moitié, jusqu'au prochain coup d'œil
        if (phase == Phase.PRET && robot.etat.relie && !regarde && !robot.occupe && maintenant - dernierUsage > SOMNOLE_MS && maintenant - eveil > 6000 && !entend) robot.humeur("somnole")
        if (phase == Phase.PRET && curieux && !regarde && !entend) {
            // Jouer demande d'avoir la main, et un téléphone qui n'a pas chaud ; sinon, il se contente de regarder
            val joue = explore && robot.empeche(Ordre.AVANCE) == null && e.temperature < EXPLORE_MAX
            if (if (joue) maintenant >= prochaineP && maintenant - dernierUsage > REPRISE_MS else curiosite.moment(maintenant, robot.occupe)) {
                val t = tour
                regarde = true
                if (joue) dernierGeste = maintenant
                robot.humeur(null)
                travail.execute { try { if (t == tour) { if (joue) joueSeul(t) else coupDOeil(t) } } finally { eveil = SystemClock.elapsedRealtime(); prochaineP = eveil + PAUSE_MS; regarde = false } }
            }
        }
        if (phase == Phase.TELECHARGE) suisTelechargement()
    }

    /** Tout s'arrête, le modèle quitte la mémoire. */
    private fun coupe() {
        appuye = Appui.FINI
        tour++
        cerveau?.annule()
        voix?.tais()
        if (phase != Phase.ABSENT && phase != Phase.TELECHARGE && phase != Phase.VERIFIE) phase = Phase.DORT
        robot.humeur(if (phase == Phase.DORT) "dort" else null)
        finSieste = SystemClock.elapsedRealtime() + (if (microRobot) CURIEUX_MS else SIESTE_MS)
        // Pendant la sieste, il garde l'oreille ouverte : son nom le réveille
        val garde = microRobot && visible && arret == null && phase == Phase.DORT
        travail.execute { libere(garde) }
    }

    // ------------------------------------------------------------ le modèle

    private fun suisTelechargement() {
        val (etat, recus, raison) = modele.avancement()
        when (etat) {
            DownloadManager.STATUS_SUCCESSFUL -> {
                phase = Phase.VERIFIE
                travail.execute {
                    val bon = runCatching { modele.verifie() }.getOrDefault(false)
                    runOnUiThread {
                        phase = if (bon) Phase.DORT else Phase.ABSENT
                        message = if (bon) "" else "Le fichier reçu est abîmé. Relancez le téléchargement."
                        montre()
                    }
                }
            }
            DownloadManager.STATUS_FAILED -> {
                modele.abandonne()
                phase = Phase.ABSENT
                message = "Le téléchargement a échoué (code $raison)."
            }
            else -> message = "Téléchargement : ${recus / 1_000_000} sur ${Modele.TAILLE / 1_000_000} Mo" +
                if (etat == DownloadManager.STATUS_PAUSED) " (en attente du Wi-Fi)" else ""
        }
    }

    private fun reveille() {
        robot.humeur(null)
        phase = Phase.REVEIL
        message = ""
        dernierUsage = SystemClock.elapsedRealtime()
        val t = tour
        val choisie = choix
        travail.execute {
            try {
                if (t != tour) return@execute
                val mesure = gardien.Mesure()
                try {
                    if (oreille == null) oreille = Oreille(assets)
                    if (voix == null) voix = Voix(applicationContext, choisie, sonVers)
                    if (visages == null) visages = ouvreVisages()
                    if (cerveau == null) {
                        val (base, exemples) = assets.open(caractere.fichier).bufferedReader().use { it.readText() }.split("---\n").let { p ->
                            p[0].trim() to p.getOrElse(1) { "" }.lines().filter { " | " in it }.map { it.substringBefore(" | ") to it.substringAfter(" | ").trim() }
                        }
                        val m = memoire
                        cerveau = Cerveau(modele.fichier, cacheDir, exemples) { base + "\n" + m.consigne().trim() }
                        rappel = ""
                    }
                } catch (e: Throwable) { mesure.termine(); throw e }
                val (joules, secondes) = mesure.termine()
                val memoire = Debug.getPss() / 1024
                runOnUiThread {
                    bilan.append("réveil : %.1f s, %.0f J, mémoire %d Mo\n".format(secondes, joules, memoire))
                    if (t == tour) {
                        phase = Phase.PRET; dernierUsage = SystemClock.elapsedRealtime()
                        enAttente?.let { reponds(it) }
                    }
                    enAttente = null
                    montre()
                }
            } catch (e: Throwable) {
                libere()
                panne("Le réveil a échoué", e, t)
            }
        }
    }

    private fun panne(quoi: String, e: Throwable, t: Int) {
        android.util.Log.e("brain", quoi, e)
        runOnUiThread {
            bilan.append("$quoi : $e\n")
            if (t == tour) {
                message = "$quoi : ${e.message}"
                phase = if (cerveau == null) Phase.DORT else Phase.PRET
            }
            montre()
        }
    }

    // ------------------------------------------------------------ la voix

    private fun proposeVoix() {
        val voix = Choix.presentes(assets)
        AlertDialog.Builder(this)
            .setTitle("Choisir la voix")
            .setSingleChoiceItems(voix.map { it.nom }.toTypedArray(), voix.indexOf(choix)) { fenetre, i ->
                fenetre.dismiss()
                changeVoix(voix[i])
            }
            .show()
    }

    private fun proposeCaractere() {
        AlertDialog.Builder(this)
            .setTitle("Son caractère")
            .setSingleChoiceItems(Caractere.entries.map { it.nom }.toTypedArray(), caractere.ordinal) { fenetre, i ->
                fenetre.dismiss()
                val nouveau = Caractere.entries[i]
                if (nouveau == caractere) return@setSingleChoiceItems
                caractere = nouveau
                jeu.caractere = nouveau
                reglages.edit().putString("caractere", nouveau.name).apply()
                // Le paysan arrive avec sa voix ; elle se change ensuite comme les autres
                val siennes = Choix.presentes(assets)
                val paysanne = choix.name.startsWith("PAYSAN")
                val voulue = if (nouveau == Caractere.PAYSAN && !paysanne) siennes.firstOrNull { it.name.startsWith("PAYSAN") }
                    else if (nouveau != Caractere.PAYSAN && paysanne) siennes.firstOrNull() else null
                if (voulue != null) { choix = voulue; reglages.edit().putString("voix", voulue.name).apply() }
                // Le caractère se lit au réveil
                if (cerveau != null) { coupe(); travail.execute { libere() }; reveille() }
                montre()
            }
            .show()
    }

    private fun changeVoix(nouvelle: Choix) {
        if (phase != Phase.PRET && phase != Phase.DORT) return   // l'état a pu changer pendant le choix
        choix = nouvelle
        reglages.edit().putString("voix", nouvelle.name).apply()
        bilan.append("voix : ${nouvelle.nom}\n")
        if (phase == Phase.DORT) { montre(); return }   // elle servira au prochain réveil
        phase = Phase.REVEIL
        montre()
        val t = tour
        travail.execute {
            try {
                if (t != tour) return@execute
                voix?.let { voix = null; it.close() }
                val v = Voix(applicationContext, nouvelle, sonVers)
                voix = v
                v.commence()
                v.dis("Bonjour ! Voilà ma nouvelle voix. Est-ce qu'elle te plaît ?")
                v.attends()
                runOnUiThread {
                    if (t == tour) { phase = Phase.PRET; dernierUsage = SystemClock.elapsedRealtime() }
                    montre()
                }
            } catch (e: Throwable) {
                libere()
                panne("La voix n'a pas pu changer", e, t)
            }
        }
    }

    // ------------------------------------------------------------ un échange

    private fun appui() {
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), 1)
            return
        }
        // Un appui pendant la réponse la coupe
        val t = ++tour
        cerveau?.annule()
        voix?.tais()
        robot.humeur("listening")
        appuye = Appui.TENU
        debutAppui = SystemClock.elapsedRealtime()
        phase = Phase.ECOUTE
        message = ""
        montre()
        travail.execute { echange(t) }
    }

    /** Relâché : après un appui bref, on continue d'écouter jusqu'au silence. */
    private fun relache() {
        if (appuye == Appui.TENU)
            appuye = if (SystemClock.elapsedRealtime() - debutAppui < BREF_MS) Appui.LIBRE else Appui.FINI
    }

    // ------------------------------------------------------------ le micro du robot

    /** Peut-il entendre ? Pas pendant qu'il parle : il s'écouterait lui-même. */
    private fun disponible() = visible && microRobot && arret == null && robot.etat.relie &&
        (phase == Phase.PRET && SystemClock.elapsedRealtime() - pretA > ECHO_MS || phase == Phase.DORT && oreille != null && SystemClock.elapsedRealtime() < finSieste)

    private var veilleur: Thread? = null
    private fun veille() {
        if (veilleur?.isAlive == true) return
        veilleur = thread(name = "veille", isDaemon = true) {
            var manque = false
            while (visible && microRobot) {
                if (!disponible()) { Thread.sleep(150); continue }
                try {
                    MicroRobot(robot.adresse?.hote ?: continue).use { m ->
                        manque = false
                        while (disponible()) if (m.attend()) entends(m)
                    }
                } catch (e: Exception) {
                    if (!manque) { manque = true; runOnUiThread { message = "Le robot n'a pas de micro (${e.message}). Dans le simulateur, ajoutez --mic."; montre() } }
                    var i = 0; while (i++ < 50 && visible && microRobot) Thread.sleep(100)
                }
            }
        }
    }

    /** Il y a du son devant le robot : des mots ? pour lui ? */
    private fun entends(m: MicroRobot) {
        val o = oreille ?: return
        val dort = phase == Phase.DORT
        val mesure = gardien.Mesure()
        var oeil = false
        val texte = try {
            o.ecoute(m, { Appui.LIBRE }, { disponible() }) { t, _ ->
                // Il ouvre l'œil et se tait dès les premiers mots
                if (t.isNotBlank() && !oeil && !dort) { oeil = true; entend = true; robot.humeur("listening") }
            }
        } finally { entend = false; mesure.termine() }
        if (texte.none { it.isLetterOrDigit() }) { if (oeil) robot.humeur(null); return }
        val lui = Appel.pourLui(texte, memoire.nom, !dort && SystemClock.elapsedRealtime() - conversationA < CONVERSATION_MS, attend)
        runOnUiThread {
            if (!disponible()) return@runOnUiThread
            if (!lui) { bilan.append("[micro] pas pour lui, ou sans son nom : $texte\n"); ecris("(Entendu, sans son nom : $texte)"); if (oeil) robot.humeur(null) }
            else if (phase == Phase.DORT) { enAttente = texte; reveille(); montre() }
            else reponds(texte)
        }
    }

    /** Répond à ce que le robot a entendu, comme après un appui. */
    private fun reponds(texte: String) {
        val t = ++tour
        cerveau?.annule()
        voix?.tais()
        appuye = Appui.FINI
        phase = Phase.REPOND
        message = ""
        montre()
        travail.execute { echange(t, texte) }
    }

    override fun onUserInteraction() { dernierToucher = SystemClock.elapsedRealtime() }

    private fun echange(t: Int, entendu: String? = null) {
        val o = oreille
        val v = voix
        val c = cerveau
        if (t != tour || o == null || v == null || c == null) return
        val mesure = gardien.Mesure()
        try {
            c.prepare()
            v.commence()
            val question = Ordres.corrige(entendu ?: o.ecoute({ if (t == tour) appuye else Appui.FINI }) { texte, volume ->
                val barre = "▮".repeat((volume * 60).toInt().coerceIn(0, 12))
                runOnUiThread { if (t == tour && phase == Phase.ECOUTE) info.text = "$texte\n$barre" }
            })
            val relache = SystemClock.elapsedRealtime()
            if (t != tour) return
            if (question.none { it.isLetterOrDigit() }) {
                val sommet = o.sommet
                runOnUiThread {
                    bilan.append("rien compris, micro au plus fort : %.4f\n".format(sommet))
                    message = when {
                        sommet == 0f -> "Le micro ne donne aucun son. Vérifiez « Accès au micro » dans les réglages rapides d'Android."
                        sommet < 0.02f -> "Le micro n'a presque rien capté. Parlez plus près du téléphone."
                        else -> "J'ai entendu du bruit, mais aucun mot. Réessayez."
                    }
                }
                return
            }
            if (t == tour) robot.humeur("thinking")
            runOnUiThread { if (t == tour) phase = Phase.REPOND; ecris("Vous : $question"); montre() }

            var morceaux = 0
            var image: ByteArray? = null
            var premier = 0L
            var dernier = 0L
            // Les ordres et les calculs se font sans le modèle
            trajet.clear()
            val deja = dernierBut
            val rencontre = if (Coeur.grave(question) != null) null else Rencontre.lis(question, inconnu != null && SystemClock.elapsedRealtime() - inconnuA < INCONNU_MS)
                ?.takeIf { visages != null && (it is Rencontre.Oublie || robot.etat.relie) }
            val loin = Coeur.grave(question) == null && DISTANCE.containsMatchIn(simplifie(question)) && robot.etat.relie
            val commande = Appel.sansNom(question, memoire.nom)
            val musique = if (Coeur.grave(question) == null) Musique.lis(question) else null
            val inventaire = musique == null && Tour.desObjets(commande)
            val consigne = if (robot.etat.relie && Coeur.grave(question) == null && !inventaire && musique == null) Jeu.ecoute(commande) else null
            val grave = Coeur.grave(question)
            var plan = if (grave != null || musique != null || rencontre != null || loin || consigne != null) null else Plans.lis(commande, memoire.nom, deja, empreintes.noms())
            // Il s'agit peut-être de bouger, dit autrement : le modèle traduit
            val traduit = plan == null && musique == null && grave == null && rencontre == null && consigne == null && !loin && robot.etat.relie && Plans.douteux(question, deja)
            if (traduit) plan = Plans.traduit(c.seul(Plans.demande(question, deja), null, 24, Plans.CONSIGNE), question, deja)
            if (t != tour) return
            if (plan == null || plan.actions.none { it is But }) dernierBut = deja?.copy(propose = false)
            val ordre = (plan?.actions?.singleOrNull() as? Geste)?.ordre?.takeIf { !plan.suite }
            var direct = grave ?: if (entendu != null && Appel.nomSeul(question, memoire.nom)) "Oui, je t'écoute ?" else if (ordre != null) obeis(ordre) else if (plan != null || consigne != null) null else if (musique != null) "Écoute !" else jeu.enChemin(question, SystemClock.elapsedRealtime()) ?: if (loin) quelleDistance() else if (rencontre != null) {
                    // « c'est Léo, mon fils » : le visage, et aussi le carnet
                    if (rencontre is Rencontre.Presente && memoire.nomme(question)) memoire.note(c.seul(memoire.demande(question), null, 40, Memoire.CONSIGNE), question)
                    rencontre(rencontre, t)
                } else Calcul.reponse(question)
                ?: (if (memoire.nomme(question)) memoire.note(c.seul(memoire.demande(question), null, 40, Memoire.CONSIGNE), question) else null)
                ?: jeu.apprend(question, SystemClock.elapsedRealtime())?.let { (vu, nom) ->
                    memoire.change(memoire.nom, memoire.prenoms, memoire.faits + "$vu : $nom")
                    "D'accord ! Ça s'appelle : $nom. Je retiens."
                }
                ?: memoire.apprend(question)?.let { r -> rappelle(); r + (memoire.cEstMoi?.let { " " + (presente(it, t, seulementSiVu = true) ?: "") } ?: "") }?.trim()
            if (t != tour) return
            fun parle(phrase: String) {
                if (t != tour) return
                robot.humeur("speaking") { v.niveau() }
                v.dis(caractere.dit(phrase))
            }
            // Plusieurs gestes, ou un objet à rejoindre : chacun attend la fin du précédent
            var fait = ""
            if (plan != null && ordre == null) {
                fait = execute(plan, c, t) { parle(it) }
                if (!plan.suite || t != tour || refuse) direct = fait
            }
            var reponduParModele = ""
            if (consigne != null) {
                fait = suis(consigne, c, t, deja) { parle(it) }
                direct = fait
            }
            // Il réagit d'abord sans mots : un petit air, un regard, un geste
            val coeur = if (caractere.sensible && direct == null) Coeur.lis(question) else null
            v.doucement = caractere.apaise(question) || (coeur != null && coeur != Coeur.JOIE)
            if (coeur != null && t == tour) {
                robot.expression = coeur.oeil
                robot.humeur("speaking") { v.niveau() }
                if (caractere == Caractere.ROCKY) v.joue(coeur.notes)
                if (robot.empeche(Ordre.RIT) == null && !robot.occupe) { if (coeur == Coeur.JOIE) robot.fais(Ordre.RIT) else robot.joue(Jouer.PENCHE, true) }
            }
            val reponse = if (direct != null) { if (fait.isEmpty()) parle(direct); if (musique != null && t == tour) { v.joue(musique); robot.fais(Ordre.BALANCE) }; direct } else {
                val voir = Ordres.veutVoir(question)
                if (voir && robot.etat.relie) {
                    image = robot.photo()
                    if (image != null && fait.isEmpty()) parle("Attends, je regarde.")
                    image?.let { runOnUiThread { if (t == tour) montreImage(it) } }
                }
                val vus = image?.let { regardeVisages(it) }.orEmpty()
                val reconnus = vus.mapNotNull { it.nom }.distinct()
                val precise = when {
                    image != null -> "Voici ce que ta caméra voit en ce moment. S'il y a des pattes beiges ou noires sur les côtés, ce sont les tiennes : n'en parle pas." +
                        (if (vus.isEmpty()) " Il n'y a aucun visage sur cette image : ne dis pas que tu vois ton ami." else "") +
                        (if (reconnus.isEmpty()) "" else " Tu reconnais ${reconnus.joinToString(" et ")} sur cette image.") +
                        if (reconnus.isNotEmpty() && vus.any { it.nom == null }) " Il y a aussi quelqu'un que tu ne connais pas." else ""
                    voir -> "Ta caméra n'est pas reliée : tu ne vois rien en ce moment."
                    else -> ""
                }
                var promesse = false
                sansExclamer++
                val dites = mutableListOf<String>()
                fun ditVrai(phrase: String) { dites += phrase; parle(phrase) }
                val phrases = Phrases { brute ->
                    val it = caractere.propre(brute)
                    if (it.isEmpty()) return@Phrases
                    if (!Plans.pretend(it)) {
                        val (phrase, exclame) = Plans.calme(it, sansExclamer >= CALME)
                        if (exclame) sansExclamer = 0
                        if (phrase.isNotEmpty()) ditVrai(phrase)
                    } else if (!promesse && fait.isEmpty()) { promesse = true; ditVrai(Plans.PAS_BOUGE) }
                }
                val r = c.repond(question, listOf(coeur?.let { caractere.aide(it) } ?: caractere.rappel(question), rappel, memoire.utile(question), jeu.raconte(question, SystemClock.elapsedRealtime()), if (fait.isEmpty()) "" else "Tu viens de dire, en bougeant : $fait", if (image == null && Curiosite.concerne(question)) curiosite.souvenir(SystemClock.elapsedRealtime()) else "", if (traduit) "Tu n'es pas en train de bouger" else "", precise).filter { it.isNotEmpty() }.joinToString(". "), image) { m ->
                    dernier = SystemClock.elapsedRealtime()
                    if (morceaux++ == 0) premier = dernier
                    if (t == tour) phrases.ajoute(m)
                }
                if (t == tour) { phrases.termine(); rappel = "" }
                val seul = vus.filter { it.nom == null && it.net }.singleOrNull()
                if (seul != null) retiensInconnu(seul)
                if (t == tour && seul != null && vus.size == 1 && curiosite.demande(SystemClock.elapsedRealtime())) ditVrai(Curiosite.QUI)
                reponduParModele = r
                dites.joinToString(" ")
            }
            if (t == tour) {
                attend = reponse.trimEnd().endsWith("?")
                runOnUiThread { ecris("Lui : ${caractere.dit(reponse)}") }
                v.attends()
                if (v.repli) runOnUiThread { message = "Le robot n'a pas pris le son : j'ai parlé par le téléphone." }
            }
            val (joules, secondes) = mesure.termine()
            val son = if (v.premierSon > 0) (v.premierSon - relache) / 1000.0 else -1.0
            val vitesse = if (dernier > premier) (morceaux - 1) * 1000.0 / (dernier - premier) else 0.0
            val chaleur = gardien.etat().temperature
            runOnUiThread {
                bilan.append("[${choix.nom}]${if (entendu != null) "[micro]" else ""} %s | premier son %.1f s | %s | %.0f s, %.0f J (%.2f %% de batterie) | %.1f °C%s\n".format(
                    question + (if (traduit) " (traduit)" else "") + " → $reponse" + (if (trajet.isEmpty()) "" else " {${trajet}}"), son, if (ordre != null || (plan != null && direct != null)) "ordre" else if (direct != null) "calcul" else "%.1f jetons/s".format(vitesse) + if (image != null) " | image, réponse en %.1f s".format((premier - relache) / 1000.0) else "",
                    secondes, joules, 100 * joules / Gardien.BATTERIE_JOULES, chaleur, if (t != tour) " | coupé" else ""))
            }
            if (t == tour && direct == null) c.range(question, reponduParModele)
        } catch (e: Throwable) {
            panne("L'échange a échoué", e, t)
        } finally {
            if (mesure.isAlive) mesure.termine()
            if (t == tour) robot.humeur(null)
            runOnUiThread {
                if (t == tour) { pretA = SystemClock.elapsedRealtime(); conversationA = pretA; phase = Phase.PRET; dernierUsage = pretA }
                montre()
            }
        }
    }

    /** Fait les gestes du plan l'un après l'autre. Rend tout ce qu'il a dit. */
    private fun execute(plan: Plan, c: Cerveau, t: Int, parle: (String) -> Unit): String {
        val dits = mutableListOf<String>()
        refuse = false
        fun dis(phrase: String) { dits += phrase; parle(phrase) }
        for ((i, a) in plan.actions.withIndex()) {
            if (t != tour) break
            dernierGeste = SystemClock.elapsedRealtime()
            val dernier = i == plan.actions.lastIndex
            when (a) {
                is Geste -> {
                    val non = robot.fais(a.ordre)
                    if (non != null) { dis(non); refuse = true; break }
                    dis(a.ordre.dit)
                    if (dernier && !plan.suite) break
                    // Il ne garde la tête tournée que quelques secondes : l'image se prend pendant ce temps
                    if (dernier && a.ordre in REGARDS) Thread.sleep(1500) else robot.attends { t == tour }
                }
                is Inventaire -> {
                    val non = robot.empeche(Ordre.AVANCE)
                    if (non != null) { dis(non); refuse = true; break }
                    dis("D'accord, je fais le tour.")
                    trajet.append("tour :")
                    val inventaire = Tour(robot, { d, p, n -> c.seul(d, p, n) }, { o, p -> c.situe(o, p) }, ::morceau, vu = { p -> runOnUiThread { if (t == tour) montreImage(p) } },
                        note = { trajet.append(" $it,") }, trouve = { if (t == tour) dis(it.replaceFirstChar(Char::uppercase) + " !") }) { t == tour }
                    val fin = inventaire.fais()
                    trajet.append(" ${fin.name.lowercase()}")
                    if (t == tour) dis(if (fin == Tour.Fin.SANS_CAMERA) "Ma caméra ne répond pas." else Tour.resume(inventaire.noms, a.compte, fin == Tour.Fin.FINI))
                    if (inventaire.noms.isNotEmpty()) curiosite.retiens("Tu as fait le tour de la pièce et vu : ${inventaire.noms.joinToString(", ")}", SystemClock.elapsedRealtime())
                }
                is But -> {
                    val non = robot.empeche(Ordre.AVANCE)
                    if (non != null) { dis(non); refuse = true; break }
                    dis("D'accord, je cherche.")
                    dernierBut = Dernier(a)
                    vuPar = null
                    trajet.append("${a.objet} :")
                    val pilote = Pilote(robot, { objet, p -> situe(objet, p, c) }, { p -> runOnUiThread { if (t == tour) montreImage(p) } },
                        note = { trajet.append(" $it,") }, apercu = { if (t == tour) dis("Je le vois, j'y vais !") }, verifie = { objet, p, b -> objet == "personne" || objet in empreintes.noms() || c.estCe(objet, decoupe(p, b)) }) { t == tour }
                    val fin = pilote.va(a)
                    derniereDistance = pilote.reste?.let { enMots(it, pilote.mesure) }
                    trajet.append(" ${fin.name.lowercase()}")
                    dernierBut = Dernier(a, propose = fin == Pilote.Fin.FACE)
                    if (fin == Pilote.Fin.ARRIVE && a.objet != "personne") jeu.visite = a.objet
                    if (t == tour) dis(when (fin) {
                        Pilote.Fin.ARRIVE -> "Voilà, j'y suis !"
                        Pilote.Fin.FACE -> if (a.objet == "personne") "Te voilà${vuPar?.let { ", $it" } ?: ""} ! Je viens ?" else if (i < plan.actions.lastIndex || plan.suite) "Trouvé !" else "Trouvé ! C'est devant moi. Tu veux que j'y aille ?"
                        Pilote.Fin.INTROUVABLE -> "J'ai fait un tour complet, mais je n'ai rien trouvé."
                        Pilote.Fin.PERDU -> "Je l'ai vu, puis je l'ai perdu."
                        Pilote.Fin.BLOQUE -> "Je marche, mais je ne m'en rapproche pas. Je m'arrête."
                        Pilote.Fin.SANS_CAMERA -> "Ma caméra ne répond pas."
                        Pilote.Fin.COUPE -> "Je m'arrête là."
                    })
                    // Arrivé près de quelqu'un, il lève le nez pour voir son visage
                    if (fin == Pilote.Fin.ARRIVE && a.objet == "personne") robot.fais(Ordre.HAUT)
                    if (fin != Pilote.Fin.ARRIVE && fin != Pilote.Fin.FACE) break
                }
            }
        }
        return dits.joinToString(" ")
    }

    // ------------------------------------------------------------ la curiosité

    /** Un coup d'œil de lui-même. Il ne réfléchit que si l'image a changé. */
    private fun coupDOeil(t: Int) {
        val c = cerveau ?: return
        val v = voix ?: return
        var photo = robot.photo() ?: return
        if (saluePresent(photo, v, t)) return
        if (!curiosite.aChange(gris(photo) ?: return)) {
            // Rien de neuf : il tourne la tête, sans quitter sa place
            if (t != tour || robot.fais(curiosite.ailleurs()) != null) return
            Thread.sleep(1800)
            if (t != tour) return
            photo = robot.photo() ?: return
            if (!curiosite.aChange(gris(photo) ?: return)) return
        }
        c.prepare()
        if (t != tour) return
        val mesure = gardien.Mesure()
        try {
            val brut = curiosite.neuf(c.seul(caractere.regard(curiosite.demande()), photo, 60))
            val texte = if (curiosite.redit(brut, SystemClock.elapsedRealtime())) "" else brut
            val (joules, secondes) = mesure.termine()
            if (t != tour || texte.isEmpty()) return
            val dire = curiosite.note(texte, SystemClock.elapsedRealtime())
            runOnUiThread {
                bilan.append("[curiosité] %s | %.1f s, %.0f J\n".format(texte, secondes, joules))
                if (t == tour) { montreImage(photo); ecris(if (dire) "Lui : $texte" else "(Il a vu : $texte)") }
            }
            if (dire) ditSeul("Tiens ! $texte", v, t)
        } catch (e: Exception) {
            android.util.Log.w("brain", "coup d'œil manqué", e)
        } finally { if (mesure.isAlive) mesure.termine() }
    }

    /** Les visages d'abord : cela ne coûte presque rien, et il salue sans réveiller le modèle. Rend vrai s'il a parlé. */
    private fun saluePresent(photo: ByteArray, v: Voix, t: Int): Boolean {
        var vus = regardeVisages(photo)
        if (vus.isEmpty()) return false
        // Un visage de profil se reconnaît mal : il regarde encore avant de dire qu'il ne connaît pas
        for (i in 0 until 2) if (vus.any { it.nom == null && it.net }) {
            Thread.sleep(700)
            if (t != tour) return false
            val encore = robot.photo()?.let { regardeVisages(it) }.orEmpty()
            if (encore.isEmpty()) return false
            if (encore.any { it.nom != null } || i == 1) vus = encore
        }
        val bonjour = curiosite.salue(vus, SystemClock.elapsedRealtime()) ?: return false
        vus.filter { it.nom == null && it.net }.singleOrNull()?.let { retiensInconnu(it) }
        runOnUiThread { if (t == tour) { montreImage(photo); ecris("Lui : $bonjour"); bilan.append("[curiosité] $bonjour\n") } }
        ditSeul(bonjour, v, t)
        return true
    }

    // ------------------------------------------------------------ jouer seul

    /** Une partie : trouver un objet nouveau, aller le toucher, jouer un peu, et se tourner vers autre chose. */
    private fun joueSeul(t: Int) {
        val c = cerveau ?: return
        val v = voix ?: return
        c.prepare()
        if (t != tour) return
        val mesure = gardien.Mesure()
        val carnet = StringBuilder()
        fun regarde(): ByteArray? { Thread.sleep(400); return if (t == tour) robot.photo() else null }
        fun tourneToi(degres: Double) = robot.tourne(degres).let { robot.attends { t == tour } }
        try {
            var choisi: Pair<String, String>? = null
            for (i in 0 until REGARDS_PAR_PARTIE) {
                val photo = regarde() ?: return
                saluePresent(photo, v, t)
                if (t != tour) return
                val texte = c.seul(caractere.regard(Jeu.DEMANDE), photo, 45)
                if (t != tour) return
                val vu = jeu.lis(texte)
                carnet.append(" ${vu?.first ?: "rien"},")
                if (vu == null) jeu.pattes()?.let { ditSeul(it, v, t) }
                else if (memoire.interdits().any { Jeu.pareil(it, vu.first) }) { if (jeu.parle()) ditSeul("Ah non, ça, c'est interdit !", v, t) }
                else if (!jeu.lassant(vu.first)) {
                    choisi = vu
                    runOnUiThread { if (t == tour) { montreImage(photo); ecris("(Il s'intéresse à : ${vu.first})") } }
                    if (jeu.parle()) ditSeul(texte.trim(), v, t)
                    break
                }
                if (!tourneToi(TOUR_AILLEURS)) return
            }
            val (objet, raison) = choisi ?: return
            jeu.commence(objet, raison, SystemClock.elapsedRealtime())
            dernierBut = Dernier(But(objet, true))
            carnet.append(" va vers $objet :")
            val pilote = piloteDeJeu(c, t, carnet)
            val fin = pilote.va(But(objet, true))
            carnet.append(" ${fin.name.lowercase()}")
            if (fin == Pilote.Fin.ARRIVE) for ((i, g) in jeu.gestes().withIndex()) {
                // Touché ou poussé, il a pu rouler plus loin : il regarde où il est, et le rattrape
                if (i > 0 && !rattrape(objet, c, v, t, carnet)) break
                if (t != tour) return
                carnet.append(" ${g.name.lowercase()}")
                jeu.note(g)
                robot.joue(g, pilote.aDroite)
                jeu.mot(g)?.let { ditSeul(it, v, t, if (caractere == Caractere.ROCKY) Notes.CURIEUX else null) }
                if (!robot.attends { t == tour }) return
            }
            jeu.finit()
            // Assez joué avec celui-là
            robot.fais(Ordre.RECULE)
            if (robot.attends { t == tour }) tourneToi(if (kotlin.random.Random.nextBoolean()) 110.0 else -110.0)
        } catch (e: Exception) {
            android.util.Log.w("brain", "partie manquée", e)
        } finally {
            val (joules, secondes) = mesure.termine()
            val e = gardien.etat()
            runOnUiThread { bilan.append("[jeu]%s%s | %.0f s, %.0f J | %.1f °C, %d %%\n".format(carnet, if (t != tour) " (interrompu)" else "", secondes, joules, e.temperature, e.niveau)) }
        }
    }

    private fun rattrape(objet: String, c: Cerveau, v: Voix, t: Int, carnet: StringBuilder): Boolean {
        val p = Pilote(robot, { o, i -> situe(o, i, c) }, { }, note = { carnet.append(" $it,") }, dureeS = 25.0, tours = 2, proche = TOUCHER_M,
            apercu = { if (jeu.parle()) ditSeul(Jeu.ECHAPPE.random(), v, t) }) { t == tour }
        val fin = p.va(But(objet, true))
        if (fin != Pilote.Fin.ARRIVE) carnet.append(" parti")
        return fin == Pilote.Fin.ARRIVE
    }

    private fun piloteDeJeu(c: Cerveau, t: Int, carnet: StringBuilder) = Pilote(robot, { objet, p -> situe(objet, p, c) }, { },
        note = { carnet.append(" $it,") }, dureeS = 45.0, tours = 2, proche = TOUCHER_M) { t == tour }

    /** « On joue ensemble ? », « c'est interdit » : rend ce qu'il a dit. */
    private fun suis(k: Consigne, c: Cerveau, t: Int, deja: Dernier?, parle: (String) -> Unit): String {
        val dits = mutableListOf<String>()
        fun dis(phrase: String) { dits += phrase; parle(phrase) }
        val objet = when (k) { is Consigne.Interdit -> k.objet; is Consigne.Permis -> k.objet; is Consigne.Ensemble -> k.objet; Consigne.Tous -> null }
            ?: deja?.takeIf { it.propose }?.but?.objet?.takeIf { it != "personne" } ?: jeu.objet(SystemClock.elapsedRealtime()) ?: dernierBut?.but?.objet?.takeIf { it != "personne" }
        when {
            k == Consigne.Tous && robot.empeche(Ordre.AVANCE) != null -> dis(robot.empeche(Ordre.AVANCE)!!)
            k == Consigne.Tous -> {
                dis("Oh oui ! Je vais les voir, un par un.")
                runOnUiThread { curieux = true; explore = true; prochaineP = 0; message = "Il joue tout seul. Pour l'arrêter : « Plus », « Curiosité »."; montre() }
            }
            k is Consigne.Interdit && objet == null -> dis("D'accord. À quoi je ne dois pas toucher ?")
            k is Consigne.Interdit -> { memoire.interdis(objet!!); dis("D'accord, je n'y touche plus. Interdit : $objet."); robot.fais(Ordre.RECULE) }
            k is Consigne.Permis && objet != null && memoire.permets(objet) -> dis("Chouette ! J'ai de nouveau le droit : $objet.")
            k is Consigne.Permis -> dis("Rien ne m'était interdit, mais merci !")
            objet != null && memoire.interdits().any { Jeu.pareil(it, objet) } -> dis("J'aimerais bien, mais c'est interdit : $objet.")
            robot.empeche(Ordre.AVANCE) != null -> dis(robot.empeche(Ordre.AVANCE)!!)
            objet == null -> { dis("Oh oui, on joue ! Fais comme moi !"); robot.joue(Jouer.TAPE, true); if (robot.attends { t == tour }) dis("À toi !") }
            else -> {
                dis("Oh oui, on joue ! J'y vais.")
                trajet.append("jeu avec $objet :")
                jeu.commence(objet, "ton ami t'a proposé d'y jouer ensemble", SystemClock.elapsedRealtime())
                dernierBut = Dernier(But(objet, true))
                val pilote = piloteDeJeu(c, t, trajet)
                val fin = pilote.va(But(objet, true))
                trajet.append(" ${fin.name.lowercase()}")
                if (t != tour) return dits.joinToString(" ")
                if (fin != Pilote.Fin.ARRIVE) dis("Je ne le trouve pas. Tu me le montres ?")
                else {
                    for (g in jeu.gestes().take(2)) {
                        jeu.note(g)
                        robot.joue(g, pilote.aDroite)
                        dis(jeu.dit(g))
                        if (!robot.attends { t == tour }) return dits.joinToString(" ")
                    }
                    dis("À ton tour !")
                }
                jeu.finit()
            }
        }
        return dits.joinToString(" ")
    }

    /** Il s'endort en le disant, au lieu de se taire sans prévenir. */
    private fun faitLaSieste(pourquoi: String) {
        val t = ++tour
        cerveau?.annule()
        phase = Phase.REPOND
        travail.execute {
            voix?.let { v -> runCatching { ditSeul(pourquoi, v, t) } }
            runOnUiThread { if (t == tour) { coupe(); message = "Il fait la sieste. Touchez « Réveiller » pour continuer."; montre() } }
        }
    }

    private fun ditSeul(texte: String, v: Voix, t: Int, notes: Notes? = null) {
        if (t != tour || entend) return   // il ne coupe pas la parole
        runOnUiThread { if (t == tour) { phase = Phase.REPOND; montre() } }
        v.commence()
        robot.humeur("speaking") { v.niveau() }
        notes?.let { v.joue(it) }
        v.dis(caractere.dit(texte))
        v.attends()
        runOnUiThread { if (t == tour) { robot.humeur(null); pretA = SystemClock.elapsedRealtime(); if (texte.endsWith("?")) { conversationA = pretA; attend = true }; phase = Phase.PRET; montre() } }
    }

    /** « À quelle distance es-tu ? » : le capteur du robot s'il en a un, sinon la dernière estimation faite en marchant. */
    private fun quelleDistance(): String {
        val m = robot.mesure()
        return when {
            m == null -> derniereDistance?.let { "La dernière fois, j'étais $it." } ?: "Je n'ai pas de capteur de distance. Dis-moi d'aller vers un objet, et j'estimerai avec ma caméra."
            m > 2 -> "Mon capteur ne voit rien à moins d'un mètre devant moi."
            else -> "Il y a quelque chose ${enMots(m, true)}, droit devant moi."
        }
    }

    private fun enMots(metres: Double, mesure: Boolean): String {
        val cm = (metres * 100).toInt()
        return (if (mesure) "à " else "à environ ") + if (cm < 100) "$cm centimètres" else "${cm / 100} mètre${if (cm >= 200) "s" else ""}${if (cm % 100 >= 10) " ${cm % 100}" else ""}"
    }

    // ------------------------------------------------------------ les visages

    /** Une panne ici ne doit pas empêcher de parler : il reste sans mémoire des visages. */
    private fun ouvreVisages(): Visages? = try {
        System.loadLibrary("opencv_java4")
        val (d, r) = listOf("detecte", "reconnait").map { n ->
            File(filesDir, "$n-1.onnx").also { f ->
                if (!f.exists()) {
                    val neuf = File(f.path + ".neuf")
                    assets.open("visages/$n.onnx").use { e -> neuf.outputStream().use { e.copyTo(it) } }
                    neuf.renameTo(f)
                }
            }
        }
        Visages(d, r, empreintes)
    } catch (e: Throwable) {
        android.util.Log.e("brain", "visages", e)
        runOnUiThread { bilan.append("visages indisponibles : $e\n") }
        null
    }

    private fun regardeVisages(photo: ByteArray): List<Vu> = runCatching { visages?.regarde(photo) }.getOrNull().orEmpty()

    private fun retiensInconnu(v: Vu) { inconnu = v; inconnuA = SystemClock.elapsedRealtime() }

    private var vuPar: String? = null   // qui il a trouvé en cherchant une personne

    /** Où est l'objet, ou la personne : un visage se trouve bien plus vite sans le modèle. */
    private fun situe(objet: String, photo: ByteArray, c: Cerveau): FloatArray? {
        val nom = empreintes.noms().firstOrNull { it.equals(objet, true) }
        if (nom != null) return regardeVisages(photo).firstOrNull { it.nom == nom }?.let { vuPar = nom; Pilote.corps(it.boite) }
        if (objet == "personne") regardeVisages(photo).firstOrNull()?.let { vuPar = it.nom; return Pilote.corps(it.boite) }
        return c.situe(objet, photo)
    }

    private fun rencontre(r: Rencontre, t: Int): String = when (r) {
        is Rencontre.Presente -> {
            val nom = r.nom ?: memoire.prenoms.lastOrNull()
            if (nom == null) "Dis-moi d'abord comment tu t'appelles." else presente(nom, t) ?: "D'accord."
        }
        is Rencontre.Qui -> {
            val (photo, vus) = cherchePersonne(t)
            photo?.let { runOnUiThread { if (t == tour) montreImage(it) } }
            val noms = vus.mapNotNull { it.nom }.distinct()
            val autres = vus.count { it.nom == null }
            vus.filter { it.nom == null && it.net }.singleOrNull()?.let { retiensInconnu(it) }
            when {
                photo == null -> "Ma caméra ne répond pas."
                vus.isEmpty() -> "Non, je ne vois aucun visage dans mon image."
                noms.isNotEmpty() -> "Je vois ${noms.joinToString(" et ")} !" + if (autres > 0) " Il y a aussi quelqu'un que je ne connais pas. Qui est-ce ?" else ""
                vus.none { it.net } -> "Je vois quelqu'un, mais trop loin pour le reconnaître."
                autres == 1 -> "Je vois un visage que je ne connais pas. Qui est-ce ?"
                else -> "Je vois $autres visages, mais je n'en connais aucun."
            }
        }
        is Rencontre.Oublie -> {
            val qui = if (r.nom == "") memoire.prenoms.lastOrNull() else r.nom
            inconnu = null
            if (r.nom == null) { empreintes.garde(emptyList()); "C'est fait, j'ai oublié tous les visages." }
            else if (empreintes.noms().none { it.equals(qui, true) }) "Je n'ai pas retenu ce visage."
            else { empreintes.garde(empreintes.noms().filterNot { it.equals(qui, true) }); "C'est fait, j'ai oublié le visage de $qui." }
        }
    }

    /** Une image et ses visages. S'il ne voit personne et qu'il a la main, il lève le nez et regarde encore une fois. */
    private fun cherchePersonne(t: Int): Pair<ByteArray?, List<Vu>> {
        val photo = robot.photo() ?: return null to emptyList()
        val vus = regardeVisages(photo)
        if (vus.isNotEmpty() || robot.nezLeve || t != tour || robot.fais(Ordre.HAUT) != null) return photo to vus
        Thread.sleep(1800)
        val haute = robot.photo() ?: return photo to vus
        return regardeVisages(haute).let { if (it.isEmpty()) photo to vus else haute to it }
    }

    /** Apprend le visage devant la caméra, en trois regards. Rend ce qu'il faut dire ; null s'il n'a vu personne et qu'il ne faut pas en parler. */
    private fun presente(nom: String, t: Int, seulementSiVu: Boolean = false): String? {
        if (visages == null || !robot.etat.relie) return null
        // La réponse à « Qui est-ce ? » : c'est le visage de tout à l'heure, il a pu bouger depuis
        val attendu = inconnu?.takeIf { SystemClock.elapsedRealtime() - inconnuA < INCONNU_MS }
        inconnu = null
        val pris = attendu?.let { mutableListOf(it) } ?: mutableListOf()
        var photo: ByteArray? = null
        var autre: String? = null
        var loin = false
        for (i in 0 until 3) {
            if (t != tour) return null
            if (i > 0) Thread.sleep(400)
            val (p, vus) = if (i == 0 && attendu == null) cherchePersonne(t) else robot.photo().let { it to it?.let(::regardeVisages).orEmpty() }
            if (p == null) break
            // Ceux qu'il connaît déjà sous un autre nom ne comptent pas : c'est quelqu'un d'autre qu'on présente
            val (possibles, connus) = vus.partition { it.nom == null || it.nom.equals(nom, true) }
            val candidats = possibles.filter { it.net }
            if (candidats.isEmpty()) { autre = autre ?: connus.firstOrNull()?.nom; loin = loin || possibles.isNotEmpty(); continue }
            val bon = if (pris.isNotEmpty()) candidats.maxBy { Empreintes.ressemble(pris[0].empreinte, it.empreinte) }
                .takeIf { Empreintes.ressemble(pris[0].empreinte, it.empreinte) >= Empreintes.SEUIL } ?: continue
            else if (candidats.size > 1 && candidats[1].largeur > 0.6f * candidats[0].largeur) return "Je vois plusieurs visages que je ne connais pas. Montre-moi une seule personne à la fois."
            else candidats[0]
            pris += bon
            photo = p
        }
        if (pris.isEmpty()) return when {
            seulementSiVu -> null
            loin -> "Je vois quelqu'un, mais trop loin. Approche-toi de ma caméra, et redis-le-moi."
            autre != null -> "Pourtant, je reconnais $autre. Si je me trompe, dis-moi : oublie le visage de $autre."
            else -> "Je ne vois pas de visage. Mets-toi bien devant la caméra, et redis-le-moi."
        }
        photo?.let { runOnUiThread { if (t == tour) montreImage(it) } }
        val deja = empreintes.noms().any { it.equals(nom, true) }
        empreintes.apprend(nom, pris.map { it.empreinte })
        return if (deja) "Je te reconnaissais déjà, $nom, et maintenant encore mieux.".takeIf { !seulementSiVu } else "J'ai bien regardé : je reconnaîtrai le visage de $nom."
    }

    private fun gris(photo: ByteArray): IntArray? {
        val reduite = BitmapFactory.decodeByteArray(photo, 0, photo.size)?.let { Bitmap.createScaledBitmap(it, 16, 12, true) } ?: return null
        return IntArray(16 * 12) { i -> reduite.getPixel(i % 16, i / 16).let { (Color.red(it) + Color.green(it) + Color.blue(it)) / 3 } }
    }

    // ------------------------------------------------------------ la mémoire

    private fun rappelle() {
        rappel = listOfNotNull(memoire.nom.ifEmpty { null }?.let { "tu t'appelles $it" },
            memoire.prenoms.lastOrNull()?.let { "je m'appelle $it" }).joinToString(" et ")
    }

    private fun montreMemoire() {
        fun champ(indice: String, texte: String, lignes: Int = 1) = EditText(this).apply {
            hint = indice
            setText(texte)
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES or
                (if (lignes > 1) InputType.TYPE_TEXT_FLAG_MULTI_LINE else 0)
            maxLines = lignes
        }
        val nom = champ("Son nom", memoire.nom)
        val prenoms = champ("Prénoms, celui qui parle en dernier", memoire.prenoms.joinToString(", "))
        val visagesConnus = champ("Visages reconnus : effacez un prénom pour l'oublier", empreintes.noms().joinToString(", "))
        val faits = champ("Ce qu'on lui a raconté, une chose par ligne", memoire.faits.joinToString("\n"), 8)
        val bord = (20 * resources.displayMetrics.density).toInt()
        fun garde(n: String, p: String, f: String) {
            memoire.change(n, p.split(','), f.split('\n'))
            rappelle()
        }
        AlertDialog.Builder(this)
            .setTitle("Ce qu'il retient")
            .setMessage("Son nom, les prénoms, les visages et vos histoires restent sur ce téléphone. D'un visage, il garde des nombres, pas de photo. Corrigez ce qu'il a mal entendu.")
            .setView(LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(bord, 0, bord, 0)
                addView(nom); addView(prenoms); addView(visagesConnus); addView(faits)
            })
            .setPositiveButton("Garder") { _, _ -> empreintes.garde(visagesConnus.text.split(',')); garde(nom.text.toString(), prenoms.text.toString(), faits.text.toString()) }
            .setNeutralButton("Tout oublier") { _, _ ->
                garde("", "", "")
                empreintes.garde(emptyList())
                dialogue.text = ""
                bilan.clear()
                coupe()   // la conversation en cours contient encore ce qu'il doit oublier
                montre()
            }
            .setNegativeButton("Annuler", null)
            .show()
    }

    // ------------------------------------------------------------ le robot

    /** L'adresse où envoyer la voix, ou null pour le téléphone. */
    private val sonVers = { if (sonRobot && robot.etat.relie) robot.adresse?.hote else null }

    /** Un ordre donné à la voix : le lance, et rend ce qu'il faut dire. */
    private fun obeis(o: Ordre): String {
        dernierGeste = SystemClock.elapsedRealtime()
        if (o == Ordre.STOP && !robot.etat.relie) return "D'accord."
        return robot.fais(o) ?: o.dit
    }

    private fun touche(o: Ordre) {
        dernierGeste = SystemClock.elapsedRealtime()
        // Le même bouton lève le nez et le remet droit
        message = robot.fais(if (o == Ordre.HAUT && robot.nezLeve) Ordre.BAS else o) ?: ""
        montre()
    }

    private fun proposeCuriosite() {
        AlertDialog.Builder(this)
            .setTitle("Curiosité")
            .setSingleChoiceItems(arrayOf("Éteinte", "Il regarde, sans quitter sa place",
                "Il joue : il va toucher ce qui l'intéresse, un objet après l'autre. Au sol seulement, sous surveillance : il ne voit ni les marches ni les petits obstacles."),
                if (explore) 2 else if (curieux) 1 else 0) { fenetre, i ->
                fenetre.dismiss()
                curieux = i > 0
                explore = i == 2
                reglages.edit().putBoolean("curieux", curieux).putBoolean("explore", explore).apply()
                dernierUsage = SystemClock.elapsedRealtime()
                montre()
            }
            .show()
    }

    private fun proposeRobot() {
        val champ = EditText(this).apply {
            hint = "192.168.1.20"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            setText(robot.adresse?.toString() ?: reglages.getString("dernier_robot", ""))
        }
        val bord = (20 * resources.displayMetrics.density).toInt()
        AlertDialog.Builder(this)
            .setTitle("Relier au robot ou au simulateur")
            .setMessage("Même Wi-Fi que le téléphone. Simulateur : lancez-le avec --lan. « Chercher » le trouve tout seul, " +
                "ou tapez son adresse.")
            .setView(FrameLayout(this).apply { setPadding(bord, 0, bord, 0); addView(champ) })
            .setPositiveButton("Relier") { _, _ ->
                val a = Adresse.lis(champ.text.toString())
                if (a == null) { message = "Cette adresse n'est pas valable."; montre() } else relie(a)
            }
            .setNeutralButton("Chercher") { _, _ -> cherche() }
            .setNegativeButton(if (robot.adresse != null) "Débrancher" else "Annuler") { _, _ ->
                reglages.edit().remove("robot").apply()
                robot.debranche()
                montre()
            }
            .show()
    }

    private fun relie(a: Adresse) {
        reglages.edit().putString("robot", a.toString()).putString("dernier_robot", a.toString()).apply()
        message = ""
        if (visible) robot.relie(a)
        montre()
    }

    private fun cherche() {
        message = "Je cherche sur le Wi-Fi…"
        montre()
        thread(name = "cherche") {
            val a = runCatching { Robot.cherche() }.getOrNull()
            runOnUiThread {
                if (a != null) relie(a)
                else { message = "Rien trouvé. Le simulateur tourne-t-il avec --lan, sur le même Wi-Fi ?"; montre() }
            }
        }
    }

    // ------------------------------------------------------------ l'écran

    private fun ecris(ligne: String) {
        dialogue.append("$ligne\n\n")
        defile.post { defile.fullScroll(View.FOCUS_DOWN) }
    }

    /** Ce qu'il a vu, dans la conversation. L'image n'est gardée nulle part ailleurs. */
    /** Un objet seul, avec un peu de ce qui l'entoure. */
    private fun decoupe(jpeg: ByteArray, b: FloatArray): ByteArray {
        val photo = BitmapFactory.decodeByteArray(jpeg, 0, jpeg.size) ?: return jpeg
        val x = ((b[0] - 0.03f).coerceAtLeast(0f) * photo.width).toInt().coerceAtMost(photo.width - 2)
        val y = ((b[1] - 0.03f).coerceAtLeast(0f) * photo.height).toInt().coerceAtMost(photo.height - 2)
        val l = ((b[2] + 0.03f).coerceAtMost(1f) * photo.width).toInt().coerceAtLeast(x + 1) - x
        val h = ((b[3] + 0.03f).coerceAtMost(1f) * photo.height).toInt().coerceAtLeast(y + 1) - y
        return java.io.ByteArrayOutputStream().also { Bitmap.createScaledBitmap(Bitmap.createBitmap(photo, x, y, l, h), 320, 320, true).compress(Bitmap.CompressFormat.JPEG, 90, it) }.toByteArray()
    }

    /** Un morceau de l'image, à la taille voulue. */
    private fun morceau(jpeg: ByteArray, b: FloatArray, largeur: Int, hauteur: Int): ByteArray {
        val photo = BitmapFactory.decodeByteArray(jpeg, 0, jpeg.size) ?: return jpeg
        val x = (b[0] * photo.width).toInt().coerceIn(0, photo.width - 2)
        val y = (b[1] * photo.height).toInt().coerceIn(0, photo.height - 2)
        val l = ((b[2] * photo.width).toInt() - x).coerceIn(1, photo.width - x)
        val h = ((b[3] * photo.height).toInt() - y).coerceIn(1, photo.height - y)
        return java.io.ByteArrayOutputStream().also { Bitmap.createScaledBitmap(Bitmap.createBitmap(photo, x, y, l, h), largeur, hauteur, true).compress(Bitmap.CompressFormat.JPEG, 90, it) }.toByteArray()
    }

    private fun montreImage(jpeg: ByteArray) {
        val photo = BitmapFactory.decodeByteArray(jpeg, 0, jpeg.size) ?: return
        val large = (200 * resources.displayMetrics.density).toInt()
        val petite = Bitmap.createScaledBitmap(photo, large, large * photo.height / photo.width, true)
        dialogue.append(SpannableString(" ").apply { setSpan(ImageSpan(this@MainActivity, petite), 0, 1, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE) })
        ecris("")
    }

    private fun montre() {
        val e = robot.etat
        // Relié et maître du robot, l'écran reste allumé cinq minutes après le dernier geste : l'éteindre rendrait la main
        val pilote = (e.autonome || ((curieux || microRobot) && e.relie && phase == Phase.PRET)) && SystemClock.elapsedRealtime() - maxOf(dernierGeste, dernierUsage) < (if (explore) EXPLORE_MS else if (curieux || microRobot) CURIEUX_MS else PILOTE_MS)
        val occupe = pilote || phase == Phase.ECOUTE || phase == Phase.REPOND || phase == Phase.REVEIL
        // Écran éteint, le lien se coupe et l'œil s'arrête : pendant la sieste, il reste allumé mais presque noir
        val sieste = phase == Phase.DORT && (e.autonome || (microRobot && e.relie)) && arret == null && SystemClock.elapsedRealtime() < finSieste
        window.attributes = window.attributes.apply { screenBrightness = if (sieste) 0.01f else if (pilote && SystemClock.elapsedRealtime() - dernierToucher > SOMNOLE_MS) 0.05f else WindowManager.LayoutParams.BRIGHTNESS_OVERRIDE_NONE }
        if (occupe || sieste) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        else window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        val bloque = arret.takeIf { modele.present() }
        val finie = bloque != null && bloque.startsWith("Séance finie")
        bouton.text = when {
            finie -> "Séance finie\nToucher pour\ncontinuer"
            bloque != null -> "En pause\n" + when {
                "ébranchez le" in bloque -> "débranchez-moi"
                "chaud" in bloque -> "j'ai chaud"
                else -> "batterie basse"
            }
            phase == Phase.ABSENT -> "Télécharger\nle modèle"
            phase == Phase.TELECHARGE -> "Téléchargement"
            phase == Phase.VERIFIE -> "Vérification"
            phase == Phase.DORT -> "Réveiller"
            phase == Phase.REVEIL -> "Je me réveille"
            phase == Phase.ECOUTE -> "J'écoute"
            phase == Phase.REPOND -> "Je réponds"
            else -> "Toucher\net parler"
        }
        bouton.isEnabled = (bloque == null || finie) && phase !in listOf(Phase.TELECHARGE, Phase.VERIFIE, Phase.REVEIL)
        bouton.background = GradientDrawable().apply {
            shape = GradientDrawable.OVAL
            setColor(when {
                !bouton.isEnabled -> 0xFF333333.toInt()
                phase == Phase.ECOUTE -> 0xFF66BB6A.toInt()
                else -> 0xFFFFB74D.toInt()
            })
        }
        bouton.setTextColor(if (bouton.isEnabled) Color.BLACK else Color.LTGRAY)
        if (phase != Phase.ECOUTE) info.text = bloque ?: message.ifEmpty {
            when (phase) {
                Phase.ABSENT -> "2,5 Go à télécharger une fois, en Wi-Fi. Ensuite, plus besoin d'internet."
                Phase.PRET -> "Touchez le bouton et parlez : je réponds au silence. Ou gardez-le appuyé en parlant."
                Phase.REPOND -> "Appuyez pour me couper."
                Phase.DORT -> "Je dors : rien ne tourne, rien n'est en mémoire."
                else -> ""
            }
        }
        robotBouton.text = when {
            robot.adresse == null -> "Relier un robot"
            !e.relie -> "Je cherche ${robot.adresse}…"
            !e.arme -> "Relié · arrêt d'urgence"
            !e.debout -> "Relié · couché"
            !e.autonome -> "Relié · donnez-moi la main (K, ou L1+B)"
            else -> "Relié · prêt à bouger"
        }
        robotBouton.setTextColor(if (e.relie && e.arme && e.autonome) 0xFF66BB6A.toInt() else Color.WHITE)
        telecommande.visibility = if (e.relie) View.VISIBLE else View.GONE
        urgence.text = if (e.arme) "Urgence" else "Réarmer"
        val taille = ((if (e.relie) 120 else 190) * resources.displayMetrics.density).toInt()
        if (bouton.layoutParams.width != taille) {
            bouton.layoutParams = bouton.layoutParams.apply { width = taille; height = taille }
            bouton.textSize = if (e.relie) 14f else 20f
        }
        sonBouton.visibility = if (robot.adresse != null) View.VISIBLE else View.GONE
        sonBouton.text = if (sonRobot) "Son : robot" else "Son : téléphone"
        voixBouton.text = "Voix : ${choix.nom}"
        voixBouton.isEnabled = phase == Phase.PRET || phase == Phase.DORT
        secondaire.visibility = if (phase == Phase.TELECHARGE) View.VISIBLE else View.GONE
        secondaire.text = "Annuler"
    }

    private fun petit(texte: String, action: () -> Unit) = Button(this).apply {
        text = texte
        textSize = 12f
        isAllCaps = false
        maxLines = 2
        setPadding(0, 0, 0, 0)
        minWidth = 0; minimumWidth = 0
        setOnClickListener { action() }
    }

    private fun dessine() {
        val d = resources.displayMetrics.density
        fun texte(taille: Float, couleur: Int) = TextView(this).apply {
            textSize = taille; setTextColor(couleur); gravity = Gravity.CENTER
        }
        jauges = texte(14f, Color.GRAY)
        info = texte(17f, Color.WHITE).apply { minLines = 2 }
        dialogue = texte(17f, Color.LTGRAY).apply { gravity = Gravity.START; setTextIsSelectable(true) }
        defile = ScrollView(this).apply { addView(dialogue) }
        bouton = Button(this).apply {
            textSize = 20f
            isAllCaps = false
            stateListAnimator = null
            setOnTouchListener { _, geste ->
                if (phase == Phase.PRET || phase == Phase.REPOND || phase == Phase.ECOUTE) {
                    if (isEnabled && geste.action == MotionEvent.ACTION_DOWN) {
                        // Un second appui pendant l'écoute libre la termine
                        if (phase == Phase.ECOUTE) appuye = Appui.FINI else appui()
                    }
                    if (geste.action == MotionEvent.ACTION_UP || geste.action == MotionEvent.ACTION_CANCEL) relache()
                    true
                } else false
            }
            setOnClickListener {
                if (arret?.startsWith("Séance finie") == true) { gardien.limites.nouvelleSeance(); surveille() }
                if (phase == Phase.DORT && arret == null) reveille()
                if (phase == Phase.ABSENT) {
                    if (modele.place()) { message = ""; modele.demande(); phase = Phase.TELECHARGE }
                    else message = "Il faut 3,5 Go libres sur le téléphone."
                }
                montre()
            }
        }
        secondaire = Button(this).apply {
            isAllCaps = false
            setOnClickListener {
                if (phase == Phase.TELECHARGE) { modele.abandonne(); phase = Phase.ABSENT; message = "" }
                surveille(); montre()
            }
        }
        voixBouton = Button(this).apply {
            isAllCaps = false
            setOnClickListener { proposeVoix() }
        }
        bilanBouton = Button(this).apply {
            text = "Plus"
            isAllCaps = false
            setOnClickListener {
                AlertDialog.Builder(context).setItems(arrayOf("Ce qu'il retient",
                    "Curiosité : " + if (explore) "il joue" else if (curieux) "il regarde" else "éteinte",
                    "Micro du robot : " + if (microRobot) "allumé" else "éteint",
                    "Caractère : ${caractere.nom}",
                    "Copier le bilan")) { _, i ->
                    if (i == 0) montreMemoire()
                    else if (i == 1) {
                        proposeCuriosite()
                    } else if (i == 2) {
                        microRobot = !microRobot
                        reglages.edit().putBoolean("micro_robot", microRobot).apply()
                        message = if (microRobot) "Dites son nom pour lui parler, sans toucher le téléphone." else ""
                        dernierUsage = SystemClock.elapsedRealtime()
                        if (microRobot) veille()
                        montre()
                    } else if (i == 3) {
                        proposeCaractere()
                    } else getSystemService(ClipboardManager::class.java).setPrimaryClip(ClipData.newPlainText("bilan", bilan))
                }.show()
            }
        }
        robotBouton = Button(this).apply { isAllCaps = false; setOnClickListener { proposeRobot() } }
        sonBouton = Button(this).apply {
            isAllCaps = false
            setOnClickListener { sonRobot = !sonRobot; reglages.edit().putBoolean("son_robot", sonRobot).apply(); montre() }
        }
        urgence = petit("Urgence") {
            if (!robot.etat.arme) robot.rearme()
            else AlertDialog.Builder(this).setTitle("Couper tous les moteurs ?")
                .setMessage("S'il est debout, il tombera.")
                .setPositiveButton("Couper") { _, _ -> robot.urgence() }
                .setNegativeButton("Annuler", null).show()
        }
        telecommande = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            for (ligne in listOf(
                listOf(Ordre.LEVE, Ordre.COUCHE, Ordre.STOP),
                listOf(Ordre.SALUE, Ordre.DANSE, Ordre.BALANCE, Ordre.RIT),
                listOf(Ordre.TAPE, Ordre.FORT, Ordre.DEFEND, Ordre.HAUT),
                listOf(Ordre.GAUCHE, Ordre.AVANCE, Ordre.RECULE, Ordre.DROITE),
            )) addView(LinearLayout(context).apply {
                val largeur = LinearLayout.LayoutParams(0, (46 * d).toInt(), 1f)
                ligne.forEach { o -> addView(petit(o.bouton) { touche(o) }, largeur) }
                if (Ordre.STOP in ligne) addView(urgence, largeur)
            })
        }
        val marge = (16 * d).toInt()
        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setOnApplyWindowInsetsListener { v, i ->
                val b = i.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout())
                v.setPadding(marge + b.left, marge + b.top, marge + b.right, marge + b.bottom)
                WindowInsets.CONSUMED
            }
            val large = LinearLayout.LayoutParams.MATCH_PARENT
            val juste = LinearLayout.LayoutParams.WRAP_CONTENT
            addView(jauges, LinearLayout.LayoutParams(large, juste))
            addView(robotBouton, LinearLayout.LayoutParams(juste, juste))
            addView(defile, LinearLayout.LayoutParams(large, 0, 1f))
            addView(info, LinearLayout.LayoutParams(large, juste))
            addView(telecommande, LinearLayout.LayoutParams(large, juste))
            addView(bouton, LinearLayout.LayoutParams((190 * d).toInt(), (190 * d).toInt()).apply { setMargins(0, marge / 2, 0, marge / 2) })
            addView(secondaire, LinearLayout.LayoutParams(juste, juste))
            addView(LinearLayout(context).apply { addView(voixBouton); addView(sonBouton); addView(bilanBouton) },
                LinearLayout.LayoutParams(juste, juste))
        })
    }

    // Partagés par tout le processus : deux écrans successifs ne chargent jamais deux modèles.
    private companion object {
        const val VEILLE_MS = 120_000L
        const val CALME = 5
        const val EXPLORE_MAX = 37.0f          // au-dessus, il se contente de regarder
        const val EXPLORE_MS = 900_000L        // il joue un quart d'heure sans qu'on lui parle, puis fait la sieste
        const val SOMNOLE_MS = 45_000L         // sans qu'on lui parle, il somnole
        const val SIESTE_MS = 300_000L         // on le voit dormir cinq minutes, l'écran presque noir
        const val CONVERSATION_MS = 30_000L    // après une réponse, on peut lui parler sans redire son nom
        const val ECHO_MS = 800L               // la fin de sa voix résonne encore
        const val PAUSE_MS = 2000L             // entre deux parties
        const val REPRISE_MS = 8000L           // après une réponse : le temps qu'on lui parle encore
        const val REGARDS_PAR_PARTIE = 4
        const val TOUR_AILLEURS = 65.0
        const val TOUCHER_M = 0.08             // assez près pour toucher de la patte
        val DISTANCE = Regex("\\b(?:quelle distance|combien de (?:centimetres|metres|distance)|a combien (?:es tu|tu es|est ce)|tu es (?:a combien|loin de quoi)|mesure (?:la|ta) distance)\\b")
        const val INCONNU_MS = 60_000L
        const val BREF_MS = 400L
        const val PILOTE_MS = 300_000L
        const val CURIEUX_MS = 600_000L
        val REGARDS = setOf(Ordre.VERS_GAUCHE, Ordre.VERS_DROITE, Ordre.HAUT)
        val travail = Executors.newSingleThreadExecutor()
        @Volatile var cerveau: Cerveau? = null
        @Volatile var oreille: Oreille? = null
        @Volatile var voix: Voix? = null
        @Volatile var visages: Visages? = null

        fun libere(gardeOreille: Boolean = false) {
            visages = null
            cerveau?.let { cerveau = null; runCatching { it.close() } }
            voix?.let { voix = null; runCatching { it.close() } }
            if (!gardeOreille) oreille?.let { oreille = null; runCatching { it.close() } }
        }
    }
}

package fr.essai.brainpoche

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.app.DownloadManager
import android.content.ClipData
import android.content.ClipboardManager
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Bundle
import android.os.Debug
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowInsets
import android.view.WindowManager
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import java.util.concurrent.Executors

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
    private var choix = Choix.ESTELLE

    private var phase = Phase.DORT
    private var arret: String? = null          // pourquoi le gardien a tout coupé
    private var message = ""                   // dernière erreur à montrer
    private var dernierUsage = 0L
    private val bilan = StringBuilder()
    @Volatile private var appuye = false
    @Volatile private var visible = false
    @Volatile private var tour = 0

    override fun onCreate(etat: Bundle?) {
        super.onCreate(etat)
        gardien = Gardien(this)
        modele = Modele(this)
        bilan.append("${Build.MODEL}, Android ${Build.VERSION.RELEASE}, processeur 4 fils\n")
        choix = Choix.presentes(assets).firstOrNull { it.name == getPreferences(MODE_PRIVATE).getString("voix", null) } ?: Choix.ESTELLE
        dessine()
    }

    override fun onStart() {
        super.onStart()
        visible = true
        phase = when {
            modele.present() -> Phase.DORT
            modele.enCours() -> Phase.TELECHARGE
            else -> Phase.ABSENT
        }
        ecran.post(battement)
    }

    override fun onStop() {
        visible = false
        ecran.removeCallbacks(battement)
        coupe()
        super.onStop()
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
        if (phase == Phase.PRET && SystemClock.elapsedRealtime() - dernierUsage > VEILLE_MS) coupe()
        if (phase == Phase.TELECHARGE) suisTelechargement()
    }

    /** Tout s'arrête, le modèle quitte la mémoire. */
    private fun coupe() {
        appuye = false
        tour++
        cerveau?.annule()
        voix?.tais()
        if (phase != Phase.ABSENT && phase != Phase.TELECHARGE && phase != Phase.VERIFIE) phase = Phase.DORT
        travail.execute { libere() }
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
                    if (voix == null) voix = Voix(applicationContext, choisie)
                    if (cerveau == null) cerveau = Cerveau(modele.fichier, cacheDir,
                        assets.open("consigne.txt").bufferedReader().use { it.readText().trim() })
                } catch (e: Throwable) { mesure.termine(); throw e }
                val (joules, secondes) = mesure.termine()
                val memoire = Debug.getPss() / 1024
                runOnUiThread {
                    bilan.append("réveil : %.1f s, %.0f J, mémoire %d Mo\n".format(secondes, joules, memoire))
                    if (t == tour) { phase = Phase.PRET; dernierUsage = SystemClock.elapsedRealtime() }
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
            .setSingleChoiceItems(voix.map { it.etiquette }.toTypedArray(), voix.indexOf(choix)) { fenetre, i ->
                fenetre.dismiss()
                changeVoix(voix[i])
            }
            .show()
    }

    private fun changeVoix(nouvelle: Choix) {
        if (phase != Phase.PRET && phase != Phase.DORT) return   // l'état a pu changer pendant le choix
        choix = nouvelle
        getPreferences(MODE_PRIVATE).edit().putString("voix", nouvelle.name).apply()
        bilan.append("voix : ${nouvelle.nom}\n")
        if (phase == Phase.DORT) { montre(); return }   // elle servira au prochain réveil
        phase = Phase.REVEIL
        montre()
        val t = tour
        travail.execute {
            try {
                if (t != tour) return@execute
                voix?.let { voix = null; it.close() }
                val v = Voix(applicationContext, nouvelle)
                voix = v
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
        appuye = true
        phase = Phase.ECOUTE
        message = ""
        montre()
        travail.execute { echange(t) }
    }

    private fun echange(t: Int) {
        val o = oreille
        val v = voix
        val c = cerveau
        if (t != tour || o == null || v == null || c == null) return
        val mesure = gardien.Mesure()
        try {
            c.prepare()
            v.commence()
            val question = o.ecoute({ appuye && t == tour }) { p -> runOnUiThread { if (t == tour) info.text = p } }
            val relache = SystemClock.elapsedRealtime()
            if (t != tour) return
            if (question.none { it.isLetterOrDigit() }) {
                runOnUiThread { message = "Je n'ai rien entendu. Gardez le bouton appuyé en parlant." }
                return
            }
            runOnUiThread { if (t == tour) phase = Phase.REPOND; ecris("Vous : $question"); montre() }

            var morceaux = 0
            var premier = 0L
            var dernier = 0L
            val calcul = Calcul.reponse(question)
            val reponse = if (calcul != null) { v.dis(calcul); calcul } else {
                val phrases = Phrases { v.dis(it) }
                val r = c.repond(question) { m ->
                    dernier = SystemClock.elapsedRealtime()
                    if (morceaux++ == 0) premier = dernier
                    if (t == tour) phrases.ajoute(m)
                }
                if (t == tour) phrases.termine()
                r
            }
            if (t == tour) {
                runOnUiThread { ecris("Lui : $reponse") }
                v.attends()
            }
            val (joules, secondes) = mesure.termine()
            val son = if (v.premierSon > 0) (v.premierSon - relache) / 1000.0 else -1.0
            val vitesse = if (dernier > premier) (morceaux - 1) * 1000.0 / (dernier - premier) else 0.0
            val chaleur = gardien.etat().temperature
            runOnUiThread {
                bilan.append("[${choix.nom}] %s | premier son %.1f s | %s | %.0f s, %.0f J (%.2f %% de batterie) | %.1f °C%s\n".format(
                    question, son, if (calcul != null) "calcul" else "%.1f jetons/s".format(vitesse),
                    secondes, joules, 100 * joules / Gardien.BATTERIE_JOULES, chaleur, if (t != tour) " | coupé" else ""))
            }
            if (t == tour && calcul == null) c.range(question, reponse)
        } catch (e: Throwable) {
            panne("L'échange a échoué", e, t)
        } finally {
            if (mesure.isAlive) mesure.termine()
            runOnUiThread {
                if (t == tour) { phase = Phase.PRET; dernierUsage = SystemClock.elapsedRealtime() }
                montre()
            }
        }
    }

    // ------------------------------------------------------------ l'écran

    private fun ecris(ligne: String) {
        dialogue.append("$ligne\n\n")
        defile.post { defile.fullScroll(View.FOCUS_DOWN) }
    }

    private fun montre() {
        val occupe = phase == Phase.ECOUTE || phase == Phase.REPOND || phase == Phase.REVEIL
        if (occupe) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        else window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        val bloque = arret.takeIf { modele.present() }
        bouton.text = when {
            bloque != null -> "Au repos"
            phase == Phase.ABSENT -> "Télécharger\nle modèle"
            phase == Phase.TELECHARGE -> "Téléchargement"
            phase == Phase.VERIFIE -> "Vérification"
            phase == Phase.DORT -> "Réveiller"
            phase == Phase.REVEIL -> "Je me réveille"
            phase == Phase.ECOUTE -> "J'écoute"
            phase == Phase.REPOND -> "Je réponds"
            else -> "Appuyer\net parler"
        }
        bouton.isEnabled = bloque == null && phase !in listOf(Phase.TELECHARGE, Phase.VERIFIE, Phase.REVEIL)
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
                Phase.PRET -> "Gardez le bouton appuyé pendant que vous parlez."
                Phase.REPOND -> "Appuyez pour me couper."
                Phase.DORT -> "Je dors : rien ne tourne, rien n'est en mémoire."
                else -> ""
            }
        }
        voixBouton.text = "Voix : ${choix.nom}"
        voixBouton.isEnabled = phase == Phase.PRET || phase == Phase.DORT
        val finie = modele.present() && gardien.limites.seanceFinie(gardien.etat())
        secondaire.visibility = if (finie || phase == Phase.TELECHARGE) View.VISIBLE else View.GONE
        secondaire.text = if (finie) "Nouvelle séance" else "Annuler"
    }

    private fun dessine() {
        val d = resources.displayMetrics.density
        fun texte(taille: Float, couleur: Int) = TextView(this).apply {
            textSize = taille; setTextColor(couleur); gravity = Gravity.CENTER
        }
        jauges = texte(14f, Color.GRAY)
        info = texte(17f, Color.WHITE).apply { minLines = 3 }
        dialogue = texte(17f, Color.LTGRAY).apply { gravity = Gravity.START; setTextIsSelectable(true) }
        defile = ScrollView(this).apply { addView(dialogue) }
        bouton = Button(this).apply {
            textSize = 20f
            isAllCaps = false
            stateListAnimator = null
            setOnTouchListener { _, geste ->
                if (phase == Phase.PRET || phase == Phase.REPOND || phase == Phase.ECOUTE) {
                    if (isEnabled && geste.action == MotionEvent.ACTION_DOWN) appui()
                    if (geste.action == MotionEvent.ACTION_UP || geste.action == MotionEvent.ACTION_CANCEL) appuye = false
                    true
                } else false
            }
            setOnClickListener {
                if (phase == Phase.DORT) reveille()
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
                else gardien.limites.nouvelleSeance()
                surveille(); montre()
            }
        }
        voixBouton = Button(this).apply {
            isAllCaps = false
            setOnClickListener { proposeVoix() }
        }
        bilanBouton = Button(this).apply {
            text = "Copier le bilan"
            isAllCaps = false
            setOnClickListener {
                getSystemService(ClipboardManager::class.java).setPrimaryClip(ClipData.newPlainText("bilan", bilan))
            }
        }
        val marge = (20 * d).toInt()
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
            addView(defile, LinearLayout.LayoutParams(large, 0, 1f))
            addView(info, LinearLayout.LayoutParams(large, juste))
            addView(bouton, LinearLayout.LayoutParams((190 * d).toInt(), (190 * d).toInt()).apply { setMargins(0, marge, 0, marge) })
            addView(secondaire, LinearLayout.LayoutParams(juste, juste))
            addView(LinearLayout(context).apply { addView(voixBouton); addView(bilanBouton) },
                LinearLayout.LayoutParams(juste, juste))
        })
    }

    // Partagés par tout le processus : deux écrans successifs ne chargent jamais deux modèles.
    private companion object {
        const val VEILLE_MS = 120_000L
        val travail = Executors.newSingleThreadExecutor()
        @Volatile var cerveau: Cerveau? = null
        @Volatile var oreille: Oreille? = null
        @Volatile var voix: Voix? = null

        fun libere() {
            cerveau?.let { cerveau = null; runCatching { it.close() } }
            voix?.let { voix = null; runCatching { it.close() } }
            oreille?.let { oreille = null; runCatching { it.close() } }
        }
    }
}

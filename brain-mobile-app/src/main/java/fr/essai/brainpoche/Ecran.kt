package fr.essai.brainpoche

import android.app.Activity
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.content.res.ColorStateList
import android.content.res.Configuration
import android.os.Build
import android.text.SpannableString
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.TextUtils
import android.text.style.ImageSpan
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.window.OnBackInvokedCallback
import android.window.OnBackInvokedDispatcher

/** Les couleurs, partagées par tout l'écran. Fond noir : sur un écran OLED, un pixel noir ne consomme presque rien. */
object Style {
    const val PANNEAU = 0xF21C1F25.toInt()
    const val TOUCHE = 0xE62A2F38.toInt()
    const val TRAIT = 0xFF343A45.toInt()
    const val TEXTE = 0xFFE6E9EE.toInt()
    const val DOUX = 0xFF9AA3B0.toInt()
    const val ACCENT = 0xFFE8A33D.toInt()
    const val CHOISI = 0xFF55431F.toInt()
    const val BON = 0xFF3A4C3F.toInt()
    const val ARRET = 0xFF5A2B27.toInt()
}

/**
 * L'écran : l'œil au fond, les commandes par-dessus. Couché, une ou deux manettes ; debout, l'œil et la conversation.
 * « Œil seul » cache tout : le téléphone devient la tête du robot, et le toucher lui parle.
 */
class Ecran(private val a: Activity, private val robot: Robot, private val fais: Actions) {
    interface Actions {
        fun parleDebut(); fun parleFin(); fun principal()
        fun conduis(cote: Float, avant: Float, tourne: Float)
        fun leve(); fun stop(); fun coupeMoteurs(); fun geste(o: Ordre)
        fun relier(); fun chercher(); fun souvenirs(); fun bilan(); fun jauges(): String; fun rafraichis()
        val voix: List<Choix>
        var voixChoisie: Choix; var caractere: Caractere; var curiosite: Int; var microDuRobot: Boolean; var sonDuRobot: Boolean
        fun reglage(nom: String, defaut: Int): Int; fun regle(nom: String, valeur: Int)
    }
    data class Vue(val parler: String, val parlerActif: Boolean, val ecoute: Boolean, val parlerDirect: Boolean, val info: String, val robot: String, val alerte: String,
        val relie: Boolean, val autonome: Boolean, val arme: Boolean, val debout: Boolean)

    val oeil = VueOeil(a, robot)
    var oeilSeul = false; private set
    private val d = a.resources.displayMetrics.density
    private fun dp(v: Int) = (v * d).toInt()
    private val couche get() = a.resources.configuration.orientation == Configuration.ORIENTATION_LANDSCAPE

    private lateinit var racine: FrameLayout
    private lateinit var parler: TextView
    private lateinit var info: TextView
    private lateinit var robotBouton: TextView
    private lateinit var leveBouton: TextView
    private lateinit var stopBouton: TextView
    private lateinit var gestesBouton: TextView
    private var dialogue: TextView? = null
    private var defile: ScrollView? = null
    private var manettes = emptyList<Manette>()
    private var panneau: View? = null
    private var contenu: (() -> View)? = null
    private val texte = SpannableStringBuilder()
    private var derniere = ""
    private var vue: Vue? = null

    // ------------------------------------------------------------ les briques

    private fun fond(couleur: Int, trait: Int = Style.TRAIT, rayon: Int = 10) = RippleDrawable(ColorStateList.valueOf(0x33FFFFFF),
        GradientDrawable().apply { setColor(couleur); cornerRadius = rayon * d; setStroke(dp(1), trait) }, null)

    private fun bouton(texte: String, couleur: Int = Style.TOUCHE, trait: Int = Style.TRAIT, action: () -> Unit) = TextView(a).apply {
        text = texte
        textSize = 14f
        setTextColor(Style.TEXTE)
        gravity = Gravity.CENTER
        maxLines = 2
        ellipsize = TextUtils.TruncateAt.END
        minHeight = dp(44)
        setPadding(dp(14), dp(6), dp(14), dp(6))
        background = fond(couleur, trait)
        isClickable = true; isFocusable = true
        setOnClickListener { action() }
    }

    private fun mots(taille: Float, couleur: Int = Style.TEXTE) = TextView(a).apply { textSize = taille; setTextColor(couleur) }
    private fun poids(l: Int = 0, h: Int = WRAP_CONTENT, p: Float = 1f) = LinearLayout.LayoutParams(l, h, p)
    private fun marge(l: Int, h: Int, gauche: Int = 0, haut: Int = 0, droite: Int = 0, bas: Int = 0) = LinearLayout.LayoutParams(l, h).apply { setMargins(dp(gauche), dp(haut), dp(droite), dp(bas)) }
    private fun rang(vararg v: View) = LinearLayout(a).apply { isBaselineAligned = false; gravity = Gravity.CENTER_VERTICAL; v.forEachIndexed { i, x -> addView(x, marge(WRAP_CONTENT, WRAP_CONTENT, if (i > 0) 8 else 0)) } }

    // ------------------------------------------------------------ la construction

    fun construit() {
        oeil.relief = fais.reglage("relief", 1)
        (oeil.parent as? FrameLayout)?.removeView(oeil)
        panneau = null
        racine = FrameLayout(a).apply { setBackgroundColor(Color.BLACK) }
        dialogue = null; defile = null; manettes = emptyList()
        fabriqueBoutons()
        if (oeilSeul) seul() else if (couche) horizontal() else vertical()
        a.setContentView(racine)
        a.window.insetsController?.let { c ->
            c.systemBarsBehavior = WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            if (couche || oeilSeul) c.hide(WindowInsets.Type.systemBars()) else c.show(WindowInsets.Type.systemBars())
        }
        vue?.let { montre(it) }
        contenu?.let { ouvre(it) }
    }

    private fun fabriqueBoutons() {
        info = mots(15f).apply { gravity = Gravity.CENTER; maxLines = 3; ellipsize = TextUtils.TruncateAt.END; setShadowLayer(6 * d, 0f, 0f, Color.BLACK) }
        parler = bouton("", Style.ACCENT, Style.ACCENT) { fais.principal() }.apply {
            textSize = 17f; minWidth = dp(150); minHeight = dp(56); background = fond(Style.ACCENT, Style.ACCENT, 28)
            parle(this)
        }
        robotBouton = bouton("") { if (vue?.relie == true) options() else fais.relier() }.apply { maxLines = 1; maxWidth = dp(230) }
        leveBouton = bouton("") { fais.leve() }.apply { maxLines = 1 }
        stopBouton = bouton("", Style.ARRET, 0xFF8D443D.toInt()) { fais.stop() }.apply { maxLines = 1 }
        gestesBouton = bouton("Gestes") { gestes() }
    }

    /** Appui tenu : on parle tant qu'on tient. Appui bref : il écoute jusqu'au silence. */
    private fun parle(v: View) = v.setOnTouchListener { _, e ->
        if (vue?.parlerDirect != true) false else {
            if (e.action == MotionEvent.ACTION_DOWN) fais.parleDebut()
            if (e.action == MotionEvent.ACTION_UP || e.action == MotionEvent.ACTION_CANCEL) fais.parleFin()
            true
        }
    }

    private fun bords(v: View, l: Int, h: Int) = v.setOnApplyWindowInsetsListener { x, i ->
        val b = i.getInsets(if (couche || oeilSeul) WindowInsets.Type.displayCutout() else WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout())
        // Couché, le trou de la caméra n'est que d'un côté : même marge des deux côtés, pour garder l'œil au centre
        val cote = if (couche) maxOf(b.left, b.right) else 0
        x.setPadding(dp(l) + maxOf(b.left, cote), dp(h) + b.top, dp(l) + maxOf(b.right, cote), dp(h) + b.bottom)
        i
    }

    private fun horizontal() {
        racine.addView(oeil, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT).apply { setMargins(0, dp(20), 0, dp(66)) })
        val deux = fais.reglage("manettes", 2) == 2
        val cadre = FrameLayout(a).also { bords(it, 14, 12) }
        cadre.addView(rang(robotBouton, leveBouton), FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.TOP or Gravity.START))
        cadre.addView(rang(stopBouton, optionsBouton()), FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.TOP or Gravity.END))
        val taille = dp(136)
        // Les deux manettes partent ensemble dans un même ordre : on peut marcher et tourner à la fois
        var cote = 0f; var avant = 0f; var tourne = 0f
        val marche = Manette(a, "marcher") { x, y -> avant = y; if (deux) cote = x else tourne = x; fais.conduis(cote, avant, tourne) }
        cadre.addView(marche, FrameLayout.LayoutParams(taille, taille, Gravity.BOTTOM or Gravity.START))
        manettes = listOf(marche)
        if (deux) {
            val vire = Manette(a, "tourner") { x, _ -> tourne = x; fais.conduis(cote, avant, tourne) }
            cadre.addView(vire, FrameLayout.LayoutParams(taille, taille, Gravity.BOTTOM or Gravity.END))
            manettes = manettes + vire
        }
        cadre.addView(LinearLayout(a).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            addView(info, marge(WRAP_CONTENT, WRAP_CONTENT, bas = 6))
            addView(rang(gestesBouton, parler, seulBouton()), marge(WRAP_CONTENT, WRAP_CONTENT))
        }, FrameLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT, Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL).apply { setMargins(taille + dp(12), 0, taille + dp(12), 0) })
        racine.addView(cadre, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        info.maxLines = 2
    }

    private fun vertical() {
        val colonne = LinearLayout(a).apply { orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER_HORIZONTAL }.also { bords(it, 14, 10) }
        colonne.addView(LinearLayout(a).apply { isBaselineAligned = false; gravity = Gravity.CENTER_VERTICAL; addView(robotBouton); addView(View(a), poids(h = 1)); addView(optionsBouton()) }, marge(MATCH_PARENT, WRAP_CONTENT))
        colonne.addView(FrameLayout(a).apply { addView(oeil, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT)) }, marge(MATCH_PARENT, dp(230), haut = 8, bas = 8))
        dialogue = mots(16f, 0xFFC9CED6.toInt()).apply { setTextIsSelectable(true); text = texte; setLineSpacing(0f, 1.1f) }
        defile = ScrollView(a).apply { addView(dialogue); isVerticalFadingEdgeEnabled = true; setFadingEdgeLength(dp(24)); post { fullScroll(View.FOCUS_DOWN) } }
        colonne.addView(defile, poids(MATCH_PARENT, 0))
        colonne.addView(info, marge(MATCH_PARENT, WRAP_CONTENT, haut = 8, bas = 10))
        colonne.addView(parler, marge(WRAP_CONTENT, dp(64), bas = 12))
        colonne.addView(LinearLayout(a).apply {
            isBaselineAligned = false
            listOf(leveBouton, gestesBouton, seulBouton(), stopBouton).forEachIndexed { i, v -> addView(v, poids(h = dp(48)).apply { if (i > 0) leftMargin = dp(8) }); v.setPadding(dp(4), 0, dp(4), 0) }
        }, marge(MATCH_PARENT, WRAP_CONTENT))
        listOf(leveBouton, stopBouton).forEach { it.maxLines = 2; it.textSize = 13f }
        parler.minWidth = dp(220)
        racine.addView(colonne, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
    }

    private fun seul() {
        racine.addView(oeil, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        val cadre = FrameLayout(a).also { bords(it, 14, 12) }
        // Tout l'écran sert de bouton pour lui parler
        cadre.isClickable = true
        cadre.setOnClickListener { fais.principal() }
        parle(cadre)
        cadre.addView(bouton("✕") { oeilSeul = false; construit(); fais.rafraichis() }.apply { alpha = 0.45f; contentDescription = "Revenir aux commandes" }, FrameLayout.LayoutParams(dp(48), dp(48), Gravity.TOP or Gravity.END))
        cadre.addView(info, FrameLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT, Gravity.BOTTOM).apply { bottomMargin = dp(10) })
        racine.addView(cadre, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
    }

    private fun seulBouton() = bouton("Œil") { oeilSeul = true; ferme(); construit(); fais.rafraichis() }
    private fun optionsBouton() = bouton("Options") { options() }

    // ------------------------------------------------------------ ce qui change

    fun montre(v: Vue) {
        val avant = vue
        vue = v
        parler.text = v.parler
        parler.isEnabled = v.parlerActif
        parler.setTextColor(if (v.parlerActif) 0xFF1B1408.toInt() else Style.DOUX)
        parler.background = fond(if (!v.parlerActif) 0xFF2A2F38.toInt() else if (v.ecoute) 0xFF6CC58D.toInt() else Style.ACCENT, if (!v.parlerActif) Style.TRAIT else if (v.ecoute) 0xFF6CC58D.toInt() else Style.ACCENT, 28)
        if (!v.ecoute) info.text = v.alerte.ifEmpty { v.info }.ifEmpty { if (defile == null) derniere else "" }
        info.visibility = if (info.text.isEmpty()) View.GONE else View.VISIBLE
        robotBouton.text = (if (v.relie) "● " else "○ ") + v.robot
        leveBouton.text = if (v.debout) "Se coucher" else "Se lever"
        stopBouton.text = if (v.arme) "Stop" else "Réarmer"
        // Sans robot, ces commandes n'ont pas d'effet
        if (couche) { leveBouton.visibility = if (v.relie) View.VISIBLE else View.GONE; stopBouton.visibility = leveBouton.visibility }
        else for (b in listOf(leveBouton, stopBouton)) { b.isEnabled = v.relie; b.alpha = if (v.relie) 1f else 0.4f }
        val conduit = v.relie && v.arme && v.debout
        manettes.forEach { if (it.isEnabled != conduit) it.isEnabled = conduit }
        if (avant != null && (avant.relie != v.relie || avant.arme != v.arme || avant.autonome != v.autonome)) contenu?.let { ouvre(it) }
    }

    /** Ce qu'il est en train d'entendre. */
    fun entend(texte: String, volume: Float) {
        info.visibility = View.VISIBLE
        info.text = texte + "\n" + "▮".repeat((volume * 60).toInt().coerceIn(1, 12))
    }

    fun ecris(ligne: String) {
        derniere = ligne
        ajoute("$ligne\n\n")
        if (defile == null && !(vue?.ecoute ?: false)) { info.text = ligne; info.visibility = View.VISIBLE }
    }

    /** Ce qu'il a vu, dans la conversation. L'image n'est gardée nulle part ailleurs. */
    fun image(photo: Bitmap) = ajoute(SpannableString(" \n\n").apply { setSpan(ImageSpan(a, photo), 0, 1, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE) })

    fun vide() { texte.clear(); derniere = ""; dialogue?.text = "" }

    private fun ajoute(t: CharSequence) {
        texte.append(t)
        if (texte.length > 6000) texte.delete(0, texte.length - 5000)
        dialogue?.text = texte
        defile?.let { it.post { it.fullScroll(View.FOCUS_DOWN) } }
    }

    // ------------------------------------------------------------ les panneaux

    private var retour: OnBackInvokedCallback? = null

    private fun ouvre(fabrique: () -> View) {
        val hauteur = (panneau?.findViewWithTag<ScrollView>("defile"))?.scrollY ?: 0
        panneau?.let { racine.removeView(it) }
        contenu = fabrique
        val feuille = LinearLayout(a).apply {
            orientation = LinearLayout.VERTICAL
            background = GradientDrawable().apply { setColor(Style.PANNEAU); cornerRadius = 14 * d; setStroke(dp(1), Style.TRAIT) }
            isClickable = true
            addView(ScrollView(a).apply { tag = "defile"; addView(fabrique()); post { scrollTo(0, hauteur) } }, poids(MATCH_PARENT, WRAP_CONTENT))
            addView(bouton("Fermer") { ferme() }, marge(MATCH_PARENT, dp(44), 14, 4, 14, 12))
        }
        val voile = FrameLayout(a).also { bords(it, 12, 12) }
        voile.isClickable = true
        voile.setOnClickListener { ferme() }
        voile.addView(feuille, if (couche) FrameLayout.LayoutParams(dp(400), WRAP_CONTENT, Gravity.END or Gravity.TOP) else FrameLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT, Gravity.BOTTOM))
        racine.addView(voile, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        voile.requestApplyInsets()
        panneau = voile
        if (Build.VERSION.SDK_INT >= 33 && retour == null) retour = OnBackInvokedCallback { ferme() }.also { a.onBackInvokedDispatcher.registerOnBackInvokedCallback(OnBackInvokedDispatcher.PRIORITY_DEFAULT, it) }
    }

    private fun ferme() {
        panneau?.let { racine.removeView(it) }
        panneau = null
        contenu = null
        robot.forcee = null
        if (Build.VERSION.SDK_INT >= 33) retour?.let { a.onBackInvokedDispatcher.unregisterOnBackInvokedCallback(it) }
        retour = null
    }

    private fun rouvre() { contenu?.let { ouvre(it) } }

    private fun colonne(titre: String, remplis: LinearLayout.() -> Unit) = LinearLayout(a).apply {
        orientation = LinearLayout.VERTICAL
        setPadding(dp(14), dp(14), dp(14), dp(8))
        addView(mots(18f).apply { text = titre; typeface = android.graphics.Typeface.DEFAULT_BOLD })
        remplis()
    }

    private fun LinearLayout.titre(nom: String) = addView(mots(13f, Style.DOUX).apply { text = nom }, marge(MATCH_PARENT, WRAP_CONTENT, haut = 14, bas = 6))
    private fun LinearLayout.note(texte: String) = addView(mots(13f, Style.DOUX).apply { text = texte }, marge(MATCH_PARENT, WRAP_CONTENT, haut = 6))

    /** Plusieurs choix côte à côte, l'un d'eux allumé. */
    private fun <T> LinearLayout.choix(nom: String, options: List<Pair<String, T>>, actuel: T, parRang: Int = 3, choisit: (T) -> Unit) {
        titre(nom)
        grille(options.map { (texte, valeur) -> bouton(texte, if (valeur == actuel) Style.CHOISI else Style.TOUCHE, if (valeur == actuel) Style.ACCENT else Style.TRAIT) { choisit(valeur); rouvre() }.apply { isSelected = valeur == actuel } }, parRang)
    }

    private fun LinearLayout.grille(vues: List<View>, parRang: Int) = vues.chunked(parRang).forEachIndexed { i, ligne ->
        addView(LinearLayout(a).apply {
            isBaselineAligned = false
            ligne.forEachIndexed { j, v -> v.setPadding(dp(6), dp(4), dp(6), dp(4)); addView(v, poids(h = MATCH_PARENT).apply { if (j > 0) leftMargin = dp(8) }) }
            repeat(if (vues.size > parRang) parRang - ligne.size else 0) { addView(View(a), poids(h = MATCH_PARENT).apply { leftMargin = dp(8) }) }
        }, marge(MATCH_PARENT, WRAP_CONTENT, haut = if (i > 0) 8 else 0))
    }

    private fun gestes() = ouvre { colonne("Gestes") {
        if (vue?.relie != true) { note("Reliez d'abord un robot ou le simulateur."); return@colonne }
        if (vue?.autonome != true) note("Donnez-lui d'abord la main : touche K dans le simulateur, ou L1+B sur la manette. Sinon, il refuse les gestes.")
        titre("Il les fait tout de suite, même endormi")
        grille(listOf(Ordre.SALUE, Ordre.DANSE, Ordre.BALANCE, Ordre.RIT, Ordre.TAPE, Ordre.FORT, Ordre.DEFEND, Ordre.HAUT, Ordre.BAS).map { o -> bouton(o.bouton) { fais.geste(o) } }, 3)
        titre("En cas d'urgence")
        grille(listOf(bouton(if (vue?.arme == false) "Réarmer les moteurs" else "Couper les moteurs", Style.ARRET, 0xFF8D443D.toInt()) { if (vue?.arme == false) fais.stop() else fais.coupeMoteurs() }), 1)
    } }

    private fun options() = ouvre { colonne("Options") {
        choix("Caractère", Caractere.entries.map { it.nom to it }, fais.caractere, 2) { fais.caractere = it }
        choix("Voix", fais.voix.map { it.nom to it }, fais.voixChoisie) { fais.voixChoisie = it }
        choix("Manettes, téléphone couché", listOf("Une seule" to 1, "Deux : marcher et tourner" to 2), fais.reglage("manettes", 2)) { fais.regle("manettes", it); construit() }
        choix("Effet hologramme", listOf("Éteint" to 0, "Normal" to 1, "Fort" to 2), oeil.relief) { fais.regle("relief", it); oeil.relief = it }
        choix("Essayer une expression", OeilLibre.NOMS.map { (code, nom) -> nom to code }, robot.forcee ?: "") { robot.forcee = if (robot.forcee == it) null else it }
        note("Le robot relié la montre aussi. Fermer ce panneau lui rend son regard.")
        choix("Curiosité, quand il a la main", listOf("Éteinte" to 0, "Il regarde" to 1, "Il joue" to 2), fais.curiosite) { fais.curiosite = it }
        note("Quand il joue, il va toucher ce qui l'intéresse : au sol seulement, sous surveillance.")
        choix("Lui parler par", listOf("Le téléphone" to false, "Le micro du robot" to true), fais.microDuRobot) { fais.microDuRobot = it }
        choix("Sa voix sort", listOf("Du robot" to true, "Du téléphone" to false), fais.sonDuRobot) { fais.sonDuRobot = it }
        titre("Le reste")
        grille(listOf(bouton("Adresse du robot") { ferme(); fais.relier() }, bouton("Ce qu'il retient") { ferme(); fais.souvenirs() }, bouton("Copier le bilan") { ferme(); fais.bilan() }), 3)
        note(fais.jauges())
        grille(listOf(bouton(Credits.TITRE) { credits() }), 1)
    } }

    private var outils = false

    private fun credits() {
        outils = false
        panneau?.let { racine.removeView(it) }      // pour repartir du haut de la page
        panneau = null
        ouvre { colonne(Credits.TITRE) {
            // Couché, l'œil reste visible à côté du panneau
            if (!couche) addView(VueOeil(a, robot).also { it.relief = oeil.relief }, marge(MATCH_PARENT, dp(150), haut = 10))
            addView(mots(17f).apply { text = Credits.PHRASE; gravity = Gravity.CENTER }, marge(MATCH_PARENT, WRAP_CONTENT, haut = 10))
            for (p in Credits.PARTIES) {
                titre(p.titre)
                addView(mots(15f).apply { text = p.texte }, marge(MATCH_PARENT, WRAP_CONTENT, bas = if (p.liens.isEmpty()) 0 else 8))
                if (p.liens.isNotEmpty()) grille(p.liens.map { (nom, lien) -> bouton(nom) { visite(lien) } }, 2)
            }
            titre("Outils utilisés")
            grille(listOf(bouton(if (outils) "Replier la liste" else "Voir la liste : Claude, Gemma, Kyutai, Kroko…") { outils = !outils; rouvre() }), 1)
            if (outils) for (o in Credits.OUTILS) note(o)
        } }
    }

    private fun visite(lien: String) {
        try { a.startActivity(android.content.Intent(android.content.Intent.ACTION_VIEW, android.net.Uri.parse(lien))) }
        catch (_: android.content.ActivityNotFoundException) { info.text = lien }
    }
}

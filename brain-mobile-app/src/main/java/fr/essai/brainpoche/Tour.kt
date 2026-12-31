package fr.essai.brainpoche

import kotlin.math.abs

/**
 * « Fais le tour et décris-moi les objets », « combien d'objets dans la pièce ? » : il tourne sur place, regarde huit fois, et nomme
 * chaque objet. De loin, le modèle se trompe de nom : il repère, puis regarde de près avant de nommer. Sans Android ici.
 */
class Tour(
    private val robot: Robot,
    private val demande: (String, ByteArray, Int) -> String,
    private val situe: (String, ByteArray) -> FloatArray?,
    private val decoupe: (ByteArray, FloatArray, Int, Int) -> ByteArray,   // image, morceau, largeur et hauteur voulues
    private val vu: (ByteArray) -> Unit = {},
    private val note: (String) -> Unit = {},
    private val trouve: (String) -> Unit,                                 // un objet de plus : il le dit en tournant
    private val encore: () -> Boolean,
) {
    private class Objet(val nom: String, val angle: Double)
    private val objets = mutableListOf<Objet>()
    val noms get() = objets.map { it.nom }
    enum class Fin { FINI, SANS_CAMERA, COUPE }

    fun fais(): Fin {
        for (i in 0 until REGARDS) {
            if (!encore() || !robot.etat.autonome) return Fin.COUPE
            Thread.sleep(400)   // l'image a un peu de retard sur le corps
            val photo = robot.photo() ?: return Fin.SANS_CAMERA
            vu(photo)
            regarde(photo, i * PAS)
            if (!encore()) return Fin.COUPE
            robot.tourne(PAS)   // au dernier regard aussi : il revient où il était
            if (!robot.attends(encore)) return Fin.COUPE
        }
        return Fin.FINI
    }

    private fun regarde(photo: ByteArray, cap: Double) {
        // Le milieu de l'image seulement, agrandi : sur les côtés et en bas, il n'y a que ses pattes
        val milieu = decoupe(photo, MILIEU, 640, 350)
        val ici = mutableListOf<Double>()
        val nommes = liste(demande(DEMANDE, milieu, 30))
        // Mal nommé de loin, un objet est introuvable sous ce nom : il cherche alors « un jouet », sans plus de précision
        for (o in nommes + if (nommes.isEmpty()) emptyList() else listOf("jouet")) {
            if (o == "jouet" && ici.size >= nommes.size) break
            if (!encore()) return
            val b = situe(o, milieu)?.let { dans(MILIEU, it) }
            if (b == null) { note("$o ?"); continue }   // nommé, mais introuvable dans l'image : inventé
            val angle = Pilote.angle(b)
            if (ici.any { abs(it - angle) < 7 }) continue
            ici += angle
            if (!encore()) return
            val nom = nom(demande(NOMME, decoupe(photo, marge(b), 320, 320), 12)) ?: continue
            if (!encore()) return
            if (deja(nom, cap + angle)) { note("$nom déjà vu"); continue }
            objets += Objet(nom, cap + angle)
            note("$nom ${"%.0f".format(cap + angle)}°")
            trouve(nom)
        }
    }

    private fun deja(nom: String, cap: Double) = objets.any { val e = abs(it.angle - cap) % 360; minOf(e, 360 - e) < MEME && Jeu.pareil(it.nom, nom) }

    companion object {
        const val REGARDS = 8
        const val PAS = 45.0
        const val MEME = 40.0
        val MILIEU = floatArrayOf(.22f, .33f, .8f, .75f)
        const val DEMANDE = "Quels jouets ou objets sont posés par terre dans cette image ? Trois au plus, chacun en deux ou trois mots avec sa couleur, séparés par des virgules. " +
            "Ne parle pas du robot, des murs ni du sol. S'il n'y en a pas, réponds : rien."
        const val NOMME = "Quel est cet objet ? Réponds en trois mots au plus, avec sa couleur."

        fun liste(texte: String) = texte.split(',', '\n').map { it.trim(' ', '.').lowercase() }.filter { it.length in 3..40 && it != "rien" }.distinct().take(3)
        private val PAS_UN_OBJET = Regex("\\b(?:murs?|sol|parquet|plancher|plafond|robot|patte|bras|rien|image|surface|lettre|metal\\w*)\\b")
        fun nom(texte: String): String? = texte.substringBefore('\n').trim(' ', '.', '!').lowercase().replace("rabbit", "lapin").replace("teddy bear", "ours").replace("duck", "canard").removePrefix("un ").removePrefix("une ").takeIf { it.length in 3..40 && !PAS_UN_OBJET.containsMatchIn(simplifie(it)) }

        /** Du morceau d'image à l'image entière. */
        fun dans(m: FloatArray, b: FloatArray) = floatArrayOf(m[0] + b[0] * (m[2] - m[0]), m[1] + b[1] * (m[3] - m[1]), m[0] + b[2] * (m[2] - m[0]), m[1] + b[3] * (m[3] - m[1]))
        private fun marge(b: FloatArray) = floatArrayOf((b[0] - .02f).coerceAtLeast(0f), (b[1] - .02f).coerceAtLeast(0f), (b[2] + .02f).coerceAtMost(1f), (b[3] + .02f).coerceAtMost(1f))

        private const val OBJETS = "(?:objets?|jouets?|choses|trucs|tout ce que tu vois|ce qu il y a)"
        private const val TOURNE = "(?:(?:fais|faire|fasses|fait|refais) (?:moi )?(?:un |le |ton )?(?:petit |autre )?tour|sur toi meme|tournes? (?:tout )?autour de toi|^(?:\\w+ )?le tour\\b)"
        private val PAS_ICI = Regex("\\b(?:pas|joue|jouer|touche|va(?:s)? .*(?:voir|vers|jouer)|(?:j ai|on a|il a|elle a|nous avons) fait|tour (?:du|des|de (?:la|l|ma|mon|ton|cette|magie|cartes?|chant))|demi tour)\\b")
        private val LISTE = listOf(
            Regex("$TOURNE.*\\b(?:$OBJETS|decris|raconte|dis moi|nomme|compte)\\b"),
            Regex("^(?:\\w+ )*(?:fais|faire) le tour$"),
            Regex("\\bcombien (?:tu vois |il y a |y a t il |vois tu |est ce qu il y a |est ce que tu vois )?(?:d |de )?$OBJETS\\b"),
            Regex("\\b(?:comptes?|compter|liste|cite|nomme|enumere|decris|decrire|decouvre|decouvrir|montre)\\b.*\\b$OBJETS\\b.*\\b(?:autour|piece|vois|chambre|salon)\\b|\\b(?:comptes?|compter|liste|nommes?|nommer|enumere|decris|decrire|decouvre)(?: moi)?(?: un peu)? (?:tous |toutes )?(?:les|tes|ces) $OBJETS\\b"),
            Regex("\\b(?:quels|quelles|qu est ce qu il y a|il y a|y a t il|vois tu|que vois tu|qu est ce que tu vois|regarde)\\b.*\\bautour de toi\\b|\\bautour de toi\\b.*\\b$OBJETS\\b"),
        )
        private val SEUL = Regex("\\b$TOURNE\\b|\\btourne (?:sur toi meme|en rond)\\b|\\btour complet\\b")
        fun compte(phrase: String) = Regex("\\b(?:combien|comptes?|compter)\\b").containsMatchIn(simplifie(phrase))
        /** Demande-t-on de faire le tour des objets ? */
        fun desObjets(phrase: String) = simplifie(phrase).let { p -> !PAS_ICI.containsMatchIn(p) && LISTE.any { it.containsMatchIn(p) } }
        /** « Fais un tour sur toi-même » : tourner, sans rien raconter. */
        fun surLuiMeme(phrase: String) = simplifie(phrase).let { p -> !PAS_ICI.containsMatchIn(p) && SEUL.containsMatchIn(p) }

        fun resume(noms: List<String>, compte: Boolean, fini: Boolean): String = when {
            noms.isEmpty() -> if (fini) "J'ai fait le tour, et je n'ai vu aucun objet." else "Je m'arrête là. Je n'ai encore vu aucun objet."
            !fini -> "Je m'arrête là. J'en ai vu ${noms.size}."
            compte -> "J'ai fini. J'ai compté ${noms.size} objet${if (noms.size > 1) "s" else ""}. J'en ai peut-être manqué, derrière mes pattes."
            else -> "Voilà, j'ai fait le tour : ${noms.size} objet${if (noms.size > 1) "s" else ""}. Lequel tu préfères ?"
        }
    }
}

package fr.essai.brainpoche

import kotlin.math.abs

/**
 * Quand regarder de soi-même : après un déplacement, puis toutes les vingt secondes. L'image est d'abord comparée aux dernières,
 * ce qui ne coûte presque rien ; le modèle ne la voit que si elle est nouvelle. Sans Android ici.
 */
class Curiosite {
    private var bougeait = false
    private var prochain = 0L
    private val dernieres = ArrayDeque<IntArray>()
    private val remarques = ArrayDeque<String>()
    private var cote = false
    private var deLuiMeme = false   // ce mouvement-là n'appelle pas un nouveau regard
    private var parle = -REMARQUE_MS
    private var vu = ""
    private var vuA = 0L

    /** À appeler régulièrement. Vrai si c'est le moment de prendre une image. */
    fun moment(maintenant: Long, bouge: Boolean): Boolean {
        if (bouge) { bougeait = true; return false }
        if (bougeait) { bougeait = false; if (deLuiMeme) deLuiMeme = false else prochain = maintenant + POSE_MS }
        if (maintenant < prochain) return false
        prochain = maintenant + REGARD_MS
        return true
    }

    /** gris : l'image réduite à quelques points, de 0 à 255. */
    fun aChange(gris: IntArray): Boolean {
        if (dernieres.any { d -> d.size == gris.size && gris.indices.sumOf { abs(gris[it] - d[it]) } <= SEUIL * gris.size }) return false
        dernieres += gris
        if (dernieres.size > 6) dernieres.removeFirst()
        return true
    }

    /** Rien de neuf devant : un coup d'œil d'un côté, puis de l'autre la fois suivante. */
    fun ailleurs(): Ordre { cote = !cote; deLuiMeme = true; return if (cote) Ordre.VERS_GAUCHE else Ordre.VERS_DROITE }

    fun demande() = DEMANDE + if (remarques.isEmpty()) "" else " Tu as déjà dit : ${remarques.joinToString(" ") { "« $it »" }} Parle d'une autre chose, sans te répéter."

    /** Note ce qu'il a vu. Vrai s'il peut en parler : pas plus d'une remarque par minute. */
    fun note(texte: String, maintenant: Long): Boolean {
        vu = texte
        remarques += texte
        if (remarques.size > 2) remarques.removeFirst()
        vuA = maintenant
        if (maintenant - parle < REMARQUE_MS) return false
        parle = maintenant
        return true
    }

    /** À glisser dans la question suivante, une seule fois. */
    fun souvenir(maintenant: Long): String {
        if (vu.isEmpty() || maintenant - vuA > OUBLI_MS) return ""
        val minutes = (maintenant - vuA) / 60_000
        return "${if (minutes == 0L) "À l'instant" else "Il y a $minutes min"}, ta caméra t'a montré : « $vu »".also { vu = "" }
    }

    companion object {
        const val REGARD_MS = 20_000L
        const val POSE_MS = 1000L
        const val REMARQUE_MS = 60_000L
        const val OUBLI_MS = 600_000L
        const val SEUIL = 8
        const val DEMANDE = "Tu es un petit robot curieux. Choisis un seul objet de cette image et dis en une phrase courte sa couleur et où il est, en commençant par « Je vois ». N'invente rien. Ne parle ni des murs ni du sol. Les pattes beiges et noires sur les côtés sont les tiennes : n'en parle pas."
    }
}

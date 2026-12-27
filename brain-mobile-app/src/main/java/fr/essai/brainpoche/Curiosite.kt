package fr.essai.brainpoche

import kotlin.math.abs

/**
 * Quand regarder de soi-même : après un déplacement, puis chaque minute. L'image est d'abord comparée à la précédente,
 * ce qui ne coûte presque rien ; le modèle ne la voit que si elle a changé. Sans Android ici.
 */
class Curiosite {
    private var bougeait = false
    private var prochain = 0L
    private var derniere: IntArray? = null
    private var parle = -REMARQUE_MS
    private var vu = ""
    private var vuA = 0L

    /** À appeler régulièrement. Vrai si c'est le moment de prendre une image. */
    fun moment(maintenant: Long, bouge: Boolean): Boolean {
        if (bouge) { bougeait = true; return false }
        if (bougeait) { bougeait = false; prochain = maintenant + POSE_MS }
        if (maintenant < prochain) return false
        prochain = maintenant + REGARD_MS
        return true
    }

    /** gris : l'image réduite à quelques points, de 0 à 255. */
    fun aChange(gris: IntArray): Boolean {
        val d = derniere
        val change = d == null || d.size != gris.size || gris.indices.sumOf { abs(gris[it] - d[it]) } > SEUIL * gris.size
        if (change) derniere = gris
        return change
    }

    /** Note ce qu'il a vu. Vrai s'il peut en parler : pas plus d'une remarque toutes les trois minutes. */
    fun note(texte: String, maintenant: Long): Boolean {
        vu = texte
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
        const val REGARD_MS = 60_000L
        const val POSE_MS = 1000L
        const val REMARQUE_MS = 180_000L
        const val OUBLI_MS = 600_000L
        const val SEUIL = 8
        const val DEMANDE = "Dis en une phrase courte ce que tu vois, en commençant par « Je vois ». Les pattes beiges et noires sur les côtés sont les tiennes : n'en parle pas."
    }
}

package fr.essai.brainpoche

import kotlin.math.PI
import kotlin.math.sin

/** Sa respiration : une petite oscillation du corps, en fraction de ce que permet rocky_look (1 = 8 mm de haut, 5 degrés de nez). */
class Souffle {
    var hauteur = 0.0; private set
    var nez = 0.0; private set
    private var phase = 0.0
    private var ampleur = 0.0
    private var base = 0.0

    fun avance(s: Double, marche: Boolean, somnole: Boolean) {
        phase = (phase + s / (if (somnole) 7.0 else if (marche) 2.8 else 4.5)) % 1.0
        // Il s'affaisse et se redresse en douceur
        val part = (s / 1.5).coerceAtMost(1.0)
        ampleur += ((if (somnole) 0.6 else if (marche) 0.35 else 0.5) - ampleur) * part
        base += ((if (somnole) -0.7 else 0.0) - base) * part
        hauteur = base + ampleur * sin(2 * PI * phase)
        nez = base * 0.7
    }

    /** Revient droit d'un coup, avant un geste. */
    fun pose() { hauteur = 0.0; nez = 0.0; phase = 0.0; ampleur = 0.0; base = 0.0 }

    companion object {
        /** L'œil quand il somnole : mi-clos, et de temps en temps fermé un instant. Quand il dort : le contraire. */
        fun yeux(humeur: String, maintenant: Long): String? = when (humeur) {
            "somnole" -> if (maintenant % 6500 < 1100) "closed" else "focused"
            "dort" -> if (maintenant % 14000 < 2500) "focused" else "closed"
            else -> null
        }
    }
}

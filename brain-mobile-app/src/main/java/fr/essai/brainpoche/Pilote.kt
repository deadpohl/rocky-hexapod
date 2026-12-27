package fr.essai.brainpoche

import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.atan
import kotlin.math.tan

/**
 * Va vers un objet : une image, un petit déplacement, et on recommence. Sans Android ici, pour l'essayer avec le simulateur.
 * Il ne voit pas les marches ni les petits obstacles : à n'utiliser qu'au sol, sous surveillance.
 */
class Pilote(
    private val robot: Robot,
    private val situe: (String, ByteArray) -> FloatArray?,
    private val vu: (ByteArray) -> Unit,
    private val reposMs: Long = 400,   // l'image de la caméra a un peu de retard sur le corps
    private val note: (String) -> Unit = {},      // le trajet, pour le bilan
    private val apercu: () -> Unit = {},          // la première fois qu'il voit l'objet
    private val encore: () -> Boolean,
) {
    enum class Fin { ARRIVE, FACE, INTROUVABLE, PERDU, BLOQUE, SANS_CAMERA, COUPE }

    fun va(but: But): Fin {
        val debut = System.nanoTime()
        var tours = 0          // regards sans le trouver, de suite
        var cote = 1.0         // de quel côté chercher
        var trouve = false
        var hauteur = 0f       // de l'objet dans l'image, au dernier contrôle
        var fait = 0.0         // mètres marchés depuis
        while (encore() && robot.etat.autonome && (System.nanoTime() - debut) / 1e9 < DUREE_S) {
            Thread.sleep(reposMs)
            val photo = robot.photo() ?: return Fin.SANS_CAMERA
            vu(photo)
            val boite = situe(but.objet, photo)
            if (!encore()) return Fin.COUPE
            if (boite == null) {
                note("rien")
                if (++tours > TOURS) return if (trouve) Fin.PERDU else Fin.INTROUVABLE
                robot.tourne(cote * PAS_DE_RECHERCHE)
            } else {
                tours = 0
                val angle = angle(boite)
                cote = if (angle < 0) -1.0 else 1.0
                val distance = distance(boite)
                note("%.0f° %.1f m".format(angle, distance))
                if (!trouve) { trouve = true; if (but.marcher && distance >= ARRET_M) apercu() }
                when {
                    but.marcher && distance < ARRET_M && abs(angle) < 35 -> return Fin.ARRIVE
                    !but.marcher && abs(angle) <= PRECISION -> return Fin.FACE
                    !but.marcher || abs(angle) > 45 || distance < ARRET_M -> robot.tourne(angle)
                    else -> {
                        // Il se tourne et avance dans la foulée, sans reprendre d'image entre les deux
                        if (abs(angle) > PRECISION) {
                            robot.tourne(angle)
                            if (!robot.attends(encore)) return Fin.COUPE
                        }
                        // Il marche mais l'objet ne grandit pas : pattes bloquées, ou caméra qui n'est pas la sienne
                        val h = boite[3] - boite[1]
                        if (hauteur == 0f || fait >= CONTROLE_M) {
                            if (hauteur > 0f && h < hauteur * 1.1f) return Fin.BLOQUE
                            hauteur = h
                            fait = 0.0
                        }
                        fait += pas(distance)
                        robot.marche(pas(distance))
                    }
                }
            }
            if (!robot.attends(encore)) return Fin.COUPE
        }
        return Fin.COUPE
    }

    companion object {
        const val DUREE_S = 120.0
        const val TOURS = 7                    // un tour complet
        const val PAS_DE_RECHERCHE = 50.0
        const val PRECISION = 14.0
        const val ARRET_M = 0.35
        const val CONTROLE_M = 1.0
        private const val CHAMP = 113.0        // champ de vision horizontal de la caméra du robot, en degrés
        private const val VISAGE_M = 0.15      // largeur d'un visage
        private const val HAUTEUR_M = 0.13     // de la caméra au sol, debout
        private val LARGE = tan(CHAMP / 2 * PI / 180)

        /** Loin, de grands pas ; près, de petits, car la distance est alors bien mesurée. */
        fun pas(distance: Double) = if (distance > 1.5) 0.8 else (distance - ARRET_M + 0.05).coerceIn(0.05, 0.5)

        /** Degrés à tourner pour avoir l'objet en face, à droite si positif. */
        fun angle(b: FloatArray): Double = atan(((b[0] + b[2]) / 2 - 0.5) * 2 * LARGE) * 180 / PI

        /** D'un visage, l'endroit où sont les pieds, comme pour un objet : on s'arrête à un demi-mètre de quelqu'un. */
        fun corps(visage: FloatArray): FloatArray {
            val d = VISAGE_M / (2 * LARGE * (visage[2] - visage[0])) - 0.5
            // Tout en haut de l'image : plus près, le visage sortirait du champ
            val bas = if (d < ARRET_M || visage[1] < 0.1f) 1.0 else 0.5 + HAUTEUR_M / (d * 2 * LARGE * 0.75)
            return floatArrayOf(visage[0], visage[1], visage[2], bas.coerceAtMost(1.0).toFloat().coerceAtLeast(visage[3]))
        }

        /** D'après l'endroit où il touche le sol ; un objet qui remplit l'image est tout près. */
        fun distance(b: FloatArray): Double {
            if (b[2] - b[0] > 0.6f || b[3] > 0.97f) return 0.0
            val sous = (b[3] - 0.5) * 2 * LARGE * 0.75
            return if (sous <= 0.03) 4.0 else HAUTEUR_M / sous
        }
    }
}

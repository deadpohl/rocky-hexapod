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
    private val dureeS: Double = DUREE_S,
    private val tours: Int = TOURS,               // combien de regards de côté pour le trouver
    private val proche: Double = PROCHE_M,        // où finir, du devant du corps à l'objet
    private val verifie: (String, ByteArray, FloatArray) -> Boolean = { _, _, _ -> true },   // est-ce bien lui, vu de près ?
    private val encore: () -> Boolean,
) {
    enum class Fin { ARRIVE, FACE, INTROUVABLE, PERDU, BLOQUE, SANS_CAMERA, COUPE }

    /** Mètres jusqu'au but quand il s'est arrêté, et si le capteur du robot l'a mesuré. */
    var reste: Double? = null
        private set
    var mesure = false
        private set
    /** Vrai si l'objet était plutôt à droite au dernier regard. */
    var aDroite = true
        private set

    fun va(but: But): Fin {
        val debut = System.nanoTime()
        var perdus = 0         // regards sans le trouver, de suite
        var cote = 1.0         // de quel côté chercher
        var trouve = false
        var hauteur = 0f       // de l'objet dans l'image, au dernier contrôle
        var fait = 0.0         // mètres marchés depuis
        var bascules = 0       // l'objet passe d'un côté à l'autre : tourner encore ne sert à rien
        var precedent = 0.0
        while (encore() && robot.etat.autonome && (System.nanoTime() - debut) / 1e9 < dureeS) {
            Thread.sleep(reposMs)
            val photo = robot.photo() ?: return Fin.SANS_CAMERA
            vu(photo)
            var boite = situe(but.objet, photo)
            if (!encore()) return Fin.COUPE
            // De loin, le modèle prend un jouet pour un autre : il regarde l'image de près avant d'y aller, et quand il l'avait perdu
            if (boite != null && (!trouve || perdus > 0) && !verifie(but.objet, photo, boite)) { note("un autre objet"); boite = null }
            if (!encore()) return Fin.COUPE
            if (boite == null) {
                note("rien")
                hauteur = 0f; fait = 0.0
                if (++perdus > tours) return if (trouve) Fin.PERDU else Fin.INTROUVABLE
                // Perdu en route, il est souvent caché par une patte : un petit coup d'œil de chaque côté d'abord
                robot.tourne(if (trouve && perdus == 1) cote * 20 else if (trouve && perdus == 2) -cote * 40 else (if (trouve) -cote else cote) * PAS_DE_RECHERCHE)
            } else {
                perdus = 0
                val angle = angle(boite)
                cote = if (angle < 0) -1.0 else 1.0
                aDroite = angle >= 0
                var distance = distance(boite)
                // Droit devant, le capteur du robot mesure mieux que l'image ; un obstacle plus proche que l'objet compte aussi
                val capteur = if (abs(angle) < 10) robot.mesure() else null
                mesure = capteur != null && capteur < distance * 1.6 + 0.2
                if (mesure) distance = capteur!!
                reste = distance
                note("%.0f° %.2f m%s".format(angle, distance, if (mesure) " mesuré" else ""))
                if (!trouve) { trouve = true; if (but.marcher && distance >= ARRET_M) apercu() }
                bascules = if (abs(angle) <= PRECISION) 0 else if (angle * precedent < 0) bascules + 1 else bascules
                precedent = angle
                val devant = duCorps(angle, distance)
                when {
                    but.marcher && distance < ARRET_M && (abs(angle) < 35 || bascules > 0) -> {
                        // Le dernier pas se fait sans regarder : l'objet est trop près pour être bien vu. Avec le capteur, il s'arrête de lui-même
                        if (!mesure && distance - proche > 0.04) {
                            robot.marche(distance - proche)
                            if (!robot.attends(encore)) return Fin.COUPE
                            reste = proche
                        }
                        robot.mesure()?.takeIf { it < 1 }?.let { reste = it; mesure = true }
                        return Fin.ARRIVE
                    }
                    !but.marcher && (abs(angle) <= PRECISION || bascules > 1) -> return Fin.FACE
                    !but.marcher || abs(angle) > 45 || distance < ARRET_M -> robot.tourne(devant)
                    else -> {
                        // Il se tourne et avance dans la foulée, sans reprendre d'image entre les deux
                        if (abs(angle) > PRECISION) {
                            robot.tourne(devant)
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
        const val PROCHE_M = 0.15              // du devant du corps : ses pattes dépassent d'une dizaine de centimètres
        const val CONTROLE_M = 1.0
        private const val CHAMP = 113.0        // champ de vision horizontal de la caméra du robot, en degrés
        private const val VISAGE_M = 0.15      // largeur d'un visage
        private const val HAUTEUR_M = 0.13     // de la caméra au sol, debout
        private val LARGE = tan(CHAMP / 2 * PI / 180)

        private const val AVANCEE_M = 0.12     // de l'axe où il tourne à la caméra
        /** De combien tourner : la caméra est devant l'axe du corps, et de près, l'angle vu serait trop grand. */
        fun duCorps(angle: Double, distance: Double): Double = (angle * PI / 180).let { a -> kotlin.math.atan2(distance * kotlin.math.sin(a), AVANCEE_M + distance * kotlin.math.cos(a)) * 180 / PI }

        /** Loin, de grands pas ; près, de petits, car la distance est alors bien mesurée. */
        fun pas(distance: Double) = if (distance > 1.5) 0.8 else (distance - ARRET_M + 0.1).coerceIn(0.15, 0.5)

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

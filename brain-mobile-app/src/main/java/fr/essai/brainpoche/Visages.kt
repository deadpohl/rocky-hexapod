package fr.essai.brainpoche

import org.opencv.core.Mat
import org.opencv.core.MatOfByte
import org.opencv.core.Size
import org.opencv.imgcodecs.Imgcodecs
import org.opencv.imgproc.Imgproc
import org.opencv.objdetect.FaceDetectorYN
import org.opencv.objdetect.FaceRecognizerSF
import java.io.File

/**
 * Trouve les visages d'une image et calcule leur empreinte, sur le téléphone : YuNet (licence MIT) et SFace (Apache 2.0), par OpenCV.
 * Quelques centièmes de seconde par image. À utiliser depuis un seul fil ; la bibliothèque opencv_java4 doit être chargée.
 */
class Visages(detecte: File, reconnait: File, val connus: Empreintes) {
    private val yeux = FaceDetectorYN.create(detecte.path, "", Size(320.0, 320.0), 0.7f, 0.3f, 20)
    private val traits = FaceRecognizerSF.create(reconnait.path, "")

    /** Les visages de l'image, du plus grand au plus petit. */
    fun regarde(jpeg: ByteArray): List<Vu> {
        val octets = MatOfByte(*jpeg)
        val image = Imgcodecs.imdecode(octets, Imgcodecs.IMREAD_COLOR)
        octets.release()
        val trouves = Mat()
        try {
            if (image.empty()) return emptyList()
            yeux.setInputSize(image.size())
            yeux.detect(image, trouves)
            // Personne, ou de loin : on regarde de plus près, sur l'image agrandie
            var echelle = 1f
            if ((0 until trouves.rows()).none { trouves.get(it, 2)[0] >= PETIT }) {
                echelle = 2f
                Imgproc.resize(image, image, Size(), 2.0, 2.0, Imgproc.INTER_CUBIC)
                yeux.setInputSize(image.size())
                yeux.detect(image, trouves)
            }
            val l = image.cols().toFloat()
            val h = image.rows().toFloat()
            return (0 until trouves.rows()).map { i ->
                val ligne = trouves.row(i)
                val v = FloatArray(4).also { ligne.get(0, 0, it) }
                ligne to v
            }.filter { (_, v) -> v[2] / echelle >= LARGEUR_MIN }.sortedByDescending { (_, v) -> v[2] * v[3] }.map { (ligne, v) ->
                val droit = Mat()
                val e = Mat()
                traits.alignCrop(image, ligne, droit)
                traits.feature(droit, e)
                val empreinte = FloatArray(e.cols()).also { e.get(0, 0, it) }
                droit.release(); e.release()
                Vu(connus.qui(empreinte), floatArrayOf(v[0] / l, v[1] / h, (v[0] + v[2]) / l, (v[1] + v[3]) / h), empreinte, v[2] / echelle)
            }
        } finally { image.release(); trouves.release() }
    }

    companion object {
        const val LARGEUR_MIN = 11f   // en points, sur l'image d'origine
        const val PETIT = 40.0
    }
}

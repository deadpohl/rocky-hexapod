package fr.essai.brainpoche

import android.annotation.SuppressLint
import android.content.res.AssetManager
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import com.k2fsa.sherpa.onnx.FeatureConfig
import com.k2fsa.sherpa.onnx.OnlineModelConfig
import com.k2fsa.sherpa.onnx.OnlineRecognizer
import com.k2fsa.sherpa.onnx.OnlineRecognizerConfig
import com.k2fsa.sherpa.onnx.OnlineTransducerModelConfig

/** L'écoute : le micro n'est ouvert que pendant l'appui, et le texte est écrit au fil de la parole. */
class Oreille(assets: AssetManager) : AutoCloseable {
    private val modele = OnlineRecognizer(assets, OnlineRecognizerConfig(
        featConfig = FeatureConfig(sampleRate = TAUX, featureDim = 80),
        modelConfig = OnlineModelConfig(
            transducer = OnlineTransducerModelConfig("ecoute/encoder.onnx", "ecoute/decoder.onnx", "ecoute/joiner.onnx"),
            tokens = "ecoute/tokens.txt",
            numThreads = 1,
        ),
        enableEndpoint = false,
    ))

    /** Écoute tant que continuer() est vrai (30 s au plus), puis rend le texte. */
    @SuppressLint("MissingPermission") // vérifiée par l'écran avant l'appel
    fun ecoute(continuer: () -> Boolean, partiel: (String) -> Unit): String {
        val bloc = ShortArray(TAUX / 10)
        val taille = AudioRecord.getMinBufferSize(TAUX, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        val micro = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, TAUX, AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT, maxOf(taille, TAUX * 4))
        val flux = modele.createStream()
        try {
            check(micro.state == AudioRecord.STATE_INITIALIZED) { "micro indisponible" }
            micro.startRecording()
            var lus = 0
            var avant = ""
            // Un bloc de plus après le relâchement : la fin du dernier mot est souvent encore en route.
            var restants = 3
            while (lus < 30 * TAUX) {
                if (!continuer() && restants-- == 0) break
                val n = micro.read(bloc, 0, bloc.size)
                check(n > 0) { "le micro ne répond pas ($n)" }
                lus += n
                flux.acceptWaveform(FloatArray(n) { bloc[it] / 32768f }, TAUX)
                while (modele.isReady(flux)) modele.decode(flux)
                val t = modele.getResult(flux).text
                if (t != avant) { avant = t; partiel(t) }
            }
            micro.stop()
            // Le modèle rend ses derniers mots avec du retard : du silence les fait sortir (calcul seul, sans attente).
            flux.acceptWaveform(FloatArray(TAUX * 2), TAUX)
            flux.inputFinished()
            while (modele.isReady(flux)) modele.decode(flux)
            return modele.getResult(flux).text.trim()
        } finally {
            micro.release()
            flux.release()
        }
    }

    override fun close() = modele.release()

    private companion object { const val TAUX = 16000 }
}

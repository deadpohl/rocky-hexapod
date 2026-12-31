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
import kotlin.math.abs

/** Où en est l'appui : bouton tenu (on écoute jusqu'au relâchement), appui bref (jusqu'au silence), ou fini. */
enum class Appui { TENU, LIBRE, FINI }

/** Décide quand arrêter d'écouter. Sans Android ici, pour pouvoir l'essayer. Un pas = un dixième de seconde. */
class Fin {
    private var stable = 0     // pas sans mot nouveau
    private var calme = 0      // pas sans voix
    private var sommet = 0f
    private var avant = ""
    private var restants = 3   // la fin du dernier mot est souvent encore en route au relâchement

    fun encore(appui: Appui, texte: String, volume: Float): Boolean {
        sommet = maxOf(sommet, volume)
        calme = if (volume > maxOf(0.01f, sommet * 0.15f)) 0 else calme + 1
        stable = if (texte != avant) 0 else stable + 1
        avant = texte
        return when (appui) {
            Appui.TENU -> true
            Appui.FINI -> restants-- > 0
            // Le texte arrive par paquets, jusqu'à 1,3 s après la voix : on se fie d'abord au volume
            Appui.LIBRE -> if (texte.isBlank()) stable < ATTENTE else calme < PAUSE && stable < BRUIT
        }
    }

    companion object {
        const val ATTENTE = 60
        const val PAUSE = 12
        const val BRUIT = 30   // dans une pièce bruyante, le volume ne retombe jamais
    }
}

/** L'écoute : le micro n'est ouvert que pendant l'appui, ou jusqu'au silence après un appui bref, et le texte est écrit au fil de la parole. */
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

    /** Le son le plus fort de la dernière écoute, de 0 à 1 : 0 si le micro n'a rien donné. */
    @Volatile var sommet = 0f
        private set

    /** Le micro du téléphone. */
    @SuppressLint("MissingPermission") // vérifiée par l'écran avant l'appel
    private class MicroTelephone : Micro {
        val taille = AudioRecord.getMinBufferSize(TAUX, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        val micro = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, TAUX, AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT, maxOf(taille, TAUX * 4))
        init {
            if (micro.state != AudioRecord.STATE_INITIALIZED) { micro.release(); error("micro indisponible") }
            micro.startRecording()
        }
        override fun lis(bloc: ShortArray): Int = micro.read(bloc, 0, bloc.size).also { check(it > 0) { "le micro ne répond pas ($it)" } }
        override fun close() { runCatching { micro.stop() }; micro.release() }
    }

    /** Écoute selon l'appui (30 s au plus), puis rend le texte. partiel reçoit le texte et le volume du moment. */
    fun ecoute(appui: () -> Appui, partiel: (String, Float) -> Unit): String = MicroTelephone().use { ecoute(it, appui, { true }, partiel) }

    /** encore : faux abandonne tout de suite, et rend un texte vide. */
    @Synchronized fun ecoute(micro: Micro, appui: () -> Appui, encore: () -> Boolean, partiel: (String, Float) -> Unit): String {
        if (ferme) return ""
        val bloc = ShortArray(TAUX / 10)
        val flux = modele.createStream()
        try {
            var lus = 0
            var avant = ""
            var haut = 0f
            val fin = Fin()
            sommet = 0f
            while (lus < 30 * TAUX) {
                if (!fin.encore(appui(), avant, haut)) break
                if (!encore()) return ""
                val n = micro.lis(bloc)
                if (n == 0) break
                lus += n
                flux.acceptWaveform(FloatArray(n) { bloc[it] / 32768f }, TAUX)
                while (modele.isReady(flux)) modele.decode(flux)
                avant = modele.getResult(flux).text
                haut = 0f
                for (i in 0 until n) haut = maxOf(haut, abs(bloc[i] / 32768f))
                sommet = maxOf(sommet, haut)
                partiel(avant, haut)
            }
            // Le modèle rend ses derniers mots avec du retard : du silence les fait sortir (calcul seul, sans attente).
            flux.acceptWaveform(FloatArray(TAUX * 2), TAUX)
            flux.inputFinished()
            while (modele.isReady(flux)) modele.decode(flux)
            return modele.getResult(flux).text.trim()
        } finally {
            flux.release()
        }
    }

    private var ferme = false
    @Synchronized override fun close() { if (!ferme) { ferme = true; modele.release() } }

    private companion object { const val TAUX = 16000 }
}

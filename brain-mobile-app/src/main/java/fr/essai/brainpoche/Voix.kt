package fr.essai.brainpoche

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.os.SystemClock
import com.k2fsa.sherpa.onnx.OfflineTts
import com.k2fsa.sherpa.onnx.OfflineTtsConfig
import com.k2fsa.sherpa.onnx.OfflineTtsModelConfig
import com.k2fsa.sherpa.onnx.OfflineTtsVitsModelConfig
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit

/** La voix : une phrase est préparée pendant que la précédente se dit. */
class Voix(contexte: Context) : AutoCloseable {
    private val synthese: OfflineTts
    private val piste: AudioTrack
    private val attente = LinkedBlockingQueue<Triple<Int, String, CountDownLatch?>>()
    @Volatile private var tour = 0
    @Volatile private var fini = false
    @Volatile var premierSon = 0L
        private set
    private val fil: Thread
    private var ecrits = 0L   // échantillons confiés à la piste depuis le dernier vidage

    init {
        val donnees = File(contexte.filesDir, "espeak-ng-data")
        copie(contexte, "voix/espeak-ng-data", donnees)
        synthese = OfflineTts(contexte.assets, OfflineTtsConfig(model = OfflineTtsModelConfig(
            vits = OfflineTtsVitsModelConfig(model = "voix/voix.onnx", tokens = "voix/tokens.txt", dataDir = donnees.path),
            numThreads = 2,
        )))
        val taux = synthese.sampleRate()
        piste = AudioTrack.Builder()
            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
            .setAudioFormat(AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_FLOAT).setSampleRate(taux)
                .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
            .setBufferSizeInBytes(taux * 4)   // une seconde
            .build()
        // Sans cela, une phrase plus courte que le tampon ne partirait jamais
        piste.setStartThresholdInFrames(taux / 10)
        fil = Thread({ boucle() }, "voix").apply { start() }
    }

    fun commence() { premierSon = 0 }

    fun dis(phrase: String) { attente.put(Triple(tour, phrase, null)) }

    /** Attend que tout soit dit (ou coupé). */
    fun attends() {
        val fin = CountDownLatch(1)
        attente.put(Triple(tour, "", fin))
        fin.await(90, TimeUnit.SECONDS)
    }

    fun tais() {
        tour++
        piste.pause()
        piste.flush()
    }

    private fun boucle() {
        while (!fini) {
            val (t, phrase, fin) = try { attente.take() } catch (_: InterruptedException) { return }
            if (fin != null) {
                val limite = SystemClock.elapsedRealtime() + ecrits * 1000 / piste.sampleRate + 1000
                while (t == tour && !fini && (piste.playbackHeadPosition.toLong() and 0xffffffffL) < ecrits &&
                    SystemClock.elapsedRealtime() < limite) {
                    try { Thread.sleep(30) } catch (_: InterruptedException) { break }
                }
                piste.pause()   // une piste ouverte sans son garde l'ampli allumé
                fin.countDown()
                continue
            }
            if (t != tour) continue
            try {
                val son = synthese.generate(phrase, sid = 1, speed = 1.12f)   // le narrateur « Pierre »
                joue(t, son.samples)
                joue(t, FloatArray(son.sampleRate / 7))
            } catch (e: Exception) {
                android.util.Log.e("voix", "phrase sautée", e)
            }
        }
    }

    private fun joue(t: Int, son: FloatArray) {
        if (t != tour) return
        if (piste.playState != AudioTrack.PLAYSTATE_PLAYING) { ecrits = 0; piste.flush(); piste.play() }
        if (premierSon == 0L) premierSon = SystemClock.elapsedRealtime()
        var i = 0
        while (i < son.size && t == tour && !fini) {
            val n = piste.write(son, i, minOf(2048, son.size - i), AudioTrack.WRITE_BLOCKING)
            if (n <= 0) return
            i += n
            ecrits += n
        }
    }

    override fun close() {
        fini = true
        tais()
        fil.interrupt()
        fil.join()          // la synthèse en cours doit finir avant de libérer le modèle
        piste.release()
        synthese.release()
    }

    private fun copie(contexte: Context, source: String, cible: File) {
        val temoin = File(cible.parentFile, "espeak-ok")
        if (temoin.exists()) return
        fun va(de: String, vers: File) {
            val dedans = contexte.assets.list(de).orEmpty()
            if (dedans.isEmpty()) contexte.assets.open(de).use { e -> vers.outputStream().use { e.copyTo(it) } }
            else { vers.mkdirs(); dedans.forEach { va("$de/$it", File(vers, it)) } }
        }
        va(source, cible)
        temoin.createNewFile()
    }
}

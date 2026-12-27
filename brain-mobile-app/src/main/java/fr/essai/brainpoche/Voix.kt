package fr.essai.brainpoche

import android.content.Context
import android.content.res.AssetManager
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.os.SystemClock
import com.k2fsa.sherpa.onnx.GeneratedAudio
import com.k2fsa.sherpa.onnx.GenerationConfig
import com.k2fsa.sherpa.onnx.OfflineTts
import com.k2fsa.sherpa.onnx.OfflineTtsConfig
import com.k2fsa.sherpa.onnx.OfflineTtsModelConfig
import com.k2fsa.sherpa.onnx.OfflineTtsPocketModelConfig
import com.k2fsa.sherpa.onnx.OfflineTtsSupertonicModelConfig
import com.k2fsa.sherpa.onnx.OfflineTtsVitsModelConfig
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.CountDownLatch
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit

enum class Famille { PIPER, SUPERTONIC, KYUTAI }

/** Les voix proposées. numero : dans le modèle ; timbre : l'enregistrement que les voix Kyutai imitent. */
enum class Choix(val nom: String, val famille: Famille, val numero: Int = 0, val timbre: String = "") {
    ESTELLE("Estelle", Famille.KYUTAI, timbre = "estelle"),
    JEUNE("Estelle jeune", Famille.KYUTAI, timbre = "estelle_jeune"),
    ENFANT1("Enfant 1", Famille.KYUTAI, timbre = "enfant1"),
    ENFANT2("Enfant 2", Famille.KYUTAI, timbre = "enfant2"),
    CLAIRE("Très aiguë", Famille.KYUTAI, timbre = "claire"),
    GARCON1("Garçon 1", Famille.KYUTAI, timbre = "garcon1"),
    GARCON2("Garçon 2", Famille.KYUTAI, timbre = "garcon2"),
    VIVE("Vive", Famille.KYUTAI, timbre = "vive"),
    DOUCE("Douce", Famille.KYUTAI, timbre = "douce"),
    POSEE("Posée", Famille.KYUTAI, timbre = "posee"),
    ROCKY("Rocky d'origine", Famille.KYUTAI, timbre = "rocky"),
    ROCKY_JEUNE("Rocky jeune", Famille.KYUTAI, timbre = "rocky_jeune"),
    F1("Femme F1", Famille.SUPERTONIC, 0), F2("Femme F2", Famille.SUPERTONIC, 1), F3("Femme F3", Famille.SUPERTONIC, 2),
    F4("Femme F4", Famille.SUPERTONIC, 3), F5("Femme F5", Famille.SUPERTONIC, 4),
    M1("Homme M1", Famille.SUPERTONIC, 5), M2("Homme M2", Famille.SUPERTONIC, 6), M3("Homme M3", Famille.SUPERTONIC, 7),
    M4("Homme M4", Famille.SUPERTONIC, 8), M5("Homme M5", Famille.SUPERTONIC, 9),
    PIERRE("Pierre", Famille.PIPER, 1);

    /** Le nom dans la liste, avec ce que la voix demande au téléphone. */
    val etiquette get() = nom + when (famille) {
        Famille.KYUTAI -> " (la plus lourde)"
        Famille.SUPERTONIC -> " (moyenne)"
        Famille.PIPER -> " (la plus légère)"
    }

    companion object {
        /** Les voix que cette construction contient (Supertonic et les timbres de Rocky sont facultatifs). */
        fun presentes(assets: AssetManager): List<Choix> {
            val timbres = assets.list("voixk/timbres").orEmpty().toSet()
            val supertonic = assets.list("voix10").orEmpty().isNotEmpty()
            return entries.filter {
                when (it.famille) {
                    Famille.KYUTAI -> "${it.timbre}.pcm" in timbres
                    Famille.SUPERTONIC -> supertonic
                    Famille.PIPER -> true
                }
            }
        }
    }
}

/** La voix : une phrase est préparée pendant que la précédente se dit. */
class Voix(contexte: Context, private val choix: Choix) : AutoCloseable {
    private val synthese: OfflineTts
    private val piste: AudioTrack
    private val timbre: FloatArray?
    private val attente = LinkedBlockingQueue<Triple<Int, String, CountDownLatch?>>()
    @Volatile private var tour = 0
    @Volatile private var fini = false
    @Volatile var premierSon = 0L
        private set
    private val fil: Thread
    private var ecrits = 0L   // échantillons confiés à la piste depuis le dernier vidage

    init {
        val modele = when (choix.famille) {
            Famille.PIPER -> {
                val donnees = File(contexte.filesDir, "espeak-ng-data")
                copie(contexte, "voix/espeak-ng-data", donnees)
                OfflineTtsModelConfig(vits = OfflineTtsVitsModelConfig(model = "voix/voix.onnx", tokens = "voix/tokens.txt",
                    dataDir = donnees.path), numThreads = 2)
            }
            Famille.SUPERTONIC -> OfflineTtsModelConfig(supertonic = OfflineTtsSupertonicModelConfig(
                durationPredictor = "voix10/duration_predictor.int8.onnx",
                textEncoder = "voix10/text_encoder.int8.onnx",
                vectorEstimator = "voix10/vector_estimator.int8.onnx",
                vocoder = "voix10/vocoder.int8.onnx",
                ttsJson = "voix10/tts.json",
                unicodeIndexer = "voix10/unicode_indexer.bin",
                voiceStyle = "voix10/voice.bin",
            ), numThreads = 2)
            Famille.KYUTAI -> OfflineTtsModelConfig(pocket = OfflineTtsPocketModelConfig(
                lmFlow = "voixk/flux.onnx",
                lmMain = "voixk/principal.onnx",
                encoder = "voixk/encodeur.onnx",
                decoder = "voixk/decodeur.onnx",
                textConditioner = "voixk/texte.onnx",
                vocabJson = "voixk/vocab.json",
                tokenScoresJson = "voixk/scores.json",
            ), numThreads = 2)
        }
        timbre = if (choix.famille == Famille.KYUTAI) lisTimbre(contexte, choix.timbre) else null
        synthese = OfflineTts(contexte.assets, OfflineTtsConfig(model = modele))
        // Le timbre est analysé une fois, maintenant, plutôt qu'à la première réponse
        if (timbre != null) fabrique("Bonjour.")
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
                val son = fabrique(Lettres.dis(phrase))
                joue(t, son.samples)
                joue(t, FloatArray(son.sampleRate / 7))
            } catch (e: Exception) {
                android.util.Log.e("voix", "phrase sautée", e)
            }
        }
    }

    private fun fabrique(texte: String): GeneratedAudio = when (choix.famille) {
        Famille.PIPER -> synthese.generate(texte, sid = choix.numero, speed = 1.12f)
        Famille.SUPERTONIC -> synthese.generateWithConfig(texte, GenerationConfig(sid = choix.numero, speed = 1.05f,
            numSteps = 8, extra = mapOf("lang" to "fr")))
        // La graine fixe garde la même façon de parler d'une phrase à l'autre
        Famille.KYUTAI -> synthese.generateWithConfig(
            texte.replace(Regex("[«»“”\"()]"), "").replace('’', '\'').replace(':', ','),
            GenerationConfig(referenceAudio = timbre, referenceSampleRate = TAUX_TIMBRE, numSteps = 1,
                extra = mapOf("temperature" to "0.3", "seed" to "1", "max_reference_audio_len" to "12")))
    }

    private fun lisTimbre(contexte: Context, nom: String): FloatArray {
        val octets = contexte.assets.open("voixk/timbres/$nom.pcm").use { it.readBytes() }
        val sons = ByteBuffer.wrap(octets).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
        return FloatArray(sons.remaining()) { sons.get(it) / 32768f }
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

    private companion object { const val TAUX_TIMBRE = 24000 }
}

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
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.CountDownLatch
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import kotlin.math.abs

/** Les voix proposées ; timbre : l'enregistrement que le modèle imite. */
enum class Choix(val nom: String, val timbre: String, val calme: String? = null) {
    ROCKY("Rocky d'origine", "rocky"),
    JEUNE("Estelle jeune", "estelle_jeune"),
    POSEE("Posée", "posee"),
    // La voix d'une personne qui a donné son accord : elle n'est pas dans le dépôt
    PAYSAN_D1("Paysan dauphinois 1", "dauphinois_1", "dauphinois_calme"),
    PAYSAN_D2("Paysan dauphinois 2", "dauphinois_2", "dauphinois_calme"),
    PAYSAN_1("Paysan énervé 1", "paysan_1", "paysan_1_calme"),
    PAYSAN_2("Paysan énervé 2", "paysan_2", "paysan_2_calme"),
    PAYSAN_3("Paysan furieux 1", "paysan_3", "paysan_1_calme"),
    PAYSAN_4("Paysan furieux 2", "paysan_4", "paysan_2_calme");

    companion object {
        /** Celles que cette construction contient : le timbre de Rocky n'est pas dans le dépôt. */
        fun presentes(assets: AssetManager): List<Choix> {
            val timbres = assets.list("voixk/timbres").orEmpty().toSet()
            return entries.filter { "${it.timbre}.pcm" in timbres }
        }
    }
}

/** Le haut-parleur du téléphone. */
class SortieTelephone(private val taux: Int) : Sortie {
    private val piste = AudioTrack.Builder()
        .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT)
            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
        .setAudioFormat(AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_FLOAT).setSampleRate(taux)
            .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
        .setBufferSizeInBytes(taux * 4)   // une seconde
        .build()
    private var ecrits = 0L   // depuis le dernier vidage
    private val volumes = ConcurrentHashMap<Int, Float>()   // par dixième de seconde

    // Sans cela, une phrase plus courte que le tampon ne partirait jamais
    init { piste.setStartThresholdInFrames(taux / 10) }

    private fun entendus() = piste.playbackHeadPosition.toLong() and 0xffffffffL

    override fun ouvre() {
        if (piste.playState == AudioTrack.PLAYSTATE_PLAYING) return
        ecrits = 0
        volumes.clear()
        piste.flush()
        piste.play()
    }

    override fun ecrit(son: FloatArray, debut: Int, nombre: Int): Int {
        var haut = 0f
        for (i in debut until debut + nombre) haut = maxOf(haut, abs(son[i]))
        volumes.merge((ecrits * 10 / taux).toInt(), haut, ::maxOf)
        val n = piste.write(son, debut, nombre, AudioTrack.WRITE_BLOCKING)
        if (n > 0) ecrits += n
        return n
    }

    override fun termine(encore: () -> Boolean) {
        val limite = SystemClock.elapsedRealtime() + ecrits * 1000 / taux + 1000
        while (encore() && entendus() < ecrits && SystemClock.elapsedRealtime() < limite) Thread.sleep(30)
        piste.pause()   // une piste ouverte sans son garde l'ampli allumé
    }

    override fun coupe() { piste.pause(); piste.flush() }
    override fun niveau() = volumes[(entendus() * 10 / taux).toInt()] ?: 0f
    override fun close() = piste.release()
}

/**
 * La voix (Pocket TTS de Kyutai) : une phrase est préparée pendant que la précédente se dit.
 * robot : l'adresse où envoyer le son, ou null pour le téléphone.
 */
class Voix(contexte: Context, choix: Choix, private val robot: () -> String?) : AutoCloseable {
    private val timbre = lisTimbre(contexte, choix.timbre)
    private val timbreCalme = choix.calme?.let { lisTimbre(contexte, it) } ?: timbre
    /** Pour consoler, ou devant des fleurs : celui qui crie d'habitude baisse la voix. */
    @Volatile var doucement = false
    private val synthese = OfflineTts(contexte.assets, OfflineTtsConfig(model = OfflineTtsModelConfig(
        pocket = OfflineTtsPocketModelConfig(
            lmFlow = "voixk/flux.onnx",
            lmMain = "voixk/principal.onnx",
            encoder = "voixk/encodeur.onnx",
            decoder = "voixk/decodeur.onnx",
            textConditioner = "voixk/texte.onnx",
            vocabJson = "voixk/vocab.json",
            tokenScoresJson = "voixk/scores.json",
        ), numThreads = 2)))
    private val telephone: SortieTelephone
    @Volatile private var sortie: Sortie
    private val attente = LinkedBlockingQueue<Triple<Int, String, CountDownLatch?>>()
    @Volatile private var tour = 0
    @Volatile private var fini = false
    @Volatile var premierSon = 0L
        private set
    /** Vrai si le robot n'a pas pu recevoir la dernière réponse : elle est sortie du téléphone. */
    @Volatile var repli = false
        private set
    private val fil: Thread

    init {
        // Le timbre est analysé une fois, maintenant, plutôt qu'à la première réponse
        fabrique("Bonjour.")
        check(synthese.sampleRate() == TAUX) { "voix à ${synthese.sampleRate()} Hz" }
        telephone = SortieTelephone(TAUX)
        sortie = telephone
        fil = Thread({ boucle() }, "voix").apply { start() }
    }

    /** Avant chaque réponse : choisit par où elle sortira. */
    fun commence() {
        premierSon = 0
        doucement = false
        repli = false
        val hote = robot()
        sortie = if (hote == null) telephone else SortieRobot(hote)
    }

    fun niveau() = sortie.niveau()

    fun dis(phrase: String) { attente.put(Triple(tour, phrase, null)) }

    /** Un petit air, avant de parler. */
    fun joue(notes: Notes) { attente.put(Triple(tour, AIR + notes.name, null)) }

    /** Attend que tout soit dit (ou coupé). */
    fun attends() {
        val fin = CountDownLatch(1)
        attente.put(Triple(tour, "", fin))
        fin.await(90, TimeUnit.SECONDS)
    }

    fun tais() {
        tour++
        sortie.coupe()
    }

    private fun boucle() {
        while (!fini) {
            val (t, phrase, fin) = try { attente.take() } catch (_: InterruptedException) { return }
            if (fin != null) {
                try { sortie.termine { t == tour && !fini } } catch (_: InterruptedException) { return }
                fin.countDown()
                continue
            }
            if (t != tour) continue
            try {
                if (phrase.startsWith(AIR)) { joue(t, Notes.valueOf(phrase.removePrefix(AIR)).son(TAUX)); premierSon = 0; continue }
                val son = fabrique(Lettres.dis(phrase))
                joue(t, son.samples)
                joue(t, FloatArray(son.sampleRate / 7))
            } catch (e: Exception) {
                android.util.Log.e("voix", "phrase sautée", e)
            }
        }
    }

    private fun fabrique(texte: String): GeneratedAudio = synthese.generateWithConfig(
        texte.replace(Regex("[«»“”\"()]"), "").replace('’', '\'').replace(':', ','),
        // La graine fixe garde la même façon de parler d'une phrase à l'autre
        GenerationConfig(referenceAudio = if (doucement) timbreCalme else timbre, referenceSampleRate = TAUX, numSteps = 1,
            extra = mapOf("temperature" to "0.3", "seed" to "1", "max_reference_audio_len" to "12")))

    private fun lisTimbre(contexte: Context, nom: String): FloatArray {
        val octets = contexte.assets.open("voixk/timbres/$nom.pcm").use { it.readBytes() }
        val sons = ByteBuffer.wrap(octets).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
        return FloatArray(sons.remaining()) { sons.get(it) / 32768f }
    }

    private fun joue(t: Int, son: FloatArray) {
        if (t != tour) return
        try {
            sortie.ouvre()
            if (t != tour) { sortie.coupe(); return }   // coupé pendant l'ouverture
        } catch (e: IOException) {
            android.util.Log.w("voix", "robot injoignable", e)
            repli = true
            sortie = telephone
            telephone.ouvre()
        }
        if (premierSon == 0L) premierSon = SystemClock.elapsedRealtime()
        var i = 0
        while (i < son.size && t == tour && !fini) {
            val n = sortie.ecrit(son, i, minOf(2048, son.size - i))
            if (n <= 0) return
            i += n
        }
    }

    override fun close() {
        fini = true
        tais()
        fil.interrupt()
        fil.join()          // la synthèse en cours doit finir avant de libérer le modèle
        telephone.close()
        synthese.release()
    }

    private companion object { const val TAUX = 24000; const val AIR = "♪" }
}

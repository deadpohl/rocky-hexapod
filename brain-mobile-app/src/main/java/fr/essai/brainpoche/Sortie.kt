package fr.essai.brainpoche

import java.net.InetSocketAddress
import java.net.Socket
import kotlin.math.abs

/** Par où sort la voix : le téléphone ou le robot. Son mono, 24 kHz. */
interface Sortie : AutoCloseable {
    /** À appeler avant d'écrire ; sans effet si c'est déjà ouvert. Peut échouer (robot injoignable). */
    fun ouvre()
    /** Attend s'il le faut. Rend le nombre d'échantillons pris, 0 si la sortie est coupée. */
    fun ecrit(son: FloatArray, debut: Int, nombre: Int): Int
    /** Attend que tout ce qui est écrit soit entendu, puis ferme jusqu'au prochain ouvre(). */
    fun termine(encore: () -> Boolean)
    /** Silence tout de suite. Depuis n'importe quel fil. */
    fun coupe()
    /** Volume de ce qu'on entend en ce moment, de 0 à 1, pour l'œil. */
    fun niveau(): Float
}

/**
 * Le haut-parleur du robot ou du simulateur : TCP 8091, 16 bits mono à 24 kHz, en temps réel, avec des zéros
 * pendant les silences (docs/protocol.md). La liaison n'est ouverte que le temps de parler. Sans Android ici.
 */
class SortieRobot(private val hote: String, private val port: Int = 8091) : Sortie {
    private val file = ArrayDeque<Short>()
    private val verrou = Object()
    @Volatile private var fini = false
    @Volatile private var vivant = false
    @Volatile private var volume = 0f

    override fun ouvre() {
        // Encore dans le silence de la phrase précédente : on continue sur la même liaison
        synchronized(verrou) { if (vivant) { fini = false; return } }
        val prise = Socket()
        try {
            prise.tcpNoDelay = true
            prise.connect(InetSocketAddress(hote, port), 1500)
        } catch (e: Exception) { prise.close(); throw e }
        synchronized(verrou) { file.clear() }
        fini = false
        vivant = true
        Thread({ envoie(prise) }, "voix-robot").apply { isDaemon = true }.start()
    }

    private fun envoie(prise: Socket) {
        val octets = ByteArray(2 * PAS)
        try {
            prise.use {
                val sortie = it.getOutputStream()
                val debut = System.nanoTime()
                var envoyes = 0L
                var restant = TAUX / 2   // après la fin : une demi-seconde de silence, pour que rien ne soit tronqué
                while (vivant) {
                    var haut = 0
                    synchronized(verrou) {
                        restant = if (fini && file.isEmpty()) restant - PAS else TAUX / 2
                        if (restant <= 0) vivant = false
                        for (i in 0 until PAS) {
                            val s = file.removeFirstOrNull()?.toInt() ?: 0
                            haut = maxOf(haut, abs(s))
                            octets[2 * i] = s.toByte()
                            octets[2 * i + 1] = (s shr 8).toByte()
                        }
                        verrou.notifyAll()
                    }
                    sortie.write(octets)
                    volume = haut / 32768f
                    envoyes += PAS
                    // En avance d'un cinquième de seconde au plus : assez pour les trous du Wi-Fi
                    val avance = envoyes * 1000 / TAUX - (System.nanoTime() - debut) / 1_000_000
                    if (avance > AVANCE_MS) Thread.sleep(avance - AVANCE_MS)
                }
            }
        } catch (_: Exception) {
        } finally {
            volume = 0f
            vivant = false
            synchronized(verrou) { verrou.notifyAll() }
        }
    }

    override fun ecrit(son: FloatArray, debut: Int, nombre: Int): Int = synchronized(verrou) {
        while (vivant && !fini && file.size > TAUX) verrou.wait(200)
        if (!vivant || fini) return 0
        for (i in debut until debut + nombre) file.addLast((son[i].coerceIn(-1f, 1f) * 32767).toInt().toShort())
        nombre
    }

    override fun termine(encore: () -> Boolean) {
        synchronized(verrou) {
            while (vivant && file.isNotEmpty() && encore()) verrou.wait(200)
            fini = true
        }
        if (vivant && encore()) Thread.sleep(AVANCE_MS)
    }

    override fun coupe() = synchronized(verrou) { file.clear(); fini = true; verrou.notifyAll() }
    override fun niveau() = volume
    override fun close() = coupe()

    private companion object {
        const val TAUX = 24000
        const val PAS = 480              // 20 ms
        const val AVANCE_MS = 200L
    }
}

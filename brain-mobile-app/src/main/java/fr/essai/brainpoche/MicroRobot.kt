package fr.essai.brainpoche

import java.net.InetSocketAddress
import java.net.Socket
import java.net.SocketTimeoutException

/** D'où vient le son : 16 kHz, mono. */
interface Micro : AutoCloseable {
    /** Remplit le bloc et rend le nombre d'échantillons ; 0 : plus rien à entendre. */
    fun lis(bloc: ShortArray): Int
}

/**
 * Le micro du robot (docs/protocol.md, port 8092). Le robot n'envoie que lorsqu'il y a quelque chose à entendre : entre-temps,
 * le téléphone attend sans rien calculer. Le micro du robot n'est ouvert que pendant la connexion. Sans Android ici.
 */
class MicroRobot(hote: String, port: Int = PORT) : Micro {
    private val prise = Socket().apply { connect(InetSocketAddress(hote, port), 2000) }
    private val flux = prise.getInputStream()
    private val octets = ByteArray(3200)
    private var recus = 0

    /** Attend du son, une demi-seconde au plus. */
    fun attend(): Boolean = recus > 0 || remplis(1, 500)

    override fun lis(bloc: ShortArray): Int {
        val voulus = minOf(bloc.size * 2, octets.size)
        remplis(voulus, SILENCE_MS)
        val n = recus / 2
        for (i in 0 until n) bloc[i] = ((octets[2 * i].toInt() and 0xff) or (octets[2 * i + 1].toInt() shl 8)).toShort()
        if (recus % 2 == 1) octets[0] = octets[recus - 1]
        recus %= 2
        return n
    }

    private fun remplis(voulus: Int, attente: Int): Boolean {
        prise.soTimeout = attente
        try {
            while (recus < voulus) {
                val n = flux.read(octets, recus, voulus - recus)
                if (n < 0) throw java.io.IOException("le robot a fermé son micro")
                recus += n
            }
        } catch (_: SocketTimeoutException) { }
        return recus >= voulus
    }

    override fun close() = prise.close()

    companion object {
        const val PORT = 8092
        const val SILENCE_MS = 400
    }
}

/** Lui parle-t-on ? Le micro du robot entend toute la pièce : il faut dire son nom, ou être déjà en conversation avec lui. */
object Appel {
    /** attend : il vient de poser une question, alors un simple « oui » compte. */
    fun pourLui(phrase: String, nom: String, enConversation: Boolean, attend: Boolean = false): Boolean {
        val mots = mots(phrase)
        if (mots.isEmpty()) return false
        if (simplifie(phrase) in ARRETS) return true
        if (enConversation && (attend || mots.any { it !in VAGUES })) return true
        return places(mots, nom).isNotEmpty()
    }

    /** Il n'a entendu que son nom : la suite va venir. */
    fun nomSeul(phrase: String, nom: String): Boolean {
        val mots = mots(phrase)
        val p = places(mots, nom)
        return p.isNotEmpty() && mots.indices.all { it in p || mots[it] in VAGUES }
    }

    /** « Shoukied, recherche les cubes » : la phrase sans son nom, pour y lire un ordre. */
    fun sansNom(phrase: String, nom: String): String {
        val mots = phrase.trim().split(Regex("\\s+"))
        val p = places(mots.map { simplifie(it).replace(" ", "") }, nom).filter { it <= 2 || (nom.isNotBlank() && it == mots.lastIndex) }
        if (p.isEmpty() || p.size == mots.size || (p.first() > 0 && simplifie(mots[p.first() - 1]).substringAfterLast(' ') in LIENS)) return phrase
        return mots.filterIndexed { i, _ -> i !in p }.joinToString(" ").trimStart(',', ' ')
    }
    private val LIENS = setOf("vers", "le", "la", "un", "du", "au", "mon", "ton", "appelle", "appelles", "es", "est", "suis", "de", "avec", "pour", "a")

    private fun mots(phrase: String) = simplifie(phrase).split(" ").filter { it.isNotEmpty() }

    /** Où est son nom dans la phrase, en un mot ou en deux. */
    private fun places(mots: List<String>, nom: String): Set<Int> {
        val noms = (if (nom.isBlank()) listOf("rocky", "robot") else listOf(nom)).map { son(simplifie(it)) }
        fun lui(m: String) = son(m).let { s -> noms.any { proche(s, it) } }
        return mots.indices.filter { lui(mots[it]) }.toSet().ifEmpty { (0 until mots.size - 1).firstOrNull { lui(mots[it] + mots[it + 1]) }?.let { setOf(it, it + 1) } ?: emptySet() }
    }

    private val VAGUES = setOf("oui", "ouais", "non", "ok", "d", "accord", "ah", "oh", "eh", "he", "hey", "euh", "hum", "hein", "bon", "ben", "bah", "voila", "et", "dis", "mais", "alors", "donc")
    private val ARRETS = setOf("stop", "arrete toi", "arrete", "stop arrete toi")

    /** La reconnaissance écrit un prénom inventé comme elle peut : on compare les sons. */
    private fun son(mot: String) = mot.replace("sch", "ch").replace("sh", "ch").replace("ph", "f").replace("ck", "k").replace("qu", "k")
        .replace('c', 'k').replace("kh", "ch").replace("ou", "o").replace('y', 'i').replace('z', 's').replace(Regex("(.)\\1"), "$1").replace(Regex("(?<=...)(?:ng|e)$"), "").replace(Regex("(?<=..)[estxd]+$"), "")

    private fun proche(a: String, b: String): Boolean {
        if (a == b) return true
        if (b.length < 5 || a.isEmpty() || a[0] != b[0] || kotlin.math.abs(a.length - b.length) > 1) return false
        var i = 0; while (i < minOf(a.length, b.length) && a[i] == b[i]) i++
        var j = 0; while (j < minOf(a.length, b.length) - i && a[a.length - 1 - j] == b[b.length - 1 - j]) j++
        return maxOf(a.length, b.length) - i - j <= 1
    }
}

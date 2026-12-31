package fr.essai.brainpoche

/** Coupe le texte qui arrive en phrases, pour parler dès la première. */
class Phrases(private val dire: (String) -> Unit) {
    private val tampon = StringBuilder()
    private var premiere = true

    fun ajoute(morceau: String) {
        tampon.append(morceau)
        while (true) {
            val fin = coupe() ?: return
            sors(fin)
        }
    }

    fun termine() = sors(tampon.length)

    // Une phrase très courte (« Oui ! ») attend la suivante : seule, elle est mal prononcée.
    private fun coupe(): Int? {
        for (i in 0 until tampon.length - 1) {
            if (!tampon[i + 1].isWhitespace()) continue
            val c = tampon[i]
            if (c in ".!?…" && i >= COURT) return i + 1
            // La toute première phrase peut partir à une virgule : on entend la voix plus tôt.
            if (premiere && c in ",;:" && i >= 30) return i + 1
        }
        return null
    }

    private fun sors(fin: Int) {
        val phrase = tampon.substring(0, fin).replace(Regex("[*_#`]"), "").trim()
        tampon.delete(0, fin)
        if (phrase.any { it.isLetterOrDigit() }) {
            premiere = false
            dire(phrase)
        }
    }

    private companion object { const val COURT = 12 }
}

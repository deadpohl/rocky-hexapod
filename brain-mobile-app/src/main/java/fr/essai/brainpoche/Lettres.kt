package fr.essai.brainpoche

/** Écrit les nombres en toutes lettres : les voix lisent mal les chiffres, surtout dans une phrase courte. */
object Lettres {
    private val PETITS = ("zéro un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize " +
        "dix-sept dix-huit dix-neuf").split(" ")
    private val DIZAINES = listOf("", "", "vingt", "trente", "quarante", "cinquante", "soixante", "soixante", "quatre-vingt", "quatre-vingt")

    fun nombre(n: Int): String = when {
        n < 20 -> PETITS[n]
        n < 100 -> {
            val d = n / 10
            val reste = if (d == 7 || d == 9) n % 10 + 10 else n % 10
            when {
                reste == 0 -> DIZAINES[d] + if (d == 8) "s" else ""
                (reste == 1 && d != 8) || n == 71 -> "${DIZAINES[d]} et ${PETITS[reste]}"
                else -> "${DIZAINES[d]}-${PETITS[reste]}"
            }
        }
        n < 1000 -> compose(n, 100, "cent", if (n % 100 == 0 && n > 100) "s" else "")
        n < 1_000_000 -> compose(n, 1000, "mille", "")
        else -> n.toString()
    }

    private fun compose(n: Int, base: Int, mot: String, pluriel: String): String {
        // « quatre-vingt mille », « deux cent mille » : le s tombe devant mille
        val combien = nombre(n / base).let { if (base == 1000) it.replace(Regex("(vingt|cent)s$"), "$1") else it }
        val tete = if (n / base == 1) mot else "$combien $mot$pluriel"
        return if (n % base == 0) tete else "$tete ${nombre(n % base)}"
    }

    private val ESPACES = Regex("(?<=\\d)[ \u00a0\u202f](?=\\d{3}(?!\\d))")
    private val DECIMAL = Regex("(\\d+)[,.](\\d{1,3})(?!\\d)")
    private val ENTIER = Regex("\\d+")

    fun dis(texte: String): String = texte
        .replace(ESPACES, "").replace("%", " pour cent").replace("°C", " degrés").replace("°", " degrés")
        .replace(DECIMAL) { m ->
            val (entier, suite) = m.destructured
            val zeros = "zéro ".repeat(suite.length - suite.trimStart('0').length)
            "${mot(entier)} virgule $zeros${mot(suite.trimStart('0'))}".trim()
        }
        .replace(ENTIER) { mot(it.value) }

    private fun mot(chiffres: String) = chiffres.toIntOrNull()?.let { nombre(it) } ?: chiffres
}

package fr.essai.brainpoche

import java.text.Normalizer

/** Les calculs simples, faits par le code : le petit modèle se trompe souvent (7 fois 8). */
object Calcul {
    private val UNITES = mapOf(
        "zero" to 0, "un" to 1, "une" to 1, "deux" to 2, "trois" to 3, "quatre" to 4, "cinq" to 5, "six" to 6,
        "sept" to 7, "huit" to 8, "neuf" to 9, "dix" to 10, "onze" to 11, "douze" to 12, "treize" to 13,
        "quatorze" to 14, "quinze" to 15, "seize" to 16, "vingt" to 20, "vingts" to 20, "trente" to 30,
        "quarante" to 40, "cinquante" to 50, "soixante" to 60, "septante" to 70, "huitante" to 80, "nonante" to 90,
    )
    private val DEMANDE = Regex("^(?:(?:dis moi|et|alors|euh) )*(?:combien (?:font|fait|ca fait|ca font)|ca fait combien|calcule|" +
        "que (?:font|fait)|quel est le resultat de) (.+)$")
    private val OPERATION = Regex("^(.+?) (fois|multiplie par|x|plus|moins|divise par) (.+)$")

    private fun simple(t: String): String {
        val sansAccent = Normalizer.normalize(t.lowercase(), Normalizer.Form.NFD).replace(Regex("\\p{Mn}+"), "")
        return sansAccent.replace("×", " x ").replace("+", " plus ").replace("÷", " divise par ")
            .replace(Regex("(?<=\\d) ?[-−] ?(?=\\d)"), " moins ")
            .replace(Regex("[^a-z0-9]+"), " ").trim()
    }

    /** « soixante et onze » -> 71 ; null si un mot n'est pas un nombre. */
    fun nombre(t: String): Int? {
        t.toIntOrNull()?.let { return it.takeIf { n -> n <= 9999 } }
        var total = 0
        var partie = 0
        for (mot in t.split(" ")) {
            when {
                mot == "et" -> if (partie == 0) return null
                mot == "cent" || mot == "cents" -> partie = maxOf(1, partie) * 100
                mot == "mille" -> { total += maxOf(1, partie) * 1000; partie = 0 }
                (mot == "vingt" || mot == "vingts") && partie % 100 == 4 -> partie += 76
                else -> partie += UNITES[mot] ?: return null
            }
        }
        return total + partie
    }

    fun reponse(question: String): String? {
        val demande = DEMANDE.find(simple(question))?.groupValues?.get(1) ?: return null
        val (a, signe, b) = OPERATION.find(demande)?.destructured ?: return null
        val x = nombre(a) ?: return null
        val y = nombre(b) ?: return null
        return when (signe) {
            "plus" -> "$x plus $y, ça fait ${x + y}."
            "moins" -> if (x >= y) "$x moins $y, ça fait ${x - y}." else "$x moins $y, ça fait moins ${y - x}."
            "divise par" -> when {
                y == 0 -> "On ne peut pas diviser par zéro !"
                x % y == 0 -> "$x divisé par $y, ça fait ${x / y}."
                else -> "$x divisé par $y, ça fait ${x / y}, et il reste ${x % y}."
            }
            else -> "$x fois $y, ça fait ${x * y}."
        }
    }
}

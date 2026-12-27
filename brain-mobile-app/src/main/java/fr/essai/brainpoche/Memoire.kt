package fr.essai.brainpoche

import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/**
 * Ce qu'il retient d'une séance à l'autre : son nom, les prénoms, et ce qu'on lui raconte. Tout reste dans un fichier
 * privé de l'app, sur le téléphone. Les phrases sont repérées par le code : pas de calcul en plus pour le modèle.
 */
class Memoire(private val fichier: File) {
    @Volatile var nom = ""
        private set
    /** Le dernier prénom donné est celui de la personne qui parle. */
    @Volatile var prenoms = emptyList<String>()
        private set
    @Volatile var faits = emptyList<String>()
        private set

    init {
        runCatching {
            val j = JSONObject(fichier.readText())
            nom = j.optString("nom")
            prenoms = j.getJSONArray("prenoms").textes()
            faits = j.getJSONArray("faits").textes()
        }
    }

    private fun JSONArray.textes() = (0 until length()).map { getString(it) }

    @Synchronized fun change(nom: String, prenoms: List<String>, faits: List<String>) {
        this.nom = nom.trim().take(20)
        this.prenoms = prenoms.map { it.trim().take(20) }.filter { it.isNotEmpty() }.takeLast(PRENOMS)
        this.faits = faits.map { it.trim().take(LONGUEUR) }.filter { it.isNotEmpty() }.distinct().takeLast(FAITS)
        // Écrit à côté puis renommé : une coupure ne laisse jamais un fichier à moitié écrit
        val neuf = File(fichier.path + ".neuf")
        neuf.writeText(JSONObject().put("nom", this.nom).put("prenoms", JSONArray(this.prenoms)).put("faits", JSONArray(this.faits)).toString())
        neuf.renameTo(fichier)
    }

    /** Retient ce qu'il y a à retenir. Rend la réponse à dire tout de suite si on vient de donner un nom, sinon null. */
    fun apprend(phrase: String): String? {
        val p = phrase.replace('’', '\'').trim()
        if (QUESTION.containsMatchIn(p)) return null
        LUI.find(p)?.let { m ->
            val n = propre(m.groupValues[1]) ?: return null
            change(n, prenoms, faits)
            return "D'accord, maintenant je m'appelle $n !"
        }
        MOI.find(p)?.let { m ->
            val n = propre(m.groupValues[1]) ?: return null
            val connu = prenoms.any { it.equals(n, true) }
            change(nom, prenoms.filterNot { it.equals(n, true) } + n, faits)
            return if (connu) "Oui, tu es $n, je m'en souviens !" else "Enchanté, $n ! Je m'en souviendrai."
        }
        (CEST_MOI.find(p) ?: MOI_CEST.find(p))?.let { m ->
            val n = m.groupValues[1]
            if (simplifie(n) !in PAS_UN_NOM) {
                change(nom, prenoms.filterNot { it.equals(n, true) } + n, faits)
                return "Bien sûr, tu es $n !"
            }
        }
        val fait = RETIENS.find(p)?.groupValues?.get(1) ?: FAIT.find(p)?.value ?: return null
        change(nom, prenoms, faits.filterNot { it.equals(fait, true) } + fait.trimEnd('.', '!', ' '))
        return null
    }

    private fun propre(mot: String): String? =
        mot.takeIf { simplifie(it) !in PAS_UN_NOM && it.length > 1 }?.replaceFirstChar { it.uppercase() }

    /** Les lignes à ajouter à la consigne du modèle. */
    fun consigne(): String = buildString {
        append(if (nom.isEmpty()) "Tu n'as pas encore de nom : ton ami peut t'en donner un.\n" else "Tu t'appelles $nom.\n")
        prenoms.lastOrNull()?.let { append("Ton ami, qui te parle, s'appelle $it.\n") }
        if (prenoms.size > 1) append("Tu connais aussi ${prenoms.dropLast(1).joinToString(", ")}.\n")
        if (faits.isNotEmpty()) append("Ce que tu sais de ton ami (le plus récent corrige le reste) : " + faits.joinToString(" ; ") { deLui(it) } + ".\n")
    }

    /** « mes chats, c'est... » -> « ses chats, c'est... » : à la première personne, le modèle confond et se croit concerné. */
    private fun deLui(fait: String) = REPRISES.fold(fait) { t, (de, vers) -> t.replace(de, vers) }

    companion object {
        private val REPRISES = listOf("j'ai" to "ton ami a", "je n'ai" to "ton ami n'a", "j'" to "ton ami ", "c'est (?:bien )?moi" to "c'est ton ami",
            "mon" to "son", "ma" to "sa", "mes" to "ses", "je" to "ton ami").map { (a, b) ->
            Regex("(?i)(?<![\\p{L}'])$a" + if (a.endsWith("'")) "" else "(?!\\p{L})") to b }
        const val PRENOMS = 5
        const val FAITS = 8
        const val LONGUEUR = 140
        private const val MOT = "([\\p{L}-]{2,20})"
        private val QUESTION = Regex("(?i)\\b(?:comment|est-ce que|quel(?:le)?s?|qui est|pourquoi|combien)\\b")
        private val LUI = Regex("(?i)\\b(?:tu t'appelles?|tu t'appelleras|je t'appelle|(?:je vais|on va) t'appeler|ton (?:nom|prénom),? (?:c'est|est|sera))(?: maintenant| désormais)? $MOT")
        private val MOI = Regex("(?i)\\b(?:je m'appelle|moi,? c'est|mon (?:nom|prénom),? (?:c'est|est))(?: maintenant)? $MOT")
        // La reconnaissance met une majuscule aux prénoms : « c'est moi Léo », « Léo c'est moi »
        private val CEST_MOI = Regex("\\b[Cc]'est moi,? (\\p{Lu}[\\p{L}-]{1,19})\\b")
        private val MOI_CEST = Regex("(?:^|[ ,])(\\p{Lu}[\\p{L}-]{1,19}),? c'est moi\\b")
        private val RETIENS = Regex("(?i)\\b(?:retiens|souviens-toi|n'oublie pas|rappelle-toi)(?: bien)? que (.{3,})")
        private val FAIT = Regex("(?i)(?:\\b(?:mon|ma|mes|le|la|les|il|elle|ils|elles)\\b[^.?!]*\\bs'appell(?:e|ent)\\b.*" +
            "|\\bj'ai (?:un|une|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|\\d+) (?!question|idée|problème|peu|truc|doute|secret).*" +
            "|\\bj'habite .*|\\bj'(?:aime|adore|déteste) .*|\\bje n'aime pas .*|\\bmes? (?:chats?|chiens?|amis?|copains?|copines?),? (?:c'est|est|sont) .*" +
            "|\\b(?:il y a )?\\p{L}+,? (?:qui )?a (?:\\d+|un|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|onze|douze|treize|quatorze|quinze|seize) ans\\b.*" +
            "|\\bmon anniversaire .*|\\bc'est (?:bien )?moi qui .*)")
        private val PAS_UN_NOM = setOf("pas", "comme", "plus", "bien", "aussi", "encore", "maintenant", "desormais", "le", "la", "un", "une",
            "moi", "toi", "lui", "mon", "ma", "vraiment", "juste", "qui", "que", "quand", "si", "ca", "tout", "tres")
    }
}

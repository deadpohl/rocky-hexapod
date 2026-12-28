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

    /** Le prénom que la dernière phrase a donné à celui qui parle, ou null. */
    var cEstMoi: String? = null
        private set

    /** Retient ce qu'il y a à retenir. Rend la réponse à dire tout de suite si on vient de donner un nom, sinon null. */
    fun apprend(phrase: String): String? {
        cEstMoi = null
        val p = phrase.replace('’', '\'').trim()
        if (QUESTION.containsMatchIn(p)) return null
        LUI.find(p)?.let { m ->
            val n = propre(m.groupValues[1]) ?: return null
            change(n, prenoms, faits)
            return "D'accord, maintenant je m'appelle $n !"
        }
        MOI.find(p)?.let { m ->
            val n = propre(m.groupValues[1]) ?: return null
            cEstMoi = n
            val connu = prenoms.any { it.equals(n, true) }
            change(nom, prenoms.filterNot { it.equals(n, true) } + n, faits)
            return if (connu) "Oui, tu es $n, je m'en souviens !" else "Enchanté, $n ! Je m'en souviendrai."
        }
        (CEST_MOI.find(p) ?: MOI_CEST.find(p))?.let { m ->
            val n = m.groupValues[1]
            if (simplifie(n) !in PAS_UN_NOM) {
                cEstMoi = n
                change(nom, prenoms.filterNot { it.equals(n, true) } + n, faits)
                return "Bien sûr, tu es $n !"
            }
        }
        val fait = RETIENS.find(p)?.groupValues?.get(1) ?: FAIT.find(p)?.value ?: return null
        change(nom, prenoms, faits.filterNot { it.equals(fait, true) } + fait.trimEnd('.', '!', ' '))
        return null
    }

    // ------------------------------------------------------------ le carnet : « chat noir : Moustache »

    private var nommeA = -10      // le dernier échange où il a noté un nom
    private var echanges = 0

    /** Cette phrase donne-t-elle le nom de quelqu'un, ou corrige-t-elle le dernier ? À appeler une fois par échange. */
    fun nomme(phrase: String): Boolean {
        echanges++
        val p = phrase.replace('’', '\'').trim()
        if (QUESTION.containsMatchIn(p) || SOUVENIR.containsMatchIn(p) || listOf(LUI, MOI, CEST_MOI, MOI_CEST).any { it.containsMatchIn(p) }) return false
        return NOMME.containsMatchIn(p) || (echanges - nommeA <= 2 && CORRIGE.containsMatchIn(p))
    }

    fun demande(phrase: String) = "Carnet : ${noms().joinToString(" ; ").ifEmpty { "vide" }}. Ami : « $phrase » →"
    private fun noms() = faits.filter { LIGNE.matches(it) && !it.startsWith(INTERDIT) }

    /** Les objets auxquels il ne doit pas toucher : une ligne chacun, qu'on peut corriger comme le reste. */
    fun interdits() = faits.filter { it.startsWith(INTERDIT) }.map { it.removePrefix(INTERDIT) }
    fun interdis(objet: String) { if (interdits().none { it.equals(objet, true) }) change(nom, prenoms, faits + (INTERDIT + objet)) }
    /** Rend vrai si quelque chose était interdit. */
    fun permets(objet: String): Boolean {
        val gardes = faits.filterNot { it.startsWith(INTERDIT) && Jeu.pareil(it.removePrefix(INTERDIT), objet) }
        return (gardes.size < faits.size).also { if (it) change(nom, prenoms, gardes) }
    }

    /** Lit la réponse du modèle. Un nom que la phrase ne contient pas est refusé. Rend ce qu'il faut dire, ou null. */
    fun note(reponse: String, phrase: String): String? {
        val dits = simplifie(phrase).split(" ")
        val connus = noms().map { it.substringBefore(" :") }
        val lignes = reponse.split(',', ';', '\n').mapNotNull { l ->
            val (qui, comment) = LIGNE.find(l.trim(' ', '.'))?.destructured ?: return@mapNotNull null
            val q = simplifie(qui)
            val n = propre(comment.trim()) ?: return@mapNotNull null
            val quiDit = q.split(" ").all { it in dits } || connus.any { simplifie(it) == q }
            if (q in listOf("ami", "robot", "carnet") || !quiDit || simplifie(n).split(" ").any { it !in dits }) null else qui.trim().lowercase() to n
        }
        if (lignes.isEmpty()) return null
        nommeA = echanges
        change(nom, prenoms, faits.filterNot { f -> LIGNE.matches(f) && lignes.any { simplifie(it.first) == simplifie(f.substringBefore(" :")) } } +
            lignes.map { "${it.first} : ${it.second}" })
        return "C'est noté. " + lignes.joinToString(", ") { "${it.first} : ${it.second}" } + "."
    }

    /** Ce qui, dans la mémoire, touche à la question : le modèle s'en sert mieux juste à côté d'elle. */
    fun utile(question: String): String {
        val mots = simplifie(question).split(" ").flatMap { listOf(it, it.trimEnd('s')) }.filter { it.length > 2 }.toSet()
        val tout = SOUVENIR.containsMatchIn(question.replace('’', '\'')) || "prenom" in mots || "appelle" in mots
        val lies = faits.filter { f -> simplifie(f).split(" ").any { it.length > 3 && it.trimEnd('s') in mots && it != "appelle" } }.ifEmpty { if (tout) faits else emptyList() }
        return if (lies.isEmpty()) "" else "Ton carnet dit de ton ami : " + lies.joinToString(" ; ") { deLui(it) }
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
        const val FAITS = 16
        private const val INTERDIT = "interdit : "
        private val NOMME = Regex("(?i)\\bs'appell(?:e|ent)\\b|\\b(?:le|son|leur) (?:pré)?nom (?:de|du|d'|c'est|est)|\\bc'est (?:le (?:pré)?nom|mon|ma) (?=\\p{L})")
        private val CORRIGE = Regex("(?i)^(?:(?:ah|mais|euh|non|enfin),? )*(?:c'est|pas) \\p{L}")
        private val SOUVENIR = Regex("(?i)\\b(?:tu te (?:souviens|rappelles)|tu (?:as|avais) (?:retenu|noté)|tu (?:sais|connais)|mémoire|carnet)\\b")
        private val LIGNE = Regex("^([\\p{L}' -]{2,30}?) : ([\\p{L}' -]{2,30})$")
        val CONSIGNE = """Tu tiens le carnet d'un petit robot. On te donne le carnet et ce que son ami vient de dire. Réponds par la seule ligne à ajouter ou à corriger, sous la forme « qui : prénom », ou RIEN s'il n'y a pas de prénom à retenir.
Exemples :
Carnet : vide. Ami : « Ma sœur s'appelle Louise. » → sœur : Louise
Carnet : chien brun : Rex. Ami : « Non, c'est Rox. » → chien brun : Rox
Carnet : vide. Ami : « Elle s'appelle Zoé, c'est ma voisine. » → voisine : Zoé
Carnet : poule rousse : Lila. Ami : « Bibi c'est la poule grise et Lola la poule rousse. » → poule grise : Bibi, poule rousse : Lola
Carnet : vide. Ami : « C'est mon livre préféré. » → RIEN"""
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

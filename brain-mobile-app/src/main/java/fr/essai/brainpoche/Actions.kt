package fr.essai.brainpoche

/** Ce qu'une phrase demande de faire, dans l'ordre. */
sealed interface Action
data class Geste(val ordre: Ordre) : Action
/** Trouver un objet avec la caméra, et y aller si marcher est vrai. */
data class But(val objet: String, val marcher: Boolean) : Action

/** actions : à faire d'abord. suite : il reste quelque chose à demander au modèle (« ... et dis-moi ce que tu vois »). */
data class Plan(val actions: List<Action>, val suite: Boolean)

object Plans {
    private const val POLI = "(?:(?:tu peux|peux-tu|est-ce que tu peux|tu pourrais|essaie d[e']|essaye d[e']|maintenant|alors|allez|donc|bon|ok|oui|non|et|rocky|s'il te plaît) )*"
    private const val ARTICLE = "(?:l'|(?:le|la|les|un|une|mon|ma|mes|ton|ta|cette|ce|cet) )"
    private val VERS = Regex("^$POLI(?:avance|avancer|va|vas|aller|viens|venir|marche|marcher|cours|courir|dirige-toi|te diriger|approche|approche-toi|" +
        "t'approcher|rapproche-toi|te rapprocher)(?: un peu)?(?: tout droit)? (?:vers|jusqu'à|jusqu'au|près d[eu]|auprès d[eu]|à côté d[eu]|voir|d[eu]) ?$ARTICLE?(.+)$")
    private val CHERCHE = Regex("^$POLI(?:cherche|chercher|trouve|trouver|repère|repérer|regarde s'il y a)(?:-moi)? $ARTICLE(.+)$")
    private val MOI = Regex("^$POLI(?:viens|venir|avance|va|approche|approche-toi|marche)(?: un peu)? (?:vers|près de|jusqu'à|à côté de|voir|me voir) ?(?:moi|nous)?$")
    private val PAS_UN_OBJET = Regex("^(?:la |l')?(?:gauche|droite|avant|arrière|haut|bas|moi|toi|lui|elle|nous|côté|devant|tout droit|réponse|solution|mot|blague|histoire).*")
    private val COUPE = Regex("[,.!?;]| et puis | puis | ensuite | et (?=\\p{L})")
    private val DEMANDE = Regex("^(?:(?:enfin|après) )?(?:dis|raconte|décris|explique|chante|donne|réponds|regarde|qu'est-ce|que vois).*")

    private fun action(morceau: String, nom: String): Action? {
        val t = morceau.lowercase().replace('’', '\'').trim(' ', '.', ',', '!', '?', ';').removePrefix("${nom.lowercase()} ").trim()
        if (t.isEmpty()) return null
        if (MOI.matches(t)) return But("personne", true)
        for ((forme, marcher) in listOf(VERS to true, CHERCHE to false)) {
            val objet = forme.find(t)?.groupValues?.get(1)?.replace(Regex("(?: s'il te plaît| maintenant| un peu| là)+$"), "")?.trim() ?: continue
            if (!PAS_UN_OBJET.matches(objet) && objet.length in 2..40) return But(objet, marcher)
        }
        return Ordres.lis(morceau, nom)?.let { Geste(it) }
    }

    fun lis(phrase: String, nom: String = ""): Plan? {
        action(phrase, nom)?.let { if (COUPE.find(phrase.trimEnd('.', '!', '?', ' ')) == null) return Plan(listOf(it), false) }
        val morceaux = phrase.split(COUPE).map { it.trim() }.filter { it.any(Char::isLetter) }
        val lus = morceaux.map { action(it, nom) }
        val debut = lus.indexOfFirst { it != null }
        if (debut < 0) return null
        val fin = lus.drop(debut).indexOfFirst { it == null }.let { if (it < 0) lus.size else debut + it }
        // Après les gestes, seulement une vraie demande : sinon c'est un récit (« il avance, puis le dragon... »)
        val reste = morceaux.drop(fin)
        if (reste.isNotEmpty() && !DEMANDE.matches(reste[0].lowercase().replace('’', '\''))) return null
        return Plan(lus.subList(debut, fin).filterNotNull(), reste.isNotEmpty())
    }
}

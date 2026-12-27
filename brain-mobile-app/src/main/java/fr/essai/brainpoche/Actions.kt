package fr.essai.brainpoche

/** Ce qu'une phrase demande de faire, dans l'ordre. */
sealed interface Action
data class Geste(val ordre: Ordre) : Action
/** Trouver un objet avec la caméra, et y aller si marcher est vrai. */
data class But(val objet: String, val marcher: Boolean) : Action

/** Ce dont on vient de parler : le dernier objet cherché, s'il devait y aller, et s'il vient de proposer d'y aller. */
data class Dernier(val but: But, val propose: Boolean = false)

/** actions : à faire d'abord. suite : il reste quelque chose à demander au modèle (« ... et dis-moi ce que tu vois »). */
data class Plan(val actions: List<Action>, val suite: Boolean)

object Plans {
    private const val POLI = "(?:(?:tu peux|peux-tu|est-ce que tu peux|tu pourrais|essaie d[e']|essaye d[e']|maintenant|alors|aller|allez|vas-y|donc|mais|voilà|il faut que tu|je veux que tu|bon|ok|oui|non|et|rocky|s'il te plaît) )*"
    private const val ARTICLE = "(?:l'|(?:le|la|les|un|une|mon|ma|mes|ton|ta|cette|ce|cet) )"
    private val VERS = Regex("^$POLI(?:avance|avancer|ailles|va|vas|aller|viens|venir|marche|marcher|cours|courir|dirige-toi|te diriger|approche|approche-toi|" +
        "t'approcher|rapproche-toi|te rapprocher|déplace-toi|te déplacer|rends-toi|te rendre|fonce|retourne|repars|pars)(?: un peu)?(?: maintenant)?(?: tout droit)? (?:vers|jusqu'à|jusqu'au|près d[eu]|auprès d[eu]|à côté d[eu]|voir|d[eu]) $ARTICLE?(.+)$")
    private val CHERCHE = Regex("^$POLI(?:cherches?|chercher|recherches?|rechercher|trouves?|trouver|retrouve|retrouver|repère|repérer|regarde s'il y a|essaie de voir|tourne-toi vers|te tourner vers)(?:-moi)?(?: où (?:est|se trouve))? $ARTICLE(.+)$")
    private val MOI = Regex("^$POLI(?:viens|venir|avance|va|approche|approche-toi|marche)(?: un peu)? (?:vers|près de|jusqu'à|à côté de|voir|me voir) ?(?:moi|nous)?$")
    private val REJOINS = Regex("^$POLI(?:rejoins|rejoindre|atteins|atteindre|suis|touche|rapporte|va toucher|va chercher|va rejoindre|va trouver)(?:-moi)? $ARTICLE(.+)$")
    private val PRONOM = Regex("^(?:elle|lui|eux|elles|ça|cela|celui-là|celle-là|cet objet|ce truc|là-bas|l'objet)$")
    private val LE_CHERCHER = Regex("^$POLI(?:(?:re)?cherche|trouve|retrouve|repère)(?:-| )(?:le|la|les)$")
    private val Y_ALLER = Regex("^$POLI(?:vas-y|va-y|y aller|allez-y|va le voir|va la voir|avance dessus|fonce|fonce dedans|fonce dessus|rejoins-(?:le|la)|approche-toi|approche)$")
    private val OUI = Regex("^(?:oui|ouais|ok|okay|d'accord|bien sûr|s'il te plaît|vas-y|allez|avance|bon| |,)+$")
    // « Tu n'avances pas », « recommence » : il reprend le dernier objet
    private val RELANCE = Regex("\\btu (?:n'|ne )?(?:avances?|bouges?|(?:re)?cherches?|tournes?|marches?|y vas?|y es)(?: \\S+)? (?:pas|plus)\\b|" +
        "^(?:non |mais |allez )*(?:recommence|continue|réessaie|essaie encore|essaye encore|cherche encore|cherche mieux|encore)$")
    private val VERS_SEUL = Regex("^(?:non )?vers $ARTICLE(.+)$")
    private val FIN = Regex("(?: s'il te plaît| maintenant| un peu| là| pardon| et| alors| stp| encore| juste| (?:qui|que|qu'|quelque part|devant|derrière|à côté|autour)\\b.*)+$")

    private val PAS_UN_OBJET = Regex("^(?:la |l')?(?:gauche|droite|avant|arrière|haut|bas|moi|toi|lui|elle|nous|côté|devant|tout droit|réponse|solution|mot|blague|histoire).*")
    private val COUPE = Regex("[,.!?;]| et puis | puis | ensuite | et (?=\\p{L})")
    private val DEMANDE = Regex("^(?:(?:enfin|après) )?(?:dis|raconte|décris|explique|chante|donne|réponds|regarde|qu'est-ce|que vois).*")

    private fun action(morceau: String, nom: String, dernier: Dernier?): Action? {
        val t = morceau.lowercase().replace('’', '\'').trim(' ', '.', ',', '!', '?', ';').removePrefix("${nom.lowercase()} ").trim()
        if (t.isEmpty()) return null
        if (MOI.matches(t)) return But("personne", true)
        if (dernier != null) {
            if (LE_CHERCHER.matches(t)) return dernier.but.copy(marcher = false)
            if (Y_ALLER.matches(t)) return dernier.but.copy(marcher = true)
        }
        for ((forme, marcher) in listOf(VERS to true, REJOINS to true, CHERCHE to false)) {
            val objet = forme.find(t)?.groupValues?.get(1)?.replace(FIN, "")?.trim() ?: continue
            if (PRONOM.matches(objet)) return dernier?.but?.copy(marcher = marcher)
            if (!PAS_UN_OBJET.matches(objet) && objet.length in 2..40) return But(objet, marcher)
        }
        return Ordres.lis(morceau, nom)?.let { Geste(it) }
    }

    fun lis(phrase: String, nom: String = "", dernier: Dernier? = null): Plan? {
        if (dernier != null) {
            val t = phrase.lowercase().replace('’', '\'').replace(Regex("[.,!?;]"), " ").replace(Regex(" +"), " ").trim()
            if (dernier.propose && OUI.matches(t)) return Plan(listOf(dernier.but.copy(marcher = true)), false)
            if (RELANCE.containsMatchIn(t)) return Plan(listOf(dernier.but), false)
        }
        action(phrase, nom, dernier)?.let { if (COUPE.find(phrase.trimEnd('.', '!', '?', ' ')) == null) return Plan(listOf(it), false) }
        val morceaux = phrase.split(COUPE).map { it.trim() }.filter { it.any(Char::isLetter) }
        val lus = mutableListOf<Action?>()
        for (m in morceaux) {
            // « cherche la balle et va vers elle » : elle, c'est la balle
            val avant = lus.lastOrNull { it is But } as But?
            val precise = VERS_SEUL.find(m.lowercase())?.groupValues?.get(1)?.replace(FIN, "")?.trim()
            // « va vers lui, vers le tabouret rouge » : il précise
            if (precise != null && lus.lastOrNull() is But) lus[lus.lastIndex] = avant!!.copy(objet = precise)
            else lus += action(m, nom, avant?.let { Dernier(it) } ?: dernier)
        }
        val debut = lus.indexOfFirst { it != null }
        if (debut < 0) return null
        val fin = lus.drop(debut).indexOfFirst { it == null }.let { if (it < 0) lus.size else debut + it }
        // Après les gestes, seulement une vraie demande : sinon c'est un récit (« il avance, puis le dragon... »)
        var reste = morceaux.takeLast(lus.size - fin)
        if (reste.size == 1 && MOTS_VIDES.matches(reste[0].lowercase())) reste = emptyList()
        if (reste.isNotEmpty() && !DEMANDE.matches(reste[0].lowercase().replace('’', '\''))) return null
        val actions = lus.subList(debut, fin).filterNotNull()
        // Chercher puis rejoindre le même objet : le second suffit
        return Plan(actions.filterIndexed { i, a -> !(a is But && (actions.getOrNull(i + 1) as? But)?.objet == a.objet) }, reste.isNotEmpty())
    }

    // ------------------------------------------------------------ l'aide du modèle

    private val INDICE = Regex("\\b(?:va|vas|aller|ailles|avances?|avancer|marches?|marcher|déplaces?|déplacer|diriges?|r?approches?|r?approcher|rejoins|rejoindre|" +
        "(?:re)?cherches?|(?:re)?chercher|trouves?|trouver|tournes?|tourner|bouges?|bouger|viens|venir|recules?|reculer|suis-moi|vers|demi-tour|pivote|ramène|rapporte)\\b")
    private val PLACE = Regex("\\b(?:autour|devant|derrière|gauche|droite|à côté|là-bas|plus loin|pardon|plutôt|je voulais dire)\\b")
    private val RECIT = Regex("^(?:on|je|j'|nous|il|elle|ils|elles|raconte|pourquoi|comment|hier|demain|quand)\\b")
    private val MOTS_VIDES = Regex("(?:s'il te plaît|merci|pardon|voilà|d'accord|toi|là|hein|quoi)")

    /** Cette phrase, que le code n'a pas comprise, parle-t-elle peut-être de bouger ? */
    fun douteux(phrase: String, dernier: Dernier?): Boolean {
        val t = phrase.lowercase().replace('’', '\'').trim()
        if (dernier != null && PLACE.containsMatchIn(t)) return true
        return INDICE.containsMatchIn(t) && !RECIT.containsMatchIn(t)
    }

    val CONSIGNE = """Tu traduis ce qu'on dit à un robot à pattes en commandes. Réponds seulement par les commandes, séparées par des virgules :
ALLER objet = marcher jusqu'à un objet ou une personne
CHERCHER objet = tourner pour trouver un objet, sans marcher
AVANCER, RECULER, GAUCHE, DROITE, DEMI-TOUR
RIEN = conversation, question, remarque, récit
Exemples :
« Rejoins-moi près du lit » : ALLER lit
« Tu peux me trouver le ballon ? » : CHERCHER ballon
« J'adore danser » : RIEN
« Approche de lui » (dernier objet : chien) : ALLER chien
« Demain, on ira vers la plage » : RIEN
« Pourquoi tu n'avances pas ? » : RIEN"""

    fun demande(phrase: String, dernier: Dernier?) = "« $phrase »" + (dernier?.let { " (dernier objet : ${it.but.objet})" } ?: "") + " :"

    /** Lit la réponse du modèle. Un objet dont personne n'a parlé est refusé : il l'aurait inventé. */
    fun traduit(reponse: String, phrase: String, dernier: Dernier?): Plan? {
        val connus = simplifie(phrase + " " + (dernier?.but?.objet ?: "")).split(" ")
        val actions = reponse.split(',', '\n').mapNotNull { m ->
            val mots = m.trim(' ', '.').split(" ", limit = 2)
            val objet = mots.getOrElse(1) { "" }.trim().lowercase()
            when (mots[0].uppercase()) {
                "ALLER", "CHERCHER" -> But(objet, mots[0].uppercase() == "ALLER")
                    .takeIf { objet.length in 2..40 && simplifie(objet).split(" ").all { it in connus } }
                "AVANCER" -> Geste(Ordre.AVANCE)
                "RECULER" -> Geste(Ordre.RECULE)
                "GAUCHE" -> Geste(Ordre.GAUCHE)
                "DROITE" -> Geste(Ordre.DROITE)
                "DEMI-TOUR" -> Geste(Ordre.DEMI_TOUR)
                else -> null
            }
        }.take(3)
        // Le dernier objet ne compte que si la phrase n'en nomme pas un autre
        val phraseSimple = simplifie(phrase)
        val nommes = actions.filterIsInstance<But>().filter { simplifie(it.objet) in phraseSimple }
        val utiles = actions.filter { it !is But || nommes.isEmpty() || it in nommes }.let { l -> l.filterIndexed { i, a -> !(a is But && (l.getOrNull(i + 1) as? But)?.objet == a.objet) } }
        return if (utiles.isEmpty()) null else Plan(utiles, false)
    }

    // Il ne doit jamais dire qu'il bouge quand rien ne bouge
    private val PRETEND = Regex("\\b(?:je (?:(?:re)?cherche|me déplace|me dirige|(?:me )?tourne|marche vers|vais vers|m'approche|me mets en route|pars|fonce|continue de chercher|" +
        "vais (?:(?:re)?chercher|avancer|y aller|aller|(?:me )?tourner|marcher|me déplacer|me diriger|bouger|m'approcher|essayer de (?:trouver|chercher)|la trouver|le trouver|la chercher|le chercher))|" +
        "j'avance|j'y vais|j'arrive|je suis en train de (?:chercher|avancer|marcher))\\b")
    const val PAS_BOUGE = "Je n'ai pas bougé. Dis-moi par exemple : va vers la porte."
    private val PHRASE = Regex("(?<=[.!?…])\\s+")
    /** La réponse telle qu'il l'a vraiment dite. */
    fun honnete(reponse: String) = reponse.trim().split(PHRASE).map { if (pretend(it)) PAS_BOUGE else it }.distinct().joinToString(" ")
    fun pretend(phrase: String) = PRETEND.containsMatchIn(phrase.lowercase().replace('’', '\''))
}

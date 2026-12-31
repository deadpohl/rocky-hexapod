package fr.essai.brainpoche

/** Ce qu'une phrase demande de faire, dans l'ordre. */
sealed interface Action
data class Geste(val ordre: Ordre) : Action
/** Faire le tour des objets de la pièce, et les nommer. */
data class Inventaire(val compte: Boolean) : Action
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
    private val CHERCHE = Regex("^$POLI(?:cherches?|chercher|recherches?|rechercher|trouves?|trouver|retrouve|retrouver|repère|repérer|regarde s'il y a|regarde si tu (?:trouves|vois)|essaie de voir|tourne-toi vers|te tourner vers)(?:-moi)?(?: où (?:est|se trouve))? $ARTICLE(.+)$")
    private val MOI = Regex("^$POLI(?:viens|venir|avance|va|approche|approche-toi|marche)(?: un peu)? (?:vers|près de|jusqu'à|à côté de|voir|me voir|de) ?(?:moi|nous)?$|^${POLI}rejoins-(?:moi|nous)$")
    private val REJOINS = Regex("^$POLI(?:rejoins|rejoindre|atteins|atteindre|suis|touche|rapporte|va toucher|va chercher|va rejoindre|va trouver)(?:-moi)? $ARTICLE(.+)$")
    private val PRONOM = Regex("^(?:elle|lui|eux|elles|ça|cela|celui-là|celle-là|cet objet|ce truc|là-bas|l'objet)$")
    private val LE_CHERCHER = Regex("^$POLI(?:(?:re)?cherche|trouve|retrouve|repère)(?:-| )(?:le|la|les)$")
    private val Y_ALLER = Regex("^$POLI(?:(?:vas-y|va-y|y aller|allez-y)(?: (?:une fois|quand|dès|ensuite|après|dedans|maintenant).*)?|va le voir|va la voir|avance dessus|fonce|fonce dedans|fonce dessus|rejoins-(?:le|la)|approche-toi|approche)$")
    private val OUI = Regex("^(?:oui|ouais|ok|okay|d'accord|bien sûr|s'il te plaît|vas-y|allez|avance|bon| |,)+$")
    // « Tu n'avances pas », « recommence » : il reprend le dernier objet
    private val RELANCE = Regex("\\btu (?:n'|ne )?(?:avances?|bouges?|(?:re)?cherches?|tournes?|marches?|y vas?|y es)(?: \\S+)? (?:pas|plus)\\b|" +
        "^(?:non |mais |allez )*(?:recommence|continue|réessaie|essaie encore|essaye encore|cherche encore|cherche mieux|encore)$")
    private val AU_BOUT = Regex("(?:^|[,.;!?] ?|\\b(?:alors|donc|maintenant|et|bon|ok|puis|plutôt|oublie) )(?:va|vas|avance|marche|retourne|dirige-toi) (?:vers|voir|jusqu'à|près de) $ARTICLE([^,.;!?]+)$")
    private val VERS_SEUL = Regex("^(?:non )?vers $ARTICLE(.+)$")
    private val FIN = Regex("(?: s'il te plaît| maintenant| un peu| là| pardon| et| alors| stp| encore| juste| (?:qui|que|qu'|quelque part|devant|derrière|à côté|autour)\\b.*)+$")

    private val SANS_ARTICLE = Regex("^$POLI(?:(?:re)?cherche|(?:re)?trouve|repère|où est|chercher|trouver|regarde) ([\\p{L}-]{2,20})$")
    private val ME_CHERCHER = Regex("^$POLI(?:(?:re)?cherche|(?:re)?trouve|repère|me (?:chercher|trouver|retrouver)|essaie de me (?:trouver|chercher|voir))(?:-moi| moi)?$")
    // « tourne jusqu'à me voir », « arrête-toi quand tu vois un chat »
    private val JUSQU_A = Regex("(?:jusqu'à(?: ce que tu)?|(?:quand|dès que|lorsque) tu) (m[e'] ?)?(?:voir|voies|vois|trouver|trouves|aperçois)(?: $ARTICLE(.+))?$")
    private val MOUVEMENT = Regex("\\b(?:tourn|cherch|pivot|arrête|continu|encore|avanc|va\\b|allez)")
    private val PAS_UN_OBJET = Regex("^(?:la |l')?(?:gauche|droite|avant|arrière|haut|bas|moi|toi|lui|elle|nous|côté|devant|tout droit|réponse|solution|mot|blague|histoire).*")
    private val COUPE = Regex("[,.!?;]| et puis | puis | ensuite | et (?=\\p{L})")
    private val DEMANDE = Regex("^(?:(?:enfin|après) )?(?:dis|raconte|décris|explique|chante|donne|réponds|regarde|qu'est-ce|que vois).*")

    private fun action(morceau: String, nom: String, dernier: Dernier?, gens: List<String>): Action? {
        val t = morceau.lowercase().replace('’', '\'').trim(' ', '.', ',', '!', '?', ';').removePrefix("${nom.lowercase()} ").trim()
        if (t.isEmpty()) return null
        if (MOI.matches(t)) return But("personne", true)
        if (ME_CHERCHER.matches(t) && ("moi" in t || " me " in t)) return But("personne", false)
        // « trouve Léo », « où est Léo ? » : quelqu'un dont il connaît le visage
        SANS_ARTICLE.find(t)?.groupValues?.get(1)?.let { q -> gens.firstOrNull { it.equals(q, true) } }?.let { return But(it, false) }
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

    fun lis(phrase: String, nom: String = "", dernier: Dernier? = null, gens: List<String> = emptyList()): Plan? {
        if (Tour.desObjets(phrase)) return Plan(listOf(Inventaire(Tour.compte(phrase))), false)
        if (Tour.surLuiMeme(phrase)) return Plan(listOf(Geste(Ordre.TOUR)), false)
        if (dernier != null) {
            val t = phrase.lowercase().replace('’', '\'').replace(Regex("[.,!?;]"), " ").replace(Regex(" +"), " ").trim()
            if (dernier.propose && (OUI.matches(t) || VAS_Y.containsMatchIn(t) && !PAS.containsMatchIn(t))) return Plan(listOf(dernier.but.copy(marcher = true)), false)
            if (RELANCE.containsMatchIn(t)) return Plan(listOf(dernier.but), false)
        }
        val simple = phrase.lowercase().replace('’', '\'').trim(' ', '.', ',', '!', '?')
        JUSQU_A.find(simple)?.takeIf { MOUVEMENT.containsMatchIn(simple.substring(0, it.range.first)) }?.let { m ->
            val objet = if (m.groupValues[1].isNotEmpty()) "personne" else m.groupValues[2].replace(FIN, "").trim()
            if (objet.length in 2..40) return Plan(listOf(But(objet, false)), false)
        }
        action(phrase, nom, dernier, gens)?.let { if (COUPE.find(phrase.trimEnd('.', '!', '?', ' ')) == null) return Plan(listOf(it), false) }
        val morceaux = phrase.split(COUPE).map { it.trim() }.filter { it.any(Char::isLetter) }
        val lus = mutableListOf<Action?>()
        for (m in morceaux) {
            // « cherche la balle et va vers elle » : elle, c'est la balle
            val avant = lus.lastOrNull { it is But } as But?
            val precise = VERS_SEUL.find(m.lowercase())?.groupValues?.get(1)?.replace(FIN, "")?.trim()
            // « va vers lui, vers le tabouret rouge » : il précise
            if (precise != null && lus.lastOrNull() is But) lus[lus.lastIndex] = avant!!.copy(objet = precise)
            else lus += action(m, nom, avant?.let { Dernier(it) } ?: dernier, gens)
        }
        val debut = lus.indexOfFirst { it != null }
        if (debut < 0) {
            // « ok, j'oublie, alors va vers le camion » : l'ordre est au bout de la phrase
            val objet = AU_BOUT.find(simple)?.groupValues?.get(1)?.replace(FIN, "")?.trim() ?: return null
            return if (PRONOM.matches(objet) || PAS_UN_OBJET.matches(objet) || objet.length !in 2..40) null else Plan(listOf(But(objet, true)), false)
        }
        val fin = lus.drop(debut).indexOfFirst { it == null }.let { if (it < 0) lus.size else debut + it }
        // Après les gestes, seulement une vraie demande : sinon c'est un récit (« il avance, puis le dragon... »)
        var reste = morceaux.takeLast(lus.size - fin)
        // « trouve-moi, je suis barbu » : une précision, pas une question
        if (reste.isNotEmpty() && lus[fin - 1] is But && PRECISION.containsMatchIn(reste[0].lowercase().replace('’', '\''))) reste = emptyList()
        if (reste.size == 1 && MOTS_VIDES.matches(reste[0].lowercase())) reste = emptyList()
        if (reste.isNotEmpty() && !DEMANDE.matches(reste[0].lowercase().replace('’', '\''))) return null
        val actions = lus.subList(debut, fin).filterNotNull()
        // Chercher puis rejoindre le même objet : le second suffit
        return Plan(actions.filterIndexed { i, a -> !(a is But && (actions.getOrNull(i + 1) as? But)?.objet == a.objet) }, reste.isNotEmpty())
    }

    // ------------------------------------------------------------ l'aide du modèle

    private val VAS_Y = Regex("\\bvas[- ]y\\b")
    private val PAS = Regex("\\b(?:pas|non|plus)\\b")
    private val INDICE = Regex("\\b(?:va|vas|aller|ailles|avances?|avancer|marches?|marcher|déplaces?|déplacer|diriges?|r?approches?|r?approcher|rejoins|rejoindre|" +
        "(?:re)?cherches?|(?:re)?chercher|trouves?|trouver|tournes?|tourner|bouges?|bouger|viens|venir|recules?|reculer|suis-moi|vers|demi-tour|pivote|ramène|rapporte)\\b")
    private val FAUX_INDICE = Regex("\\b(?:ça (?:va|marche|vient)|(?:tu|je) (?:viens|vas) de|comment (?:tu vas|vas-tu))\\b")
    // « Pourtant tu es devant le tabouret » : une remarque, pas un ordre
    private val QUESTION = Regex("\\btu es (?:devant|derrière|à côté|près|juste|déjà|dans|sur|sous)(?!\\p{L})|\\bd'où(?!\\p{L})|\\btu (?:trouves (?:que|ça)|penses|crois|sais|as (?:déjà )?(?:vu|trouvé))(?!\\p{L})|\\bquel(?:le)?s?\\b|\\bcombien\\b")
    // Ce qui renvoie au dernier objet sans le nommer
    private val RENVOI = Regex("(?<!\\p{L})(?:elle|lui|eux|y|ça|cela|dessus|celui|celle|objet|truc)(?!\\p{L})|-(?:le|la|les)\\b|\\b(?:le|la|les) (?:re)?(?:cherch|trouv|rejoin|voir|touch|suivre)|\\bl'(?:approch|attein|attrap)")
    private val QUI = Regex("\\b(?:(?:il y a|c'est|vois|voir|voilà) qui|qui (?:est|c'est|vois|il y a|y a))\\b")
    private val PLACE = Regex("\\b(?:autour|devant|derrière|gauche|droite|à côté|là-bas|plus loin|pardon|plutôt|je voulais dire)\\b")
    private val RECIT = Regex("^(?:on|je|j'|nous|il|elle|ils|elles|raconte|pourquoi|comment|hier|demain|quand)\\b")
    private val PRECISION = Regex("^(?:je suis|je porte|j'ai|il est|elle est|c'est) ")
    private val MOTS_VIDES = Regex("(?:s'il te plaît|merci|pardon|voilà|d'accord|toi|là|hein|quoi)")

    /** Cette phrase, que le code n'a pas comprise, parle-t-elle peut-être de bouger ? */
    fun douteux(phrase: String, dernier: Dernier?): Boolean {
        val t = phrase.lowercase().replace('’', '\'').replace(FAUX_INDICE, " ").trim()
        if (Rencontre.lis(phrase) != null || QUI.containsMatchIn(t) || (Ordres.veutVoir(phrase) && !INDICE.containsMatchIn(t))) return false
        if (QUESTION.containsMatchIn(t)) return false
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
                else -> GESTES[mots[0].uppercase()]?.takeIf { (_, mot) ->
                    // Un geste que la phrase ne nomme pas, ou refuse (« pas demi-tour »), n'est pas fait
                    val phraseSimple = simplifie(phrase)
                    Regex("\\b(?:$mot)").containsMatchIn(phraseSimple) && !Regex("\\bpas (?:de |un |a |la |le )?(?:$mot)").containsMatchIn(phraseSimple)
                }?.let { Geste(it.first) }
            }
        }.take(3)
        // Le dernier objet ne compte que si la phrase n'en nomme pas un autre
        val phraseSimple = simplifie(phrase)
        val nommes = actions.filterIsInstance<But>().filter { simplifie(it.objet) in phraseSimple }
        val renvoie = RENVOI.containsMatchIn(phrase.lowercase().replace('’', '\'')) || PLACE.containsMatchIn(phrase.lowercase())
        val utiles = actions.filter { it !is But || it in nommes || nommes.isEmpty() && renvoie }.let { l -> l.filterIndexed { i, a -> !(a is But && (l.getOrNull(i + 1) as? But)?.objet == a.objet) } }
        return if (utiles.isEmpty()) null else Plan(utiles, false)
    }

    private val GESTES = mapOf("AVANCER" to (Ordre.AVANCE to "avanc|march|tout droit|plus loin|viens|approch"), "RECULER" to (Ordre.RECULE to "recul|arriere"),
        "GAUCHE" to (Ordre.GAUCHE to "gauche"), "DROITE" to (Ordre.DROITE to "droite"), "DEMI-TOUR" to (Ordre.DEMI_TOUR to "demi|retourn|derriere"))

    // Il ne doit jamais dire qu'il bouge quand rien ne bouge
    private val PRETEND = Regex("\\b(?:je (?:(?:re)?cherche|me déplace|me dirige|(?:me )?tourne|marche vers|vais vers|m'approche|me mets en route|pars|fonce|continue de chercher|" +
        "vais (?:(?:re)?chercher|avancer|y aller|aller|(?:me )?tourner|marcher|me déplacer|me diriger|bouger|m'approcher|essayer de (?:trouver|chercher)|la trouver|le trouver|la chercher|le chercher))|" +
        "j'avance|je fais (?:un|le) (?:petit )?tour|j'y vais|j'arrive|je suis en train de (?:chercher|avancer|marcher))\\b|^va vers ")
    const val PAS_BOUGE = "Je n'ai pas bougé. Dis-moi par exemple : va vers la porte."
    private val PHRASE = Regex("(?<=[.!?…])\\s+")
    /** La réponse telle qu'il l'a vraiment dite. */
    fun honnete(reponse: String) = reponse.trim().split(PHRASE).map { if (pretend(it)) PAS_BOUGE else it }.distinct().joinToString(" ")
    private val EXCLAMATION = Regex("^(?:Bien, bien, bien|Incroyable) ?!\\s*")
    /** Le modèle s'exclame à chaque phrase : une fois de temps en temps suffit. Rend la phrase, et si elle s'exclame. */
    fun calme(phrase: String, permis: Boolean): Pair<String, Boolean> {
        val m = EXCLAMATION.find(phrase) ?: return phrase to false
        return if (permis) phrase to true else phrase.substring(m.range.last + 1).replaceFirstChar { it.uppercase() } to false
    }
    fun pretend(phrase: String) = PRETEND.containsMatchIn(phrase.lowercase().replace('’', '\''))
}

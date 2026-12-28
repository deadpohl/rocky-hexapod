package fr.essai.brainpoche

import java.text.Normalizer

/** Minuscules, sans accent ni ponctuation : « Lève-toi ! » -> « leve toi ». */
fun simplifie(t: String): String = Normalizer.normalize(t.lowercase(), Normalizer.Form.NFD)
    .replace(Regex("\\p{Mn}+"), "").replace(Regex("[^a-z0-9]+"), " ").trim()

/**
 * Ce que le robot sait faire. bouton : le texte à l'écran ; dit : ce qu'il répond quand on le demande à la voix.
 * libre : accepté sans lui avoir donné la main (se lever, se coucher, s'arrêter).
 */
enum class Ordre(val bouton: String, val dit: String, val libre: Boolean = false) {
    LEVE("Debout", "Hop, je me lève !", true),
    COUCHE("Couché", "D'accord, je me couche.", true),
    STOP("Stop", "Je m'arrête.", true),
    SALUE("Saluer", "Coucou !"),
    DANSE("Danser", "Oh oui, je danse !"),
    BALANCE("Se balancer", "Je me balance."),
    RIT("Rire", "Hi hi hi !"),
    TAPE("Taper du pied", "Boum, boum !"),
    FORT("Faire le fort", "Regarde comme je suis fort !"),
    DEFEND("Se défendre", "Attention, je me défends !"),
    AVANCE("Avancer", "J'avance."),
    RECULE("Reculer", "Je recule."),
    GAUCHE("À gauche", "Je tourne à gauche."),
    DROITE("À droite", "Je tourne à droite."),
    DEMI_TOUR("Demi-tour", "Demi-tour !"),
    TOUR("Tour complet", "Hop, un tour sur moi-même !"),
    VERS_GAUCHE("Regarder à gauche", "Je regarde à gauche."),
    VERS_DROITE("Regarder à droite", "Je regarde à droite."),
    HAUT("Lever le nez", "Je regarde en haut."),
    BAS("Nez droit", "Je regarde devant moi."),
}

/** Les ordres clairs sont reconnus par le code, tout de suite et sans réveiller le modèle. Le reste est de la conversation. */
object Ordres {
    private val AVANT = Regex("^(?:(?:rocky|eh bien|et bien|ben|non|oui|mais|donc|voila|vas y|ecoute|s il te plait|stp|allez|alors|bon|maintenant|et|euh|hey|he|ok|d accord|" +
        "est ce que tu (?:peux|pourrais|veux bien|sais)|tu (?:peux|pourrais|veux bien|sais)|peux tu|veux tu|sais tu|je veux que tu|j aimerais que tu|" +
        "il faut que tu|essaie de|essaye de) )+")
    private val APRES = Regex("(?: (?:alors|donc|s il te plait|stp|rocky|maintenant|un peu|encore|tout de suite|pour (?:moi|nous)|pour voir))+$")

    private val FORMES = listOf(
        Ordre.STOP to "stop|halte|arretons|arrete|arrete toi|t arreter|arrete tout|arrete de (?:bouger|danser|marcher|tourner|avancer|reculer)|ne bouge plus|bouge plus",
        Ordre.LEVE to "leve toi|te lever|te leves?|mets? toi debout|te mettre debout|debout",
        Ordre.COUCHE to "couche toi|te coucher|te couches?|assieds toi|assis toi|t asseoir|couche|allonge toi|t allonger",
        Ordre.DEMI_TOUR to "(?:fais|faire|fasses) (?:un )?demi tour|demi tour|retourne toi|te retourner|tourne toi",
        Ordre.GAUCHE to "(?:tourne|tourner|tournes|va|vas|aller|pivote)(?: toi)?(?: vers| a| sur)? (?:la |ta )?gauche|a gauche",
        Ordre.DROITE to "(?:tourne|tourner|tournes|va|vas|aller|pivote)(?: toi)?(?: vers| a| sur)? (?:la |ta )?droite|a droite|tourne|tourner|continue a tourner|continue de tourner",
        Ordre.RECULE to "recule|recules|reculer|recule toi|te reculer|va en arriere|en arriere|marche en arriere|(?:fais|faire) (?:un|quelques) pas en arriere",
        Ordre.AVANCE to "avance|avances|avancer|va en avant|en avant|marche|marcher|viens|viens ici|viens vers moi|viens la|" +
            "(?:fais|faire) (?:un|quelques) pas(?: en avant)?|va tout droit|avance tout droit",
        Ordre.BALANCE to "balance toi|te balancer|te balances",
        Ordre.DANSE to "danse|danses|danser|(?:fais|faire)(?: moi| nous)? (?:une|ta|la) (?:petite )?danse",
        Ordre.RIT to "ris|rire|rigole|rigoler|rigoles",
        Ordre.SALUE to "(?:dis|dire|fais|faire)(?: moi| nous| lui)? (?:bonjour|coucou|au revoir|salut)(?: (?:avec|de) (?:la|ta) (?:patte|main))?" +
            "|salue|saluer|salue (?:moi|nous)|(?:bouge|bouger|leve|lever|agite|agiter) (?:la|ta|une) patte",
        Ordre.TAPE to "(?:tape|taper|tapes)(?: du| des| avec le| avec ton) pieds?|tape la patte|tape de la patte",
        Ordre.FORT to "(?:fais|faire) (?:le|ton) (?:fort|costaud|muscle)|montre(?: moi| nous)? (?:tes muscles|ta force|que tu es fort|comme tu es fort)",
        Ordre.DEFEND to "defends toi|te defendre|(?:fais|faire) (?:le mechant|peur)|(?:mets toi|te mettre) en defense",
        Ordre.VERS_GAUCHE to "(?:regarde|regarder|tourne (?:la|ta) tete)(?: vers| a| sur)? (?:la |ta )?gauche",
        Ordre.VERS_DROITE to "(?:regarde|regarder|tourne (?:la|ta) tete)(?: vers| a| sur)? (?:la |ta )?droite",
        Ordre.HAUT to "(?:regarde|regarder|leve la tete)(?: vers| en)? (?:le |l )?(?:haut|air|ciel|plafond)|leve (?:la tete|le nez|les yeux)|regarde moi",
        Ordre.BAS to "regarde (?:devant(?: toi)?|tout droit|en bas|par terre)|baisse (?:la tete|le nez|les yeux)",
    ).map { (o, f) -> o to Regex("^(?:$f)$") }

    private val VOIR = Regex("\\b(?:vois|voir|verras|as vu|as tu vu|regarde|regardes|regarder|decris|decrire|camera|devant toi|(?:dans|sur) ma main|combien de doigts|" +
        "c est quoi ca|qu est ce que c est(?: que)? ca|qu est ce que je (?:tiens|porte|montre|fais))\\b")

    /** Le micro entend « pâtes » : à un robot, on parle de ses pattes. */
    fun corrige(phrase: String) = if (Regex("\\b(?:mang|cui|recette|sauce|aim)").containsMatchIn(simplifie(phrase)) || !Regex("\\b(?:tu|t|tes|ta)\\b").containsMatchIn(simplifie(phrase))) phrase
        else phrase.replace("pâtes", "pattes").replace("Pâtes", "Pattes").replace("pâte", "patte")

    /** Faut-il une image de la caméra pour répondre ? */
    fun veutVoir(phrase: String) = VOIR.containsMatchIn(simplifie(phrase)) && !CE_QU_IL_FAIT.containsMatchIn(simplifie(phrase))
    private val CE_QU_IL_FAIT = Regex("\\bce que tu (?:fais|faisais|es en train|viens de)\\b")

    /** nom : celui qu'on lui a donné, pour « Choupi, danse ». */
    fun lis(phrase: String, nom: String = ""): Ordre? {
        var t = simplifie(phrase).replace(" un peu", "")
        val n = simplifie(nom)
        if (n.isNotEmpty()) t = t.removePrefix("$n ").removeSuffix(" $n")
        for (essai in 0..1) {
            exact(t)?.let { return it }
            t = "$t ".replace(AVANT, "").trim().replace(APRES, "")
        }
        // « ça marche va à gauche » : la reconnaissance oublie souvent la virgule. Deux mots au moins, et pas « il va à gauche »
        val mots = t.split(" ")
        for (i in 1..mots.size - 2)
            if (mots[i] in DEBUTS && mots[i - 1] !in SUJETS) exact(mots.drop(i).joinToString(" "))?.let { return it }
        return null
    }

    private fun exact(t: String) = FORMES.firstOrNull { (_, f) -> f.matches(t) }?.first

    private val DEBUTS = setOf("va", "tourne", "leve", "couche", "regarde", "fais", "dis", "tape", "balance", "defends", "retourne", "arrete")
    private val SUJETS = setOf("ne", "n", "il", "elle", "on", "je", "j", "tu", "qui", "se", "me", "m", "ca", "nous", "vous", "que", "lui", "te", "t")
}

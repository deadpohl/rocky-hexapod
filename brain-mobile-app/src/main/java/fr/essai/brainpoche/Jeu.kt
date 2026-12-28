package fr.essai.brainpoche

/** Ce qu'il fait avec un objet, une fois devant. fait : pour qu'il puisse le raconter. mots : ce qu'il laisse échapper, parfois. */
enum class Jouer(val fait: String, val mots: List<String>, val rocky: List<String>) {
    TOUCHE("tu l'as touché de la patte", listOf("Toc toc !", "Coucou, toi !", "Oh, c'est solide !"), listOf("Toc, toc. Matière solide.", "Bonjour, objet.")),
    TAPE("tu as tapé du pied devant", listOf("Boum, boum !", "Tu danses ?"), listOf("Boum, boum. Il ne répond pas.")),
    POUSSE("tu l'as poussé un peu", listOf("Allez, bouge !", "Hop !"), listOf("Lourd. Je pousse.", "Bouge, objet !")),
    AUTOUR("tu as tourné autour", listOf("Et derrière, il y a quoi ?", "Je fais le tour !"), listOf("Je mesure. Derrière, c'est pareil.")),
    PENCHE("tu as penché la tête pour mieux le voir", listOf("Hmm...", "Drôle de forme !"), listOf("Forme bizarre.", "Qui a construit ça ?")),
    DANSE("tu as dansé pour lui", listOf("La la la !", "Hihi !"), listOf("Musique dans les pattes !")),
    RECULE("tu as fait semblant d'avoir peur", listOf("Oh ! Il a bougé ?", "Ouh là !"), listOf("Attention ! Ah non. Tout va bien.")),
}

/** Ce qu'on lui dit au sujet de ses jeux. objet : null pour celui avec lequel il joue. */
sealed interface Consigne {
    data class Interdit(val objet: String?) : Consigne
    data class Permis(val objet: String?) : Consigne
    data class Ensemble(val objet: String?) : Consigne
    /** « Va voir tous les jouets » : il joue seul, un objet après l'autre. */
    data object Tous : Consigne
}

/**
 * Jouer seul : choisir un objet, aller le toucher, et passer à un autre. Le modèle ne sert qu'à choisir et à trouver l'objet ;
 * les gestes ne coûtent presque rien au téléphone. Sans Android ici.
 */
class Jeu(private val hasard: kotlin.random.Random = kotlin.random.Random) {
    private class Partie(val objet: String, val raison: String, val quand: Long) { val gestes = mutableListOf<Jouer>(); var fini = false }
    private val parties = ArrayDeque<Partie>()
    private var pattes = 0

    /** Avec quoi il joue, ou vient de jouer. */
    fun objet(maintenant: Long): String? = parties.lastOrNull()?.takeIf { maintenant - it.quand < RECENT_MS }?.objet

    /** Lit « Je vois un pot rouge : il semble vouloir faire la fête ! ». null si ce n'est pas un objet pour jouer : un mur, ses pattes. */
    fun lis(texte: String): Pair<String, String>? {
        val objet = Curiosite.objet(texte) ?: return null
        val raison = texte.substringAfter(':', "").trim(' ', '!', '.', '?').ifEmpty { "il a une drôle d'allure" }
        return objet to raison
    }

    /** Les deux derniers ne l'intéressent plus : il lui faut du neuf. */
    fun lassant(objet: String) = parties.takeLast(2).any { pareil(it.objet, objet) } || pareil(visite, objet)

    /** Il vient d'y aller à la demande de quelqu'un : ce n'est plus du neuf pour jouer seul. */
    @Volatile var visite = ""
        set(objet) { field = objet; depuis = 0 }
    private var depuis = 0

    fun commence(objet: String, raison: String, maintenant: Long) {
        parties += Partie(objet, raison, maintenant)
        if (visite.isNotEmpty() && ++depuis > 2) visite = ""
        if (parties.size > 6) parties.removeFirst()
    }

    /** Toujours toucher d'abord ; puis un ou deux autres jeux, pas les mêmes que la fois d'avant. */
    fun gestes(): List<Jouer> {
        val avant = parties.dropLast(1).lastOrNull()?.gestes.orEmpty()
        val autres = (Jouer.entries - Jouer.TOUCHE).filter { it !in avant }.shuffled(hasard)
        return listOf(Jouer.TOUCHE) + autres.take(1 + hasard.nextInt(2))
    }

    fun note(geste: Jouer) { parties.lastOrNull()?.gestes?.add(geste) }
    fun finit() { parties.lastOrNull()?.fini = true }
    private val noms = LinkedHashMap<String, String>()
    /** « Cet objet, c'est un jeu d'empilement » : il apprend comment s'appelle ce qu'il a devant lui. Rend (ce qu'il voyait, son nom). */
    fun apprend(phrase: String, maintenant: Long): Pair<String, String>? {
        val vu = objet(maintenant) ?: return null
        val nom = NOM.find(phrase.lowercase().replace('’', '\''))?.groupValues?.get(1)?.trim() ?: return null
        if (nom.split(" ").size > 5) return null
        noms[vu] = nom
        return vu to nom
    }
    /** Le nom appris, sinon ce qu'il voit. */
    fun nomme(objet: String) = noms[objet]?.let { "$it ($objet)" } ?: objet

    /** Un mot de temps en temps, le plus souvent rien. */
    fun mot(geste: Jouer): String? = if (hasard.nextInt(3) == 0) dit(geste) else null
    /** Parle-t-il comme un ingénieur d'Erid ? */
    @Volatile var rocky = true
    fun dit(geste: Jouer) = (if (rocky) geste.rocky else geste.mots).random(hasard)
    fun parle() = hasard.nextInt(3) == 0

    /** Il ne voit que ses pattes : il s'en rend compte, et le dit une fois sur quatre. */
    fun pattes(): String? = if (pattes++ % 4 == 0) PATTES[(pattes / 4) % PATTES.size] else null

    /** Pour répondre à « qu'est-ce que tu fais ? », « pourquoi tu joues avec ça ? » ; vide si la question n'a rien à voir. */
    fun raconte(question: String, maintenant: Long): String {
        val recentes = parties.filter { maintenant - it.quand < RECENT_MS }
        val p = recentes.lastOrNull() ?: return ""
        if (!SUR_LE_JEU.containsMatchIn(simplifie(question))) return ""
        val quoi = p.gestes.distinct().joinToString(", ") { it.fait }.ifEmpty { "tu t'en approchais, mais tu ne l'as pas encore touché ni poussé" }
        val avant = recentes.dropLast(1).map { nomme(it.objet) }.distinct().takeLast(3)
        return "${if (p.fini) "Tu viens de jouer" else "Tu es en train de jouer"} tout seul avec cet objet : ${nomme(p.objet)}. Tu l'as choisi car ${p.raison}. En jouant, $quoi" +
            (if (avant.isEmpty()) "" else ". Avant, tu as joué avec : ${avant.joinToString(", ")}") + ". Réponds en racontant cela avec tes mots"
    }

    /** « Qu'est-ce que tu fais ? » alors qu'on l'a coupé en chemin : le modèle raconterait un jeu qui n'a pas eu lieu. */
    fun enChemin(question: String, maintenant: Long): String? {
        val p = parties.lastOrNull()?.takeIf { maintenant - it.quand < ENCORE_MS && it.gestes.isEmpty() && !it.fini } ?: return null
        if (!QUE_FAIS_TU.containsMatchIn(simplifie(question))) return null
        return "Un objet m'intéresse : ${nomme(p.objet)}. Je m'en approchais, mais je ne l'ai pas encore touché."
    }

    companion object {
        const val ENCORE_MS = 120_000L
        private val QUE_FAIS_TU = Regex("\\b(?:(?:qu est )?ce que tu (?:fais|faisais|es en train de faire)|que (?:fais|faisais) tu|tu (?:fais|faisais) quoi)\\b(?! (?:la nuit|demain|quand|si|pour|sur erid))")
        val ECHAPPE = listOf("Il s'échappe ! Je le rattrape.", "Hé, reviens !", "Il roule ! J'arrive.")
        const val RECENT_MS = 600_000L
        const val DEMANDE = "Tu es un petit robot extraterrestre curieux. Choisis dans cette image un seul objet posé dans la pièce, et parle-lui ou parle de lui en une seule phrase courte, drôle et simple. " +
            "Les pièces grises, beiges et noires au premier plan sont tes propres pattes : n'en parle pas. Pas de mur, pas de sol, pas de personne. S'il n'y a que cela, réponds seulement « rien ». " +
            "Exemples : « Je vois une plante verte : elle boit la lumière, incroyable ! » « Je vois une chaise bleue : quatre pattes, et elle ne marche jamais ? » Commence par « Je vois »."
        private val PATTES = listOf("Oh, ce sont mes pattes ! Elles me cachent la vue.", "Encore mes pattes ! Je me tourne.", "Poussez-vous, mes pattes, je veux voir derrière !")
        private val SUR_LE_JEU = Regex("\\b(?:tu (?:fais|faisais|fabriques|joues|jouais|touches|touchais|trouves|aimes|preferes|as (?:fait|joue|touche|trouve|vu))|tu ne l as pas|fais tu|joues tu|interess\\w*|jouet|jouer|prefere|pourquoi (?:tu|lui|ca|celui la)|raconte moi ce que tu)\\b")

        private val COULEURS = setOf("rouge", "bleu", "bleue", "vert", "verte", "jaune", "orange", "rose", "violet", "violette", "marron", "blanc", "blanche", "dore", "doree")
        private val VAGUES = setOf("petit", "petite", "grand", "grande", "gros", "grosse", "vif", "vive", "objet", "truc", "chose", "fonce", "clair", "joli", "jolie", "le", "la", "les", "un", "une", "ce", "cette", "de", "en")
        /** Le même objet reçoit plusieurs noms : « vase rouge », « grand récipient rouge ». Un nom ou une couleur en commun suffit. */
        fun pareil(a: String, b: String): Boolean {
            fun mots(t: String) = simplifie(t).split(" ").filter { it !in VAGUES && it.length > 2 }.map { if (it in COULEURS) it.removeSuffix("e") else it.trimEnd('s') }.toSet()
            return mots(a).intersect(mots(b)).isNotEmpty()
        }

        private const val LE = "(?:l'|(?:le|la|les|au|aux|du|ce|cet|cette|ton|ta|mon|ma|mes|un|une) )"
        private const val CELA = "(?:ça|cela|ce truc|cet objet|lui|elle)"
        private val INTERDITS = listOf(
                        Regex("^(?:non,? |rocky,? )?$LE([\\p{L}' -]{3,40}?),? (?:c'est|est) (?:un objet )?interdite?[ .!]*$"),
            Regex("\\b(?:n'y touche(?:s)? (?:pas|plus)|(?:pas|plus) touche|touche (?:pas|plus) à $CELA|c'est (?:un objet |un truc )?interdit|tu n'as pas le droit|laisse-(?:le|la)(?: tranquille)?|arrête (?:de jouer|d'y toucher)(?: avec $CELA)?)[ .!]*$"),
            Regex("\\b(?:(?:ne )?(?:touche|joue) (?:pas|plus) (?:à |avec )?|tu n'as pas le droit de (?:toucher|jouer)(?: à| avec)? |interdit de (?:toucher|jouer)(?: à| avec)? |arrête de (?:toucher|jouer avec) |laisse )$LE([\\p{L}' -]{3,40}?)(?: tranquille)?[ .!]*$"))
        private val PERMIS = listOf(
            Regex("\\b(?:tu (?:peux|as le droit de) (?:re)?(?:toucher|jouer)(?: à| avec)? $LE)([\\p{L}' -]{3,40}?)(?: maintenant)?[ .!]*$"),
            Regex("^(?:.*, ?)?$LE([\\p{L}' -]{3,40}?) (?:n'est plus interdite?|est (?:permise?|autorisée?))[ .!]*$"),
            Regex("\\b(?:tu (?:peux|as le droit) (?:d')?(?:y )?(?:re)?toucher|ce n'est plus interdit|c'est (?:permis|autorisé)|tu as le droit)[ .!]*$"))
        private val ENSEMBLE = listOf(
            Regex("\\b(?:joue(?:r|s|z)?|on joue|jouons)(?: (?:ensemble|avec moi|tous les deux))? (?:avec|à|au) $LE([\\p{L}' -]{3,40}?)(?: (?:ensemble|avec moi|avec nous))?[ .!?]*$"),
            Regex("\\b(?:joue[rsz]? avec(?: $CELA)?|on joue|jouons|joue avec moi|jouer avec moi|jouer ensemble|joue ensemble|on peut jouer|à (?:ton|mon) tour)(?: (?:ensemble|avec moi|tous les deux|avec $CELA))?[ .!?]*$"))

        private val NOM = Regex("(?:^|[,.!?] ?|\\balors )(?:ça,?|cela,?|(?:cet objet|ce jouet|ce truc|cette chose|ce que tu (?:vois|touches|as touché))(?: [\\p{L}' -]{2,25}?)?,?) (?:c'est|est|s'appelle) (?:un |une |le |la |l'|ton |mon |ma )([\\p{L}' -]{3,40}?)[ .!]*$")
        private val TOUS = Regex("\\b(?:va|vas|aller|regarde|explore|cherche|joue|jouer|visite|trouve|amuse-toi)\\b.*\\b(?:les|tes|ces|des) (?:autres |différents )?(?:jouets|objets|choses|trucs)\\b|^(?:tu peux )?voir (?:tous )?(?:les|tes) (?:jouets|objets)[ .!]*$|\\b(?:va jouer|joue|amuse-toi) (?:tout(?:e)? seule?)\\b|^(?:allez |maintenant )?(?:va jouer|explore|amuse-toi)[ .!]*$")
        fun ecoute(phrase: String): Consigne? {
            val p = phrase.lowercase().replace('’', '\'').trim()
            if (Regex("\\b(?:pourquoi|est-ce que c'est|qu'est-ce)\\b").containsMatchIn(p)) return null
            fun cherche(l: List<Regex>): Pair<Boolean, String?> {
                for (r in l) r.find(p)?.let { m -> return true to m.groupValues.getOrNull(1)?.trim()?.ifEmpty { null }?.takeIf { !Regex("(?:$CELA|moi|nous)").matches(it) } }
                return false to null
            }
            if (TOUS.containsMatchIn(p) && !Regex("\\b(?:pas|plus|interdits?|laisse)\\b").containsMatchIn(p)) return Consigne.Tous
            cherche(PERMIS).let { (oui, o) -> if (oui) return Consigne.Permis(o) }
            cherche(INTERDITS).let { (oui, o) -> if (oui) return Consigne.Interdit(o) }
            cherche(ENSEMBLE).let { (oui, o) -> if (oui) return Consigne.Ensemble(o) }
            return null
        }
    }
}

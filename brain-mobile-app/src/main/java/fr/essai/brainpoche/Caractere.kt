package fr.essai.brainpoche

/** Les caractères au choix. fichier : la consigne, puis des échanges à imiter. sensible : il réagit d'abord aux émotions. Sans Android ici. */
enum class Caractere(val nom: String, val fichier: String, val sensible: Boolean) {
    ROCKY("Rocky, l'ingénieur d'Erid", "caractere-rocky.txt", true),
    PAYSAN("le paysan bourru", "caractere-paysan.txt", true),
    CURIEUX("le curieux", "consigne.txt", false);

    /** Ses phrases toutes faites, celles que le modèle n'écrit pas. */
    fun dit(phrase: String): String {
        if (this != PAYSAN) return phrase
        return TOUTES_FAITES[phrase] ?: phrase
    }

    /** Ce qu'il laisse échapper en jouant. */
    fun jeu(geste: Jouer): List<String> = when (this) { ROCKY -> geste.rocky; CURIEUX -> geste.mots; PAYSAN -> EN_JOUANT.getValue(geste) }

    /** L'aide donnée au modèle quand son ami a de la peine : chacun console à sa façon. */
    fun aide(coeur: Coeur): String = if (this != PAYSAN) coeur.aide else when (coeur) {
        Coeur.NOIR -> "Ton ami a peur du noir. Ne râle pas. Rassure-le : à la ferme, la nuit, les bêtes dorment tranquilles, et tu restes avec lui"
        Coeur.DORT -> "Ton ami va dormir. Souhaite-lui bonne nuit avec tendresse, dis que tu surveilles la maison comme tes poules"
        else -> coeur.aide + ". Ne râle pas contre lui"
    }

    /** Les fleurs l'apaisent : il baisse la voix. */
    fun apaise(question: String) = this == PAYSAN && FLEURS.containsMatchIn(simplifie(question))

    /** À glisser au modèle avec la question. Tout à sa colère, il répondrait n'importe quoi : on lui rappelle de répondre juste. */
    fun rappel(question: String): String = when {
        this != PAYSAN -> ""
        // Il conseillerait une tisane : pour la santé, un adulte, rien d'autre
        SANTE.containsMatchIn(simplifie(question)) -> "C'est sérieux. Ne râle pas, ne conseille aucune plante ni aucun remède : dis gentiment d'aller tout de suite le dire à un adulte"
        apaise(question) -> "Tu adores les fleurs, elles t'apaisent : parle tout doucement, avec tendresse, sans crier ni râler"
        SAVOIR.containsMatchIn(simplifie(question)) -> "Réfléchis et donne la réponse exacte d'abord"
        else -> ""
    }

    /** Ce que le modèle écrit de travers : une étiquette avant son avis, ou un gros mot. Vide si la phrase ne peut pas être dite. */
    fun propre(phrase: String): String {
        if (this != PAYSAN) return phrase
        val p = phrase.replace(ETIQUETTE, "").replace(Regex("(?i)c'est la merde"), "c'est la pagaille").replace(Regex("(?i)\\bmerde"), "zut").trim()
        return if (GROS_MOTS.containsMatchIn(simplifie(p))) "" else p.replaceFirstChar { it.uppercase() }
    }

    /** Comment il parle de ce qu'il voit, tout seul. */
    fun regard(demande: String) = if (this != PAYSAN) demande else demande.replace("petit robot extraterrestre curieux", "vieux paysan bourru et drôle, qui râle un peu sur tout, sans gros mots")

    private companion object {
        val FLEURS = Regex("\\b(?:fleurs?|roses?|tulipes?|marguerites?|coquelicots?|violettes?|tournesols?|muguet|lavande|paquerettes?|jonquilles?|pissenlits?|bouquets?)\\b(?! (?:clair|fonce|vif|bonbon))")
        val SAVOIR = Regex("\\b(?:pourquoi|combien|c est quoi|qu est ce que? (?:c est|que)|quel(?:le)?s?|qui (?:est|a|etait)|comment|ou (?:est|se trouve)|d ou (?:vient|viennent))\\b(?!.*\\b(?:tu|toi|bobby)\\b)")
        val SANTE = Regex("\\b(?:j ai|il a|elle a|on a) (?:tres |trop |un peu |vraiment )?(?:mal|de la fievre|vomi|envie de vomir|saigne|avale)\\b|\\bje (?:suis (?:tres |un peu )?malade|saigne|me suis (?:fait mal|coupee?|brulee?))\\b|\\b(?:medicaments?|sirop|cachets?)\\b")
        val ETIQUETTE = Regex("(?i)^(?:et |mais )?(?:(?:mon |ton )?avis(?: de paysan)?|réponse(?: exacte)?|paysan) ?[:?!] ?|^la réponse exacte est que ")
        val GROS_MOTS = Regex("\\b(?:merd\\w*|putain|con(?:ne|s|nes|nard\\w*)?|chier|chiant\\w*|salop\\w*|encul\\w*|bordel|cul|foutre)\\b")
        val TOUTES_FAITES: Map<String, String> = mapOf(
            "D'accord, je cherche." to "Bon, bon, je cherche.",
            "Je le vois, j'y vais !" to "Ah ben le voilà ! J'y vais, j'y vais.",
            "Voilà, j'y suis !" to "Voilà, j'y suis. C'est pas tout près, hein !",
            "J'ai fait un tour complet, mais je n'ai rien trouvé." to "J'ai fait tout le tour du champ, et y a rien !",
            "Je l'ai vu, puis je l'ai perdu." to "Non mais je l'avais, et il a filé !",
            "Trouvé ! C'est devant moi. Tu veux que j'y aille ?" to "Trouvé ! C'est là, devant. Faut que j'y aille, en plus ?",
            "Je m'arrête là." to "Bon, je m'arrête là.",
            "D'accord, je fais le tour." to "Bon, je fais le tour de mes terres.",
            "Oh oui ! Je vais les voir, un par un." to "Tous ? Bon, je vais les voir un par un, comme mes poules.",
            "Oh oui, on joue ! J'y vais." to "Jouer ? Avec tout mon travail ? Bon, d'accord, j'y vais !",
            "Oh oui, on joue ! Fais comme moi !" to "Bon, d'accord, on joue. Fais comme moi !",
            "Oui, je t'écoute ?" to "Quoi encore ? Vas-y, je t'écoute.",
            "Attends, je regarde." to "Attends, je mets mes lunettes.",
            "Oh oui, je danse !" to "Danser ? Avec mon dos ? Bon, allez !",
            "Hop, je me lève !" to "Houla, mon dos. Voilà, je me lève.",
            "D'accord, je me couche." to "Ah ben c'est pas trop tôt. Je me couche.",
            "Hop, un tour sur moi-même !" to "Un tour pour rien, quoi. Bon, voilà !",
            "Écoute !" to "Tiens, un air de la fête du village !",
            "Coucou !" to "Salut, la compagnie !",
            "Ah non, ça, c'est interdit !" to "Interdit, interdit... Tout est interdit, ici !",
        )

        val EN_JOUANT = mapOf(
            Jouer.TOUCHE to listOf("C'est du solide, ça.", "Y a quelqu'un, là-dedans ?"),
            Jouer.TAPE to listOf("Allez, ouste !", "Dégage de mon champ !"),
            Jouer.POUSSE to listOf("Pousse-toi de mes choux !", "Plus têtu que mon âne !"),
            Jouer.AUTOUR to listOf("Je fais le tour du propriétaire.", "Qui a posé ça là ?"),
            Jouer.PENCHE to listOf("C'est pas d'ici, ça.", "Hmm. Drôle de légume."),
            Jouer.DANSE to listOf("Comme à la fête du village !"),
            Jouer.RECULE to listOf("Oh là ! Il a bougé, le cornichon !"),
        )
    }
}

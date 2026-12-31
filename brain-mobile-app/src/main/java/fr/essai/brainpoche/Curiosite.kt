package fr.essai.brainpoche

import kotlin.math.abs

/**
 * Quand regarder de soi-même : après un déplacement, puis toutes les vingt secondes. L'image est d'abord comparée aux dernières,
 * ce qui ne coûte presque rien ; le modèle ne la voit que si elle est nouvelle. Sans Android ici.
 */
class Curiosite {
    private var bougeait = false
    private var prochain = 0L
    private val dernieres = ArrayDeque<IntArray>()
    private val remarques = ArrayDeque<String>()
    private var cote = false
    private var deLuiMeme = false   // ce mouvement-là n'appelle pas un nouveau regard
    private var parle = -REMARQUE_MS
    private var vu = ""
    private var vuA = 0L

    /** À appeler régulièrement. Vrai si c'est le moment de prendre une image. */
    fun moment(maintenant: Long, bouge: Boolean): Boolean {
        if (bouge) { bougeait = true; return false }
        if (bougeait) { bougeait = false; if (deLuiMeme) deLuiMeme = false else prochain = maintenant + POSE_MS }
        if (maintenant < prochain) return false
        prochain = maintenant + REGARD_MS
        return true
    }

    /** gris : l'image réduite à quelques points, de 0 à 255. */
    fun aChange(gris: IntArray): Boolean {
        if (dernieres.any { d -> d.size == gris.size && gris.indices.sumOf { abs(gris[it] - d[it]) } <= SEUIL * gris.size }) return false
        dernieres += gris
        if (dernieres.size > 6) dernieres.removeFirst()
        return true
    }

    /** Rien de neuf devant : un coup d'œil d'un côté, puis de l'autre la fois suivante. */
    fun ailleurs(): Ordre { cote = !cote; deLuiMeme = true; return if (cote) Ordre.VERS_GAUCHE else Ordre.VERS_DROITE }

    fun demande(gens: List<String> = emptyList()) = DEMANDE + (if (gens.isEmpty()) "" else " Tu connais la personne sur l'image, c'est ${gens.joinToString(" et ")} : donne son prénom.") + if (remarques.isEmpty()) "" else " Tu as déjà dit : ${remarques.joinToString(" ") { "« $it »" }} Parle d'une autre chose, sans te répéter."

    /** Note ce qu'il a vu. Vrai s'il peut en parler : pas plus d'une remarque par minute. */
    fun note(texte: String, maintenant: Long): Boolean {
        val deja = remarques.any { simplifie(it) == simplifie(texte) }
        vu = texte
        remarques += texte
        if (remarques.size > 2) remarques.removeFirst()
        vuA = maintenant
        if (deja || maintenant - parle < REMARQUE_MS) return false
        parle = maintenant
        return true
    }

    /** Ce que le tour de la pièce lui a appris, pour la question suivante. */
    fun retiens(texte: String, maintenant: Long) { vu = texte; vuA = maintenant }

    /** Le modèle recopie parfois ce qu'il a déjà dit : on enlève ces phrases-là. */
    fun neuf(texte: String): String = texte.trim().split(Regex("(?<=[.!?])\\s+")).filter { p -> remarques.none { simplifie(p) in simplifie(it) } }.joinToString(" ")

    private val salues = HashMap<String, Long>()
    private var demandeA = -QUI_MS
    private var connuA = -CONNU_MS - 1   // un ami vu à l'instant, puis de profil, n'est pas un inconnu

    /** Ce qu'il dit des visages, sans réveiller le modèle : bonjour toutes les dix minutes au plus, « qui est-ce » toutes les trois. */
    fun salue(vus: List<Vu>, maintenant: Long): String? {
        val nouveaux = vus.mapNotNull { it.nom }.distinct().filter { maintenant - (salues[it] ?: -OUBLI_MS) >= OUBLI_MS }
        if (vus.any { it.nom != null }) connuA = maintenant
        if (nouveaux.isNotEmpty()) { nouveaux.forEach { salues[it] = maintenant }; return "Oh ! Bonjour ${nouveaux.joinToString(" et ")} !" }
        return if (vus.count { it.nom == null && it.net } == 1 && vus.none { it.nom != null } && maintenant - connuA > CONNU_MS && demande(maintenant)) "Oh, un humain que je ne connais pas ! $QUI" else null
    }

    /** Il décrirait quelqu'un, alors qu'il a déjà salué une personne qu'il connaît. */
    fun redit(texte: String, maintenant: Long) = salues.values.any { maintenant - it < OUBLI_MS } && QUELQU_UN.containsMatchIn(simplifie(texte))

    fun demande(maintenant: Long): Boolean = (maintenant - demandeA >= QUI_MS).also { if (it) demandeA = maintenant }

    /** À glisser dans la question suivante, une seule fois. */
    fun souvenir(maintenant: Long): String {
        if (vu.isEmpty() || maintenant - vuA > OUBLI_MS) return ""
        val minutes = (maintenant - vuA) / 60_000
        return "${if (minutes == 0L) "À l'instant" else "Il y a $minutes min"}, ta caméra t'a montré : « $vu »".also { vu = "" }
    }

    companion object {
        const val REGARD_MS = 20_000L
        const val POSE_MS = 1000L
        const val REMARQUE_MS = 60_000L
        private val CIBLE = Regex("^(?:Tiens ! )?Je vois (?:(?:un|une|le|la|des|deux) |l')(.+?)(?= (?:qui|que|au|aux|à|avec|sur|sous|dans|devant|derrière|près|posée?s?|contre|en face|et) |[,.:!?;]| :|$)")
        private val PAS_LA = Regex("\\b(?:murs?|sol|plafond|patte|bras|robot|metal|metallique|mecanique|structure|surface|piece|image|homme|femme|personne|humain|visage|garcon|fille|enfant|gris|beige|noire?s?|ecran|fenetre|patte|machine|arme)")
        /** « Je vois une petite sphère jaune au centre... » -> « petite sphère jaune » ; null pour un mur, ses pattes ou quelqu'un. */
        fun objet(texte: String): String? {
            val o = CIBLE.find(texte.trim(' ', '«', '»').replace('’', '\''))?.groupValues?.get(1)?.trim()?.lowercase() ?: return null
            val simple = simplifie(o)
            return if (PAS_LA.containsMatchIn(simple) || simple.split(" ").size > 5) null else o
        }
        private val QUELQU_UN = Regex("\\b(?:homme|femme|personne|humain|visage|garcon|fille|enfant|quelqu un)s?\\b")
        const val CONNU_MS = 60_000L
        const val QUI_MS = 180_000L
        const val QUI = "Qui est-ce ?"
        const val OUBLI_MS = 600_000L
        const val SEUIL = 8
        private val SUR_L_IMAGE = Regex("\\b(?:vois|vu|vue|voir|images?|regard|remarque|camera|objet)")
        /** La question parle-t-elle de ce qu'il voit ? Sinon, son souvenir n'a rien à y faire. */
        fun concerne(question: String) = SUR_L_IMAGE.containsMatchIn(simplifie(question))
        const val DEMANDE = "Tu es un petit robot extraterrestre curieux. Dis tout haut, en une ou deux phrases courtes et simples, la chose la plus intéressante de cette image : d'abord une personne ou un animal, sinon un objet. " +
            "Exemple : « Je vois une plante verte près de la fenêtre. Elle boit la lumière, incroyable ! » Commence par « Je vois ». Ne parle ni des murs ni du sol, ni des pattes beiges et noires sur les côtés, qui sont les tiennes."
    }
}

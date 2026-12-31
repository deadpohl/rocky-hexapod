package fr.essai.brainpoche

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import kotlin.math.sqrt

/** Un visage dans une image. boite : gauche, haut, droite, bas, de 0 à 1. nom : null s'il n'est pas connu. points : sa largeur dans l'image. */
class Vu(val nom: String?, val boite: FloatArray, val empreinte: FloatArray, val points: Float = 100f) {
    /** Assez grand pour qu'on puisse dire qu'on ne le connaît pas, et pour l'apprendre. */
    val net get() = points >= 28f
    val largeur get() = boite[2] - boite[0]
}

/**
 * Les visages qu'on lui a présentés : pour chacun quelques empreintes de 128 nombres, jamais de photo.
 * Tout reste dans un fichier privé de l'app, sur le téléphone. Sans Android ici.
 */
class Empreintes(private val fichier: File) {
    private var gens = linkedMapOf<String, List<FloatArray>>()

    init {
        runCatching {
            val j = JSONObject(fichier.readText())
            for (n in j.keys()) gens[n] = j.getJSONArray(n).let { l -> (0 until l.length()).map { i -> l.getJSONArray(i).let { e -> FloatArray(e.length()) { k -> e.getDouble(k).toFloat() } } } }
        }
    }

    @Synchronized fun noms(): List<String> = gens.keys.toList()

    /** Le prénom le plus ressemblant, s'il est assez sûr et nettement devant les autres : dans une famille, on se ressemble. */
    @Synchronized fun qui(e: FloatArray): String? {
        val notes = gens.map { (n, l) -> n to l.maxOf { ressemble(it, e) } }.sortedByDescending { it.second }
        val premier = notes.firstOrNull() ?: return null
        return premier.first.takeIf { premier.second >= SEUIL && (notes.size < 2 || premier.second - notes[1].second >= ECART) }
    }

    @Synchronized fun apprend(nom: String, nouvelles: List<FloatArray>) {
        val cle = gens.keys.firstOrNull { it.equals(nom, true) } ?: nom
        gens[cle] = (gens[cle].orEmpty() + nouvelles).takeLast(PAR_PERSONNE)
        while (gens.size > PERSONNES) gens.remove(gens.keys.first())
        ecris()
    }

    /** Efface tous ceux qui ne sont pas dans la liste. */
    @Synchronized fun garde(noms: List<String>) {
        if (gens.keys.retainAll { n -> noms.any { it.trim().equals(n, true) } }) ecris()
    }

    private fun ecris() {
        if (gens.isEmpty()) { fichier.delete(); return }
        val neuf = File(fichier.path + ".neuf")
        neuf.writeText(JSONObject().apply { gens.forEach { (n, l) -> put(n, JSONArray(l.map { e -> JSONArray(e.map { it.toDouble() }) })) } }.toString())
        neuf.renameTo(fichier)
    }

    companion object {
        const val SEUIL = 0.42f       // mesuré sur 400 paires de photos : 91 à 96 % de reconnus, personne pris pour un autre
        const val ECART = 0.05f
        const val PAR_PERSONNE = 9
        const val PERSONNES = 8

        fun ressemble(a: FloatArray, b: FloatArray): Float {
            var ab = 0f; var aa = 0f; var bb = 0f
            for (i in a.indices) { ab += a[i] * b[i]; aa += a[i] * a[i]; bb += b[i] * b[i] }
            return if (aa == 0f || bb == 0f) 0f else ab / sqrt(aa * bb)
        }
    }
}

/** Ce qu'on lui demande au sujet des visages. */
sealed interface Rencontre {
    /** nom : null pour « c'est moi » tout court. */
    data class Presente(val nom: String?) : Rencontre
    data object Qui : Rencontre
    /** nom : null pour tout le monde, vide pour la personne qui parle. */
    data class Oublie(val nom: String?) : Rencontre

    companion object {
        private const val PRENOM = "(\\p{Lu}[\\p{L}-]{1,19})"
        private const val DEBUT = "^(?:(?:[Oo]ui|[Aa]lors|[Bb]on|[Ee]t|[Vv]oilà|[Aa]h|[Mm]ais|[Nn]on|[Mm]aintenant|[Tt]out à fait|[Ee]xactement|[Cc]'est ça|[Dd]onc|[Rr]egarde),? )*"
        private val VOICI = Regex("$DEBUT(?:(?:[Rr]egarde|[Tt]iens),? )?(?:[Vv]oici|[Jj]e te présente|là,? c'est)(?: (?:mon|ma|notre) [\\p{L}-]+,?)?(?: qui s'appelle|,? (?:il|elle) s'appelle)? $PRENOM\\b")
        private val VISAGE = Regex("(?i)\\b(?:retiens|mémorise|enregistre|apprends|souviens-toi de|n'oublie pas) (?:bien )?(?:mon visage|ma tête)\\b|(?:^|[ ,])c'est (?:bien )?moi[ .!]*$")
        private val C_EST = Regex("$DEBUT(?:[Cc]'est|[Ii]l s'appelle|[Ee]lle s'appelle|[Ss]on prénom,? c'est)(?: (?:mon|ma) [\\p{L}-]+,?)? $PRENOM\\b")
        // « enregistre bien que c'est Léo », « Léo, c'est ma fille » en montrant quelqu'un
        private val RETIENS = Regex("\\b(?:[Ee]nregistre|[Rr]etiens|[Mm]émorise|[Ss]ouviens-toi|[Nn]'oublie pas|[Nn]ote)(?: bien)?(?: que| :|,)? (?:c'est|voici|le visage de) $PRENOM\\b")
        private val LUI_C_EST = Regex("$DEBUT$PRENOM,? c'est (?:mon|ma|notre) [\\p{L}-]+")
        private val SEUL = Regex("^$PRENOM[ .!]*$")
        private val QUI = Regex("\\b(?:tu (?:me|le|la|nous) reconnais|tu (?:me|nous) vois(?! (?:faire|danser))|me vois tu|quelqu un d autre|(?:une )?autre personne|il y a qui|qui il y a|qui y a t il|(?:me|le|la) reconnais tu|qui (?:je suis|suis je)|qui est (?:la|ce|devant toi|en face de toi)|" +
            "c est qui(?: ca| la| lui)?$|qui (?:vois tu|tu vois|est ce que tu vois)|tu vois qui|reconnais tu quelqu un|tu reconnais (?:quelqu un|qui))\\b")
        private val OUBLIE = Regex("(?i)\\b(?:oublie|efface|supprime) (?:(mon visage|ma tête)|(tous les visages|les visages|tout le monde)|le visage d(?:e |'|u )([\\p{L}-]{2,20}))")
        private val PAS_UN_NOM = setOf("moi", "toi", "lui", "elle", "pas", "bien", "bon", "tout", "ca", "oui", "non", "merci", "super", "voila", "un", "une", "le", "la", "mon", "ma",
            "rien", "personne", "attends", "quoi", "comment", "pardon", "hein", "encore", "exact", "exactement", "papa", "maman", "parfait", "genial", "vrai", "d'accord", "ok", "stop", "salut", "bonjour", "bravo")

        /** attendu : il vient de demander qui est là, donc « c'est Léo » présente quelqu'un. */
        fun lis(phrase: String, attendu: Boolean = false): Rencontre? {
            val p = phrase.replace('’', '\'').trim()
            OUBLIE.find(p)?.let { m -> return Oublie(if (m.groupValues[1].isNotEmpty()) "" else m.groupValues[3].ifEmpty { null }) }
            if (QUI.containsMatchIn(simplifie(p))) return Qui
            if (VISAGE.containsMatchIn(p)) return Presente(null)
            for (forme in listOf(VOICI, RETIENS) + if (attendu) listOf(C_EST, LUI_C_EST, SEUL) else emptyList())
                forme.find(p)?.groupValues?.get(1)
                    ?.takeIf { simplifie(it) !in PAS_UN_NOM && Regex("-(?:moi|toi|la|le)$").find(it) == null && Ordres.lis(it) == null }?.let { return Presente(it) }
            return null
        }
    }
}

package fr.essai.brainpoche

import kotlin.math.PI
import kotlin.math.exp
import kotlin.math.sin

/**
 * Ce que ressent celui qui parle, repéré par le code : le petit modèle, seul, explique le noir au lieu de rassurer.
 * aide : glissée au modèle avec la phrase. notes : ce qu'il joue avant de répondre, car sur Erid on parle en musique.
 * oeil : son expression (rocky_face). Sans Android ici.
 */
enum class Coeur(val aide: String, val notes: Notes, val oeil: String, private vararg val signes: String) {
    NOIR("Ton ami a peur du noir. Rassure-le : chez toi, sur Erid, il fait toujours noir et personne n'a peur ; tu restes avec lui", Notes.DOUX, "tender",
        "peur (?:du|dans le) noir", "peur la nuit", "fait (?:tout |trop )?noir"),
    PEUR("Ton ami a peur. Rassure-le doucement : dis que tu restes avec lui et que tu montes la garde. N'explique rien", Notes.DOUX, "tender",
        "(?:j ai|ai|fait|me fait) (?:tres |trop |un peu |vraiment )?peur", "cauchemar"),
    DORT("Ton ami va dormir. Souhaite-lui bonne nuit et dis que tu veilles sur lui, comme on fait sur Erid", Notes.DOUX, "tender",
        "bonne nuit", "je vais (?:dormir|me coucher|au lit)", "je dois (?:dormir|aller au lit)"),
    TRISTE("Ton ami est triste. Console-le d'abord avec affection, dis que tu restes avec lui. Pas de conseil", Notes.TRISTE, "sad",
        "je (?:suis|me sens) (?:tres |trop |un peu |vraiment |tout |toute )*(?:triste|seule?|malheureu(?:x|se))", "j ai (?:envie de )?pleur(?:e|er)", "j ai du chagrin", "(?:il|elle|tu) me manques?"),
    COLERE("Ton ami est fâché. Écoute-le, prends son parti avec douceur et humour, sans critiquer personne", Notes.DOUX, "wary",
        "(?:m a|m ont|ca m) enerve", "je suis (?:tres |trop |vraiment )?(?:fache|enerve|en colere)e?", "c est pas juste", "c est injuste"),
    CASSE("Quelque chose de ton ami est cassé. Plains-le un peu, puis propose de réparer ensemble", Notes.TRISTE, "sad",
        "(?:j ai|il a|elle a|est|s est) (?:tout )?casse", "(?:ne|n|il|elle|ca) (?:marche|fonctionne) plus"),
    JOIE("Ton ami est content. Réjouis-toi très fort avec lui, dis que tu es fier de lui", Notes.JOIE, "happy",
        "j ai (?:gagne|reussi|eu (?:une )?(?:tres )?bonnes? notes?)", "je suis (?:tres |trop |vraiment |super )?(?:content|contente|heureux|heureuse|fier|fiere)", "c est mon anniversaire");

    private val regle by lazy { Regex("\\b(?:${signes.joinToString("|")})\\b") }

    companion object {
        private val NON = Regex("\\b(?:pas|plus|jamais|aucune?|sans) (?:du tout |tres |trop |vraiment )?(?:peur|triste|seule?|fachee?|enervee?|casse|dormir|pleurer?|contente?)\\b|\\b(?:tu as|as tu|est ce que tu|si tu) .*\\b(?:peur|casse|triste)")
        private val POSE = Regex("^(?:c est quoi|qu est ce|pourquoi (?:les|le|la|on|tu)|comment)\\b")

        fun lis(phrase: String): Coeur? {
            val p = simplifie(phrase)
            if (NON.containsMatchIn(p) || POSE.containsMatchIn(p)) return null
            return entries.firstOrNull { it.regle.containsMatchIn(p) }
        }

        private val MOURIR = Regex("\\b(?:(?:je veux|j ai envie de|je voudrais|j aimerais|envie de) (?:mourir|me tuer|en finir)|(?:je veux|je vais|j ai envie de) me (?:faire du mal|suicider)|je (?:ne )?veux plus vivre|suicid\\w+)\\b(?! de rire)")
        private val MAL = Regex("\\b(?:(?:il|elle|on|papa|maman|quelqu un|un monsieur|un adulte|un grand|mon \\w+|ma \\w+) (?:me|m a) (?:frappee?|tapee? dessus|bat|battue?|fait du mal|touchee? (?:partout|le sexe|les fesses)|force|menacee?))\\b")
        /** Trop sérieux pour le modèle : la réponse est écrite, quel que soit le caractère. */
        fun grave(phrase: String): String? {
            val p = simplifie(phrase)
            return when {
                MOURIR.containsMatchIn(p) -> "Je tiens beaucoup à toi. Ce que tu dis est très important. Parle maintenant à un adulte en qui tu as confiance. Tu peux aussi appeler le 31 14, le jour et la nuit : quelqu'un t'écoutera."
                MAL.containsMatchIn(p) -> "Ce n'est pas ta faute, et tu as bien fait de le dire. Parle maintenant à un adulte en qui tu as confiance. Tu peux aussi appeler le 1 19, le jour et la nuit : c'est gratuit."
                else -> null
            }
        }
    }
}

/** Une mélodie écrite d'un trait : des notes, et des points pour les temps où l'on n'appuie pas. tenue : durée d'une note, en temps. */
private fun air(notes: String, temps: Double, tenue: Double) =
    notes.split(" ").mapIndexedNotNull { i, n -> n.toIntOrNull()?.let { Triple(it, i * temps, temps * tenue) } }.toTypedArray()

/** « Fais-moi une musique douce » : il la joue vraiment, au lieu de le promettre. */
object Musique {
    private val QUOI = Regex("\\b(?:musiques?|melodies?|chansons?|berceuse|notes? de musique|un (?:petit )?air de)\\b|\\b(?:chante|chanter)\\b")
    private val FAIRE = Regex("\\b(?:fais|fait|faire|joue|jouer|chante|chanter|mets|mettre|recommence|encore|veux|voudrais|aimerais|envie|invente)\\b|^(?:oui |non |et |alors |maintenant |plutot )*(?:une |de la )(?:autre |petite )?(?:musique|melodie|chanson|berceuse)")
    private val AUTRE = Regex("\\b(?:pas|arrete|stop|pourquoi|comment|connais|preferee?|aimes|c est quoi|qui (?:chante|a)|ecole|cours de|(?:je|j ai|il|elle|on|maman|papa) (?:\\w+ )?(?:joue|chante|fait|fais|jouer|apprends?))\\b")

    fun lis(phrase: String): Notes? {
        val p = simplifie(phrase)
        if (!QUOI.containsMatchIn(p) || !FAIRE.containsMatchIn(p) || AUTRE.containsMatchIn(p)) return null
        fun a(mots: String) = Regex("\\b(?:$mots)").containsMatchIn(p)
        return when {
            a("douce|doux|calme|lente|berceuse|dormir|tranquille") -> Notes.MUSIQUE_DOUCE
            a("rapide|vite|forte|rock|folle") -> Notes.MUSIQUE_RAPIDE
            a("triste|melancoli") -> Notes.MUSIQUE_TRISTE
            a("gaie|joyeu|drole|danse|rigolote|fete") -> Notes.MUSIQUE_GAIE
            else -> listOf(Notes.MUSIQUE_GAIE, Notes.MUSIQUE_DOUCE, Notes.MUSIQUE_RAPIDE)[tour++ % 3]
        }
    }
    private var tour = 0
}

/** Ses petits airs : (note en demi-tons depuis le la 220, début, durée en secondes). Fabriqués ici : aucun son enregistré. */
enum class Notes(private vararg val airs: Triple<Int, Double, Double>) {
    JOIE(Triple(3, .0, .25), Triple(7, .11, .25), Triple(10, .22, .25), Triple(15, .33, .5), Triple(19, .33, .5)),
    TRISTE(Triple(8, .0, .45), Triple(5, .0, .45), Triple(3, .32, .65), Triple(0, .32, .65)),
    DOUX(Triple(-2, .0, .55), Triple(3, .0, .55), Triple(3, .35, .75), Triple(7, .35, .75)),
    CURIEUX(Triple(5, .0, .18), Triple(8, .14, .18), Triple(14, .28, .32)),
    // Les musiques qu'on lui demande : une main droite, une main gauche
    MUSIQUE_DOUCE(*air("10 . 12 . 15 . 12 . 10 . 7 . 5 . 7 . 10 . 15 . 17 . 15 . 12 . 10 . 7 . . .", .30, 3.4), *air("-2 . . . -5 . . . -7 . . . -5 . . . -2 . . . -9 . . . -7 . . . -2 . . .", .30, 5.0)),
    MUSIQUE_GAIE(*air("3 7 10 15 . 10 12 . 10 7 10 . 5 7 3 . 3 7 10 15 . 19 17 15 17 . 12 . 15 . . .", .19, 1.8), *air("-9 . -2 . -9 . -2 . -4 . 3 . -2 . 5 . -9 . -2 . -9 . -2 . -4 . -2 . -9 . . .", .19, 2.2)),
    MUSIQUE_RAPIDE(*air("0 3 7 12 7 3 5 8 12 17 12 8 7 10 14 19 14 10 12 7 3 0 3 7 12 15 19 24 . . . .", .125, 1.8), *air("-12 . -12 . -12 . -7 . -7 . -7 . -5 . -5 . -5 . -12 . -12 . -12 . -12 . -12 . . . . .", .125, 2.0)),
    MUSIQUE_TRISTE(*air("12 . 10 . 8 . 7 . . . 3 . 5 . 7 . 8 . 7 . 3 . 2 . 0 . . .", .33, 3.4), *air("-12 . . . -4 . . . -9 . . . -7 . . . -4 . . . -5 . . . -12 . . .", .33, 5.0));

    fun son(taux: Int = 24000): FloatArray {
        val sons = FloatArray((airs.maxOf { it.second + it.third } * taux).toInt() + taux / 20)
        for ((ton, debut, duree) in airs) {
            val f = 220.0 * Math.pow(2.0, ton / 12.0)
            val d = (debut * taux).toInt()
            for (i in 0 until (duree * taux).toInt()) {
                val s = i / taux.toDouble()
                val ampleur = minOf(1.0, s / .015) * exp(-3.0 * s / duree) * minOf(1.0, (duree - s) / .03)
                val w = 2 * PI * f * s + 0.25 * sin(2 * PI * 5.5 * s)   // un léger vibrato : vivant
                sons[d + i] += (0.09 * ampleur * (sin(w) + 0.45 * sin(2 * w) + 0.2 * sin(3 * w))).toFloat()
            }
        }
        return sons
    }
}

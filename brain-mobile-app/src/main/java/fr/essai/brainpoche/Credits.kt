package fr.essai.brainpoche

/** « Qui m'a fabriqué ? » : la page de crédits, et la réponse quand on le demande à voix haute. */
object Credits {
    const val TITRE = "Qui m'a fabriqué ?"
    const val PHRASE = "« Voici ceux qui m'ont donné vie. »"

    /** titre, texte, liens (nom à l'écran, adresse). */
    class Partie(val titre: String, val texte: String, vararg val liens: Pair<String, String>)

    val PARTIES = listOf(
        Partie("Rocky, le robot", "Créé, construit et filmé par DeadPohl.",
            "Instagram @_deadpohl_" to "https://www.instagram.com/_deadpohl_", "Projet d'origine" to "https://github.com/deadpohl/rocky-hexapod"),
        Partie("Cette app Android", "Proposée par Fabien Bizot.", "Instagram @fabien.bizot" to "https://www.instagram.com/fabien.bizot/"),
        Partie("Inspiration", "Le personnage du roman « Projet Dernière Chance » d'Andy Weir. Projet de fan, sans lien avec l'auteur, ses éditeurs ou le film."),
        Partie("Licence", "Code : PolyForm Noncommercial 1.0.0. Modèles 3D : CC BY-NC-SA 4.0. Pas d'usage commercial.\nRequired Notice: Copyright (c) 2026 DeadPohl (https://www.instagram.com/_deadpohl_)",
            "Licence du code" to "https://polyformproject.org/licenses/noncommercial/1.0.0", "Licence des modèles 3D" to "https://creativecommons.org/licenses/by-nc-sa/4.0/"))

    val OUTILS = listOf(
        "Claude, d'Anthropic : l'écriture du code",
        "Gemma 4 E2B, de Google : la réflexion (Apache 2.0)",
        "LiteRT-LM, de Google : fait tourner Gemma (Apache 2.0)",
        "Pocket TTS français, de Kyutai, préparé par stephvax : la voix (CC BY 4.0)",
        "Kroko, de Banafo : l'écoute (licence sur sa page huggingface.co/Banafo/Kroko-ASR)",
        "sherpa-onnx : fait tourner la voix et l'écoute (Apache 2.0 ; contient espeak-ng, GPL 3)",
        "OpenCV, YuNet et SFace : les visages (Apache 2.0 et MIT)",
        "OkHttp : le lien avec le robot (Apache 2.0)",
        "Voix : Estelle, de Kyutai (CC0) ; Posée, de CML-TTS (CC BY 4.0) ; paysans énervés et furieux, de Common Voice (CC0) ; paysan dauphinois, enregistré avec l'accord de la personne ; Rocky d'origine, d'après XTTS-v2 de Coqui (CPML, non commercial)")

    private val QUESTION = Regex("\\bqui (?:est ce qui )?(?:t a|t ont|t as|vous a) (?:fabrique|cree|construit|fait|invente|programme|concu|imagine)e?s?$|\\bqui (?:est|sont) (?:ton|tes|votre) (?:createur|createurs|inventeur|constructeur|fabricant|auteur)s?$|\\bpar qui (?:as tu|tu as) ete (?:fabrique|cree|construit|invente|programme)$")

    fun reponse(question: String): String? = if (QUESTION.containsMatchIn(simplifie(question))) "C'est DeadPohl qui m'a créé et construit. Et cette app, qui me fait parler, est proposée par Fabien Bizot." else null
}

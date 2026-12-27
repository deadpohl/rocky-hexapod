package fr.essai.brainpoche

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class EssaisTest {
    @Test fun calculs() {
        assertEquals("7 fois 8, ça fait 56.", Calcul.reponse("Combien font sept fois huit ?"))
        assertEquals("7 fois 8, ça fait 56.", Calcul.reponse("Combien font 7 x 8?"))
        assertEquals("32 moins 17, ça fait 15.", Calcul.reponse("combien ça fait 32-17"))
        assertEquals("17 divisé par 5, ça fait 3, et il reste 2.", Calcul.reponse("Calcule dix-sept divisé par cinq."))
        assertEquals("71 plus 95, ça fait 166.", Calcul.reponse("Combien font soixante et onze plus quatre-vingt-quinze ?"))
    }
    @Test fun nombres() {
        assertEquals(1280, Calcul.nombre("mille deux cent quatre vingts"))
        assertEquals(300, Calcul.nombre("trois cents"))
        assertEquals(180, Calcul.nombre("cent quatre vingt"))
        assertEquals(24, Calcul.nombre("vingt quatre"))
    }
    @Test fun pasUnCalcul() {
        for (q in listOf("Pourquoi le ciel est bleu ?", "Combien de pattes a une araignée ?", "Il était une fois un dragon",
            "Combien font deux pommes plus trois poires ?")) assertNull(q, Calcul.reponse(q))
    }
    @Test fun phrases() {
        val dites = mutableListOf<String>()
        val p = Phrases { dites.add(it) }
        "Il y a 3.5 millions d'années, bien avant nous, la Terre était chaude. Oui ! C'est **vrai**".chunked(3).forEach(p::ajoute)
        p.termine()
        assertEquals(listOf("Il y a 3.5 millions d'années, bien avant nous,", "la Terre était chaude.", "Oui ! C'est vrai"), dites)
    }
    @Test fun lettres() {
        val attendus = mapOf(0 to "zéro", 21 to "vingt et un", 71 to "soixante et onze", 77 to "soixante-dix-sept", 80 to "quatre-vingts",
            81 to "quatre-vingt-un", 91 to "quatre-vingt-onze", 100 to "cent", 200 to "deux cents", 201 to "deux cent un",
            1000 to "mille", 1969 to "mille neuf cent soixante-neuf", 3000 to "trois mille", 80_000 to "quatre-vingt mille")
        attendus.forEach { (n, t) -> assertEquals(t, Lettres.nombre(n)) }
        assertEquals("Il y a soixante-six millions d'années.", Lettres.dis("Il y a 66 millions d'années."))
        assertEquals("trois virgule zéro cinq degrés", Lettres.dis("3,05 degrés"))
        assertEquals("trois cent mille km", Lettres.dis("300 000 km"))
        assertEquals("deux virgule zéro", Lettres.dis("2,0"))
        // et le chemin inverse, pour tous
        for (n in 0..9999) assertEquals(n, Calcul.nombre(Lettres.nombre(n).replace("-", " ").replace("é", "e")))
    }
    @Test fun ordres() {
        val attendus = mapOf(
            "Lève-toi !" to Ordre.LEVE, "Est-ce que tu peux te lever s'il te plaît ?" to Ordre.LEVE, "Couche-toi." to Ordre.COUCHE,
            "Rocky, avance un peu" to Ordre.AVANCE, "Tourne à gauche" to Ordre.GAUCHE, "tourne-toi vers la droite" to Ordre.DROITE,
            "Fais demi-tour" to Ordre.DEMI_TOUR, "Danse !" to Ordre.DANSE, "tu peux danser pour nous" to Ordre.DANSE,
            "Fais-nous une petite danse" to Ordre.DANSE, "Arrête de danser" to Ordre.STOP, "Stop !" to Ordre.STOP,
            "Dis bonjour" to Ordre.SALUE, "Fais coucou avec la patte" to Ordre.SALUE, "Tape du pied" to Ordre.TAPE, "Est-ce que tu pourrais bouger ta patte ?" to Ordre.SALUE,
            "Montre-moi tes muscles" to Ordre.FORT, "Défends-toi" to Ordre.DEFEND, "Recule encore" to Ordre.RECULE,
            "Eh bien danse alors." to Ordre.DANSE, "Arrêtons maintenant." to Ordre.STOP,
            "Non mais tu es connecté au simulateur, regarde à gauche" to Ordre.VERS_GAUCHE, "Regarde vers la droite" to Ordre.VERS_DROITE,
            "Je veux que tu rigoles" to Ordre.RIT, "Regarde en haut" to Ordre.HAUT, "Fais un pas en avant" to Ordre.AVANCE)
        attendus.forEach { (q, o) -> assertEquals(q, o, Ordres.lis(q)) }
        for (q in listOf("Bonjour", "Ne danse pas", "J'aime la danse", "Pourquoi tu danses ?", "Raconte-moi une histoire de danse",
            "Comment on marche sur la Lune ?", "Qui a la main gauche ?", "Je me lève à sept heures", "", "Rocky", "Tu sais nager ?"))
            assertNull(q, Ordres.lis(q))
    }
    @Test fun memoire() {
        val f = java.io.File.createTempFile("memoire", ".json").apply { delete() }
        val m = Memoire(f)
        // Des phrases telles que la reconnaissance les écrit
        assertEquals("D'accord, maintenant je m'appelle Choupy !", m.apprend("Non, tu t’appelles Choupy."))
        assertEquals("D'accord, maintenant je m'appelle Choupi !", m.apprend("Je veux que tu t’appelles choupi maintenant."))
        assertEquals("Enchanté, Camille ! Je m'en souviendrai.", m.apprend("I, je m’appelle Camille."))
        assertEquals("Enchanté, Léo ! Je m'en souviendrai.", m.apprend("Moi c'est Léo"))
        assertEquals("Oui, tu es Camille, je m'en souviens !", m.apprend("je m'appelle camille"))
        for (q in listOf("Comment tu t'appelles ?", "Tu ne t'appelles pas Bob", "tu t'appelles comment", "Tu te souviens de mon prénom?",
            "Est-ce que j'ai un nez ?", "J'ai une question", "J'ai faim", "Pourquoi le ciel est bleu ?")) assertNull(q, m.apprend(q))
        assertEquals("Choupi", m.nom); assertEquals(listOf("Léo", "Camille"), m.prenoms); assertEquals(emptyList<String>(), m.faits)
        for (q in listOf("Tu te souviens que j’ai un chat", "Mon chat s’appelle Moustache en fait j’ai deux chats.",
            "Donc mes chats, c’est moustache et neige.", "Retiens que Neige est toute blanche.")) assertNull(q, m.apprend(q))
        assertEquals(listOf("j'ai un chat", "Mon chat s'appelle Moustache en fait j'ai deux chats", "mes chats, c'est moustache et neige",
            "Neige est toute blanche"), m.faits)
        assertTrue(m.consigne(), "ton ami a un chat ; son chat s'appelle Moustache en fait ton ami a deux chats ; ses chats, c'est moustache et neige" in m.consigne())
        val relu = Memoire(f)
        assertEquals(listOf(m.nom, m.prenoms, m.faits), listOf(relu.nom, relu.prenoms, relu.faits))
        repeat(20) { m.apprend("Retiens que le numéro $it compte") }
        assertEquals(Memoire.FAITS, m.faits.size)
        assertEquals(Ordre.DANSE, Ordres.lis("Choupi, danse !", "Choupi"))
        f.delete()
    }
    @Test fun voir() {
        for (q in listOf("Qu'est-ce que tu vois ?", "Alors est-ce que tu me vois là ?", "Est-ce que tu vois quelque chose avec la caméra ?",
            "Est-ce que tu peux me décrire ?", "Regarde mon dessin", "Combien de doigts ?", "C'est quoi ça ?")) {
            assertNull(q, Ordres.lis(q)); assertTrue(q, Ordres.veutVoir(q))
        }
        for (q in listOf("Au revoir !", "Pourquoi le ciel est bleu ?", "Raconte une histoire")) assertTrue(q, !Ordres.veutVoir(q))
        val image = byteArrayOf(-1, -40, 1, -1, 0, 2, -1, -39)
        val flux = "--frame\r\nContent-Type: image/jpeg\r\n\r\n".toByteArray() + image + "\r\n--frame".toByteArray() + image
        assertEquals(image.toList(), Robot.premiere(flux.inputStream())!!.toList())
        assertNull(Robot.premiere(flux.copyOf(44).inputStream()))
    }
    @Test fun adresses() {
        assertEquals(Adresse("192.168.1.20"), Adresse.lis(" 192.168.1.20 "))
        assertEquals(Adresse("192.168.1.20", 8010), Adresse.lis("http://192.168.1.20:8010/sim"))
        assertEquals("macbook.local", Adresse.lis("macbook.local").toString())
        for (a in listOf("", "bon jour", "1.2.3.4:99999")) assertNull(a, Adresse.lis(a))
    }
    @Test fun finDEcoute() {
        fun duree(appui: (Int) -> Appui, texte: (Int) -> String, volume: (Int) -> Float): Int {
            val f = Fin(); var n = 0
            while (n < 300 && f.encore(appui(n), texte(n), volume(n))) n++
            return n
        }
        val parle = { n: Int -> if (n < 40) 0.2f else 0.004f }
        assertEquals("tenu : jamais seul", 300, duree({ Appui.TENU }, { "" }, parle))
        assertEquals("relâché : trois dixièmes de plus", 13, duree({ if (it < 10) Appui.TENU else Appui.FINI }, { "bonjour" }, parle))
        assertEquals("rien dit : six secondes", 59, duree({ Appui.LIBRE }, { "" }) { 0.004f })
        assertEquals("1,2 s de silence", 51, duree({ Appui.LIBRE }, { "mot ".repeat(minOf(it, 40) / 13) }, parle))
        assertEquals("un mot reconnu en retard", 53, duree({ Appui.LIBRE }, { if (it < 53) "" else "danse" }, parle))
        assertEquals("pièce bruyante : 3 s sans mot", 69, duree({ Appui.LIBRE }, { "mot ".repeat(minOf(it, 39) / 13) }) { 0.2f })
    }
    @Test fun gardien() {
        val l = Limites()
        val ok = Etat(31f, 80, false, 0)
        assertNull(l.arret(ok))
        assertNotNull(l.arret(ok.copy(temperature = 38f)))
        assertNotNull("pas de reprise à 37 °C", l.arret(ok.copy(temperature = 37f)))
        assertNull(l.arret(ok.copy(temperature = 35.5f)))
        assertNotNull(l.arret(ok.copy(chauffe = 2)))
        assertNotNull(l.arret(ok.copy(chauffe = 1)))
        assertNull(l.arret(ok))
        assertNotNull(l.arret(ok.copy(branche = true)))
        for ((n, bon) in listOf(10 to true, 9 to false)) Limites().run { assertEquals("$n %", bon, arret(ok.copy(niveau = n)) == null) }
        assertNotNull("5 % consommés", l.arret(ok.copy(niveau = 75)))
        l.nouvelleSeance()
        assertNull(l.arret(ok.copy(niveau = 75)))
        l.travailMs = Limites.DUREE_MS
        assertNotNull(l.arret(ok.copy(niveau = 75)))
    }
}

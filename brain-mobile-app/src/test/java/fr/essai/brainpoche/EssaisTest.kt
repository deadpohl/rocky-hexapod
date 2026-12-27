package fr.essai.brainpoche

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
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
        assertNotNull(l.arret(ok.copy(niveau = 24)))
        assertNotNull("5 % consommés", l.arret(ok.copy(niveau = 75)))
        l.nouvelleSeance()
        assertNull(l.arret(ok.copy(niveau = 75)))
        l.travailMs = Limites.DUREE_MS
        assertNotNull(l.arret(ok.copy(niveau = 75)))
    }
}

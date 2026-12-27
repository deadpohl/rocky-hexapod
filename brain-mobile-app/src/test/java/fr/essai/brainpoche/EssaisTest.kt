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
        assertEquals(listOf("Il y a 3.5 millions d'années, bien avant nous,", "la Terre était chaude.", "Oui !", "C'est vrai"), dites)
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

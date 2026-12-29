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
        assertEquals("D'accord, maintenant je m'appelle Chouki !", m.apprend("Je veux que tu t’appelles chouki maintenant."))
        assertEquals("Enchanté, Camille ! Je m'en souviendrai.", m.apprend("I, je m’appelle Camille."))
        assertEquals("Enchanté, Léo ! Je m'en souviendrai.", m.apprend("Moi c'est Léo"))
        assertEquals("Oui, tu es Camille, je m'en souviens !", m.apprend("je m'appelle camille"))
        assertEquals("Bien sûr, tu es Léo !", m.apprend("C’est moi Léo."))
        assertEquals("Bien sûr, tu es Camille !", m.apprend("Camille c’est moi."))
        for (q in listOf("Comment tu t'appelles ?", "Tu ne t'appelles pas Bob", "tu t'appelles comment", "Tu te souviens de mon prénom?",
            "Est-ce que j'ai un nez ?", "J'ai une question", "J'ai faim", "Pourquoi le ciel est bleu ?")) assertNull(q, m.apprend(q))
        assertEquals("Chouki", m.nom); assertEquals(listOf("Léo", "Camille"), m.prenoms); assertEquals(emptyList<String>(), m.faits)
        for (q in listOf("Tu te souviens que j’ai un chat", "Mon chat s’appelle Moustache en fait j’ai deux chats.",
            "Donc mes chats, c’est moustache et neige.", "Retiens que Neige est toute blanche.")) assertNull(q, m.apprend(q))
        assertEquals(listOf("j'ai un chat", "Mon chat s'appelle Moustache en fait j'ai deux chats", "mes chats, c'est moustache et neige",
            "Neige est toute blanche"), m.faits)
        assertTrue(m.consigne(), "ton ami a un chat ; son chat s'appelle Moustache en fait ton ami a deux chats ; ses chats, c'est moustache et neige" in m.consigne())
        val relu = Memoire(f)
        assertEquals(listOf(m.nom, m.prenoms, m.faits), listOf(relu.nom, relu.prenoms, relu.faits))
        repeat(20) { m.apprend("Retiens que le numéro $it compte") }
        assertEquals(Memoire.FAITS, m.faits.size)
        assertEquals(Ordre.DANSE, Ordres.lis("Chouki, danse !", "Chouki"))
        f.delete()
    }
    @Test fun carnet() {
        val f = java.io.File.createTempFile("memoire", ".json").apply { delete() }
        val m = Memoire(f)
        for (q in listOf("Il s’appelle Léo, c’est mon fils.", "Le chat noir s'appelle Moustache", "C'est le nom du chat noir.")) assertTrue(q, m.nomme(q))
        for (q in listOf("Tu te souviens des prénoms de mes chats?", "Je m'appelle Léo", "Tu t'appelles Chouki", "Comment s'appelle mon chat ?", "Non, c'est bien", "Il est très gentil"))
            assertTrue(q, !m.nomme(q))
        assertEquals("C'est noté. fils : Léo.", m.note("fils : Léo", "Il s'appelle Léo, c'est mon fils."))
        m.note("chat noir : Moustage", "Le chat noir s'appelle moustage"); assertTrue(m.nomme("Non, c’est moustache."))
        m.note("chat noir : moustache", "Non, c’est moustache."); m.note("chat blanc : Neige", "Le chat blanc s'appelle neige")
        assertEquals(listOf("fils : Léo", "chat noir : Moustache", "chat blanc : Neige"), m.faits)
        assertNull("inventé", m.note("chien : Rex", "Le chat s'appelle Neige")); assertNull(m.note("RIEN", "C'est mon livre"))
        m.utile("Tu te souviens des prénoms de mes chats?").let { assertTrue(it, "Moustache" in it && "Neige" in it && "Léo" !in it) }
        assertTrue("Léo" in m.utile("Tu as retenu son prénom?")); assertTrue("Léo" !in m.utile("De quelle couleur est le chat ?"))
        assertEquals("", m.utile("Pourquoi le ciel est bleu ?")); assertEquals(m.faits, Memoire(f).faits)
        f.delete()
    }
    @Test fun visages() {
        val f = java.io.File.createTempFile("visages", ".json").apply { delete() }
        fun e(vararg v: Float) = FloatArray(128) { v.getOrElse(it) { 0f } }
        val c = Empreintes(f)
        assertNull(c.qui(e(1f)))
        c.apprend("Camille", listOf(e(1f, 0.1f), e(1f, 0.2f))); c.apprend("Léo", listOf(e(0f, 0f, 1f)))
        assertEquals("Camille", c.qui(e(2f, 0.3f))); assertEquals("Léo", c.qui(e(0f, 0.1f, 3f))); assertNull(c.qui(e(0f, 0f, 0f, 1f)))
        assertNull("trop proches", c.qui(e(1f, 0f, 1f)))
        val relu = Empreintes(f); assertEquals(listOf("Camille", "Léo"), relu.noms()); assertEquals("Léo", relu.qui(e(0f, 0f, 1f)))
        relu.garde(listOf(" camille")); assertEquals(listOf("Camille"), Empreintes(f).noms()); relu.garde(emptyList()); assertTrue(!f.exists())

        for ((q, r) in mapOf("Voici Léo." to Rencontre.Presente("Léo"), "Alors, je te présente mon fils, il s’appelle Léo" to Rencontre.Presente("Léo"),
            "Regarde-moi bien, c’est moi." to Rencontre.Presente(null), "Retiens mon visage" to Rencontre.Presente(null), "Est-ce que tu me reconnais ?" to Rencontre.Qui,
            "Qui est là ?" to Rencontre.Qui, "C'est qui ?" to Rencontre.Qui, "Oublie mon visage" to Rencontre.Oublie(""), "Oublie le visage de Léo" to Rencontre.Oublie("Léo"),
            "Efface tous les visages" to Rencontre.Oublie(null))) assertEquals(q, r, Rencontre.lis(q))
        for (q in listOf("Oui, c’est Léo.", "Il s'appelle Léo, c'est mon fils", "Léo.")) { assertNull(q, Rencontre.lis(q)); assertEquals(q, Rencontre.Presente("Léo"), Rencontre.lis(q, true)) }
        // Dites à la version 0.9
        for (q in listOf("Alors enregistre bien que c’est Léo.", "Oui, tout à fait, voici Léo")) assertEquals(q, Rencontre.Presente("Léo"), Rencontre.lis(q))
        assertEquals(Rencontre.Presente("Léo"), Rencontre.lis("Léo c’est ma fille.", true)); assertNull(Rencontre.lis("Léo c’est ma fille."))
        for (q in listOf("Est-ce que tu me vois?", "Alors qui était avec moi, tu vois quelqu’un d’autre?", "Et à côté de moi, il y a qui.", "Est-ce que tu vois une autre personne avec moi?",
            "Non, je crois pas que tu me vois.")) assertEquals(q, Rencontre.Qui, Rencontre.lis(q))
        assertEquals(Rencontre.Presente(null), Rencontre.lis("Et là devant toi donc, c’est moi."))
        val balle = Dernier(But("balle jaune", false), true)
        assertEquals(Plan(listOf(But("personne", true)), false), Plans.lis("Approche-toi de moi.", "", balle))
        assertEquals(Plan(listOf(But("balle jaune", true)), false), Plans.lis("Recherche une balle jaune s’il te plaît et vas-y une fois que tu l’as trouvé."))
        assertEquals(Plan(listOf(Geste(Ordre.DROITE), But("tabouret rouge", false)), false), Plans.lis("Donc maintenant, tourne sur la droite et regarde si tu trouves un tabouret rouge."))
        for (q in listOf("Ça va bien, tu vois là devant toi, c’est moi.", "Et à côté de moi, il y a qui.")) assertTrue(q, !Plans.douteux(q, balle))
        assertEquals("Je te vois." to false, Plans.calme("Bien, bien, bien ! je te vois.", false)); assertEquals("Incroyable ! Un chat." to true, Plans.calme("Incroyable ! Un chat.", true))
        for (q in listOf("C'est super", "Oui.", "Voici mon dessin", "Qui est le président ?", "Je m'appelle Léo", "Regarde-moi", "Danse !", "Merci.", "Rien")) assertNull(q, Rencontre.lis(q, true))

        assertEquals(Plan(listOf(But("Léo", false)), false), Plans.lis("Trouve léo", gens = listOf("Léo"))); assertNull(Plans.lis("Trouve léo"))
        val loin = Pilote.distance(Pilote.corps(floatArrayOf(0.48f, 0.3f, 0.505f, 0.33f))); val pres = Pilote.distance(Pilote.corps(floatArrayOf(0.4f, 0.3f, 0.5f, 0.42f)))
        assertTrue("$loin $pres", loin in 1.2..1.8 && pres == 0.0)
        val k = Curiosite(); val leo = Vu("Léo", floatArrayOf(0f, 0f, 1f, 1f), e()); val autre = Vu(null, leo.boite, e()); assertNull("trop loin", k.salue(listOf(Vu(null, leo.boite, e(), 15f)), 500))
        assertEquals("Oh ! Bonjour Léo !", k.salue(listOf(leo), 1000)); assertNull(k.salue(listOf(leo), 60_000)); assertTrue(k.salue(listOf(autre), 121_000)!!.endsWith(Curiosite.QUI))
        assertNull(k.salue(listOf(autre), 130_000)); assertNull(k.salue(emptyList(), 140_000))
    }
    @Test fun plans() {
        fun g(vararg o: Ordre, suite: Boolean = false) = Plan(o.map { Geste(it) }, suite)
        fun b(o: String, marcher: Boolean = true) = Plan(listOf(But(o, marcher)), false)
        val attendus = mapOf(
            "Regarde un peu sur la gauche et dis-moi ce que tu vois." to g(Ordre.VERS_GAUCHE, suite = true),
            "Tourne sur la gauche et avance un peu et puis décris-moi ce que tu vois." to g(Ordre.GAUCHE, Ordre.AVANCE, suite = true),
            "Ok, ça marche va à gauche." to g(Ordre.GAUCHE), "Alors avance," to g(Ordre.AVANCE),
            "C’est parfait, allez maintenant, danse." to g(Ordre.DANSE), "Lève-toi, avance et danse !" to g(Ordre.LEVE, Ordre.AVANCE, Ordre.DANSE),
            "Avance vers la balle jaune." to b("balle jaune"), "Est-ce que tu peux aller vers la porte ?" to b("porte"),
            "Cherche la poubelle rouge" to b("poubelle rouge", false), "Approche-toi du carton" to b("carton"),
            "Viens vers moi" to b("personne"), "Va jusqu’à la table s'il te plaît" to b("table"),
            "Va vers la porte et danse" to Plan(listOf(But("porte", true), Geste(Ordre.DANSE)), false))
        attendus.forEach { (q, p) -> assertEquals(q, p, Plans.lis(q)) }
        for (q in listOf("Tu ne peux pas te déplacer encore.", "Elle va à gauche", "Raconte l'histoire d'un chat qui danse, et chante",
            "Le dragon avance, puis il dort", "Cherche la réponse", "Ne danse pas", "Tu as combien de pattes ?", "On va travailler ensemble",
            "Ah ouais j’oublie que tu ne sais pas encore bien marcher par toi-même.")) assertNull(q, Plans.lis(q))
    }
    /** Des phrases dites au robot, telles que la reconnaissance les a écrites. */
    @Test fun deplacements() {
        val balle = Dernier(But("balle jaune", true))
        fun b(o: String, marcher: Boolean = true) = Plan(listOf(But(o, marcher)), false)
        for ((q, p) in mapOf("Recherche la balle jaune" to b("balle jaune", false), "Trouve la balle jaune et" to b("balle jaune", false),
            "Aller va vers la balle jaune." to b("balle jaune"), "Déplace-toi vers la balle jaune." to b("balle jaune"),
            "C’est un peu laborieux. Recherche la balle jaune et va vers elle." to b("balle jaune"),
            "Ou là cette réponse elle est très étrange, recherche le tabouret rouge." to b("tabouret rouge", false),
            "Va vers le cube bleu s'il te plaît." to b("cube bleu"), "Rejoins la porte" to b("porte"))) assertEquals(q, p, Plans.lis(q))
        for ((q, p) in mapOf("Oui, va vers elle." to b("balle jaune"), "Tu n’avances pas là." to b("balle jaune"), "Recommence !" to b("balle jaune"),
            "J’ai l’impression que tu ne recherches pas." to b("balle jaune"), "va vers lui, vers le tabouret jaune." to b("tabouret jaune"),
            "Cherche-la" to b("balle jaune", false), "Vas-y" to b("balle jaune"))) assertEquals(q, p, Plans.lis(q, "", balle))
        assertNull(Plans.lis("Oui", "", balle)); assertEquals(b("balle jaune"), Plans.lis("Oui, d'accord.", "", balle.copy(propose = true)))
        assertNull(Plans.lis("va vers elle"))
        for (q in listOf("Le tabouret rouge pardon.", "Non, il est quelque part autour de toi.", "Tu pourrais avancer jusqu'au mur")) assertTrue(q, Plans.douteux(q, balle))
        for (q in listOf("Pourquoi le ciel est bleu ?", "Raconte-moi une histoire de dragon qui marche", "On va aller vers le parc demain.")) assertTrue(q, !Plans.douteux(q, null))
        assertEquals(b("cube bleu"), Plans.traduit("CHERCHER cube bleu, ALLER cube bleu", "Trouve ce cube bleu", null))
        assertEquals(b("tabouret rouge"), Plans.traduit("ALLER tabouret rouge, CHERCHER balle jaune", "Le tabouret rouge pardon.", balle))
        assertEquals(b("balle jaune"), Plans.lis("Elle est juste devant toi, vas-y fonce dedans", "", balle))
        // D'autres, dites à la version 0.8
        for ((q, p) in mapOf("Essaie de me trouver." to b("personne", false), "Tourne à droite jusqu’à me voir." to b("personne", false),
            "Allez encore jusqu’à me voir" to b("personne", false), "Allez trouve-moi. Je suis barbu." to b("personne", false),
            "Non, pas demi-tour continue à tourner s’il te plaît et arrête-toi quand tu vois un humain avec une barbe." to b("humain avec une barbe", false),
            "Trouve-moi et regarde-moi s’il te plaît." to Plan(listOf(But("personne", false), Geste(Ordre.HAUT)), false))) assertEquals(q, p, Plans.lis(q, "", balle))
        assertNull(Plans.traduit("DEMI-TOUR", "Non, pas demi-tour s'il te plaît", balle)); assertNull(Plans.traduit("DEMI-TOUR", "Pas le barbu devant toi.", balle))
        assertEquals(Plan(listOf(Geste(Ordre.DROITE)), false), Plans.traduit("DROITE", "Pivote donc à droite", balle))
        for (q in listOf("Et maintenant qu’est-ce qui vois-tu devant toi?", "Voilà et maintenant il est devant la caméra si tu regardes devant toi tu le verras."))
            assertTrue(q, Ordres.veutVoir(q) && Plans.lis(q, "", balle) == null && !Plans.douteux(q, balle))
        assertNull("inventé", Plans.traduit("ALLER porte", "Tu te souviens ?", null)); assertNull(Plans.traduit("RIEN", "Tu sais marcher ?", null))
        for (q in listOf("D'accord, je cherche la balle !", "J'avance vers toi.", "Je vais aller vers la porte.")) assertTrue(q, Plans.pretend(q))
        for (q in listOf("Je vais bien, merci !", "Je marche sur six pattes.", "Je ne bouge pas.")) assertTrue(q, !Plans.pretend(q))
        assertEquals("Oui ! ${Plans.PAS_BOUGE}", Plans.honnete("Oui ! Je cherche la balle. J'avance."))
    }
    @Test fun pilote() {
        assertEquals(0.0, Pilote.angle(floatArrayOf(0.4f, 0.4f, 0.6f, 0.6f)), 0.01)
        assertTrue(Pilote.angle(floatArrayOf(0.7f, 0.4f, 0.8f, 0.6f)) in 35.0..40.0)
        val loin = Pilote.distance(floatArrayOf(0.48f, 0.4f, 0.52f, 0.53f))
        val pres = Pilote.distance(floatArrayOf(0.4f, 0.3f, 0.6f, 0.7f))
        assertTrue("$loin $pres", loin > 1.5 && pres < Pilote.ARRET_M)
        assertEquals(0.0, Pilote.distance(floatArrayOf(0.1f, 0.2f, 0.9f, 0.6f)), 0.0)
    }
    @Test fun curiosite() {
        val c = Curiosite()
        assertTrue(c.moment(1000, false)); assertTrue(!c.moment(20_000, false)); assertTrue(!c.moment(20_500, true))
        assertTrue(!c.moment(20_600, false)); assertTrue("à l'arrêt", c.moment(21_700, false)); assertTrue(!c.moment(40_000, false))
        c.ailleurs(); assertTrue(!c.moment(40_100, true)); assertTrue("pas en boucle", !c.moment(41_600, false)); assertTrue(c.moment(41_800, false))
        val a = IntArray(192) { 100 }
        assertTrue(c.aChange(a)); assertTrue(!c.aChange(IntArray(192) { 104 })); assertTrue(c.aChange(IntArray(192) { if (it < 40) 180 else 100 })); assertTrue("déjà vu", !c.aChange(a))
        assertTrue(c.note("Je vois un chat.", 100_000)); assertTrue(!c.note("Je vois une tasse.", 150_000)); assertTrue("tasse" in c.demande())
        assertTrue("tasse" in c.souvenir(270_000)); assertEquals("", c.souvenir(270_000)); assertTrue(c.note("Je vois un lit.", 290_000))
    }
    @Test fun coeur() {
        for ((p, c) in mapOf("J'ai peur du noir." to Coeur.NOIR, "Les monstres me font peur, j'ai très peur" to Coeur.PEUR, "Je vais dormir, bonne nuit !" to Coeur.DORT, "Je suis un peu triste" to Coeur.TRISTE,
            "Mon frère m'a énervé !" to Coeur.COLERE, "J'ai cassé ma tour en briques" to Coeur.CASSE, "J'ai eu une bonne note aujourd'hui" to Coeur.JOIE)) assertEquals(p, c, Coeur.lis(p))
        for (p in listOf("Je n'ai pas peur", "Est-ce que tu as peur du noir ?", "Pourquoi le vase est cassé ?", "Il fait beau", "Je suis pas triste", "C'est quoi un cauchemar ?", "Va vers la balle")) assertNull(p, Coeur.lis(p))
        for (p in listOf("Je veux mourir", "J'ai envie de me faire du mal", "Je ne veux plus vivre")) assertTrue(p, Coeur.grave(p)!!.contains("31 14"))
        for (p in listOf("Mon oncle me frappe", "Il m'a fait du mal")) assertTrue(p, Coeur.grave(p)!!.contains("1 19"))
        for (p in listOf("Je veux mourir de rire", "Mon frère m'a énervé", "Je suis triste", "Le chat me fait rire")) assertNull(p, Coeur.grave(p))
        for (n in Notes.entries) n.son().let { s -> assertTrue(s.all { kotlin.math.abs(it) < 0.6f }); assertTrue(n.name.startsWith("MUSIQUE") || s.size in 12000..30000); assertTrue(kotlin.math.abs(s.last()) < 0.01f); assertTrue(s.any { it > 0.05f }) }
    }

    @Test fun appel() {
        for (p in listOf("Shouki, viens ici", "Salut choukie", "Chou ki tu m'entends ?", "Hé Chouki !", "Des shouking, qu’est-ce que tu fais?", "Stop !")) assertTrue(p, Appel.pourLui(p, "Chouki", false))
        for (p in listOf("Tu as fini tes devoirs ?", "Je vais chercher du pain", "Il y a de la soupe ce soir", "Arrête de courir", "Le robot est tombé", "")) assertTrue(p, !Appel.pourLui(p, "Chouki", false))
        assertTrue(!Appel.pourLui("Une chouette passe", "Chouki", false)); assertEquals(Geste(Ordre.STOP), Plans.lis("Et shouki arrête-toi.", "Chouki", null)?.actions?.single())
        assertTrue(Appel.pourLui("Et celui-là ?", "Chouki", true)); assertTrue(Appel.pourLui("Dis robot, danse", "", false)); assertTrue(Appel.pourLui("Rocki danse", "", false))
    }

    @Test fun questionsPasOrdres() {
        val d = Dernier(But("ballon jaune", false))
        for (p in listOf("Et tu viens d’où toi, Chouki.", "Tu viens d'où?", "Tu trouves que c’est le camion ça?", "Comme le lapin, tu as vu le lapin qui était sur ta droite")) { assertNull(p, Plans.lis(p, "Chouki", d)); assertTrue(p, !Plans.douteux(p, d)) }
        assertEquals(But("camion", true), Plans.lis("Ok j’oublie alors va vers le camion.", "", d)?.actions?.single())
        assertNull(Plans.lis("Hier le chat va vers la porte", "", null))
        assertNull(Plans.traduit("ALLER ballon jaune", "Avance donc jusqu'au bout", d)); assertEquals(But("ballon jaune", true), Plans.traduit("ALLER ballon jaune", "Tu devrais t'approcher de lui", d)?.actions?.single())
        for (p in listOf("Eh bien regarde autour de toi et tu vas aller voir tous les jouets.", "Va jouer !", "Explore", "Joue avec tes jouets")) assertEquals(p, Consigne.Tous, Jeu.ecoute(p))
        for (p in listOf("Ne touche pas aux jouets", "Il y a plein de jouets")) assertTrue(p, Jeu.ecoute(p) != Consigne.Tous)
        assertEquals("Combien tu as de pattes?", Ordres.corrige("Combien tu as de pâtes?")); assertEquals("Tu aimes les pâtes ?", Ordres.corrige("Tu aimes les pâtes ?"))
        val j = Jeu(); assertNull(j.apprend("Cet objet, c'est un jeu", 0)); j.commence("petit jouet multicolore", "il brille", 0)
        assertEquals("petit jouet multicolore" to "jeu d'empilement", j.apprend("Alors cet objet multicolore, c’est un jeu d’empilement.", 10)); assertNull(j.apprend("C'est un beau jour", 10))
        assertTrue("jeu d'empilement" in j.raconte("Tu joues à quoi ?", 20))
        assertEquals(18.0, Pilote.duCorps(33.0, 0.15), 1.5); assertTrue(Pilote.duCorps(-40.0, 3.0) in -40.0..-37.0)
    }

    @Test fun tourDesObjets() {
        for (p in listOf("Très bien et m’écoute. Découvre un peu tous les objets autour de toi.", "Le tour et décris-moi tous les objets que tu vois.", "Continue, fais le tour.", "Fais un tour sur toi-même et à chaque fois que tu vois un objet nouveau, décris le moi.",
            "Non c’est bon. Compte combien il y a d’objets dans la pièce?", "Oui, mais il n’y a pas que ça autour de toi, autour de toi il y a une multitude d’objets.".substringAfter("toi, "), "Combien d'objets tu vois ?", "Qu'est-ce qu'il y a autour de toi ?", "Décris-moi les jouets",
            "Shoukie tu peux compter tous les objets.", "Ok shouki tourne autour de toi et regarde tous les jouets et décris les mois un par un.", "Je veux que tu comptes les objets tout autour de toi."))
            assertTrue(p, Plans.lis(p, "Chouki")?.actions?.single() is Inventaire)
        assertTrue((Plans.lis("Combien y a-t-il de jouets ?")!!.actions.single() as Inventaire).compte)
        for (p in listOf("Fais un toi sur toi-même.", "Shoukie fait un tour sur toi-même.", "Fais un tour", "Tourne sur toi-même")) assertEquals(p, Geste(Ordre.TOUR), Plans.lis(Appel.sansNom(p, "Chouki"), "Chouki")?.actions?.single())
        for (p in listOf("Fais le tour de la table", "J'ai fait le tour du lac", "Ne fais pas le tour", "Fais un tour de magie", "Combien font deux et deux ?", "Combien d'enfants tu as ?", "Va voir tous les jouets autour de toi", "Raconte-moi une histoire", "Mon jouet est cassé", "Combien de jouets Léo a eus ?".replace("jouets", "cadeaux"))) assertTrue(p, Plans.lis(p, "Chouki")?.actions.orEmpty().none { it is Inventaire || it == Geste(Ordre.TOUR) })
        assertEquals(Consigne.Tous, Jeu.ecoute("Voir tous les jouets."))
        for (p in listOf("J’oublie pourtant tu es devant le tabouret rouge", "Tu es à côté de la balle")) assertTrue(p, !Plans.douteux(p, Dernier(But("boîte rouge", false))) && Plans.lis(p, "Chouki", Dernier(But("boîte rouge", false))) == null)
        assertTrue(Plans.douteux("Il est plutôt derrière toi", Dernier(But("boîte rouge", false))))
        assertEquals("Ok recherche les cubes", Appel.sansNom("Ok Shoukied recherche les cubes", "Chouki")); assertEquals("va vers le robot", Appel.sansNom("va vers le robot", "")); assertEquals("Je m'appelle Chouki", Appel.sansNom("Je m'appelle Chouki", "Chouki")); assertEquals("Chouki", Appel.sansNom("Chouki", "Chouki"))
        assertEquals(listOf("ballon blanc", "voiture rouge"), Tour.liste("Ballon blanc, voiture rouge, rien.")); assertNull(Tour.nom("Rien")); assertEquals("ballon jaune", Tour.nom("Un ballon jaune."))
        assertTrue("8 objets" in Tour.resume(List(8) { "x" }, true, true)); assertTrue("1 objet." in Tour.resume(listOf("x"), true, true))
        assertTrue(!Ordres.veutVoir("Tu peux me décrire ce que tu fais.")); assertTrue(Ordres.veutVoir("Décris ce que tu vois"))
        val j = Jeu(); j.commence("ballon jaune", "il roule", 0); assertTrue("pas encore touché" in j.enChemin("Tu peux me décrire ce que tu fais.", 10)!!); assertNull(j.enChemin("Quel âge as-tu ?", 10)); j.note(Jouer.TOUCHE); assertNull(j.enChemin("Qu'est-ce que tu fais ?", 10))
    }

    @Test fun paysan() {
        val p = Caractere.PAYSAN
        assertEquals("Bon, bon, je cherche.", p.dit("D'accord, je cherche.")); assertEquals("D'accord, je cherche.", Caractere.ROCKY.dit("D'accord, je cherche.")); assertEquals("Rome.", p.dit("Rome."))
        assertTrue(p.apaise("Regarde la rose dans le vase")); assertTrue(!p.apaise("Va vers le ballon rose clair")); assertTrue(!Caractere.ROCKY.apaise("Une fleur"))
        assertTrue("exacte" in p.rappel("Combien de pattes a une araignée ?")); assertTrue("fleurs" in p.rappel("C'est quoi ta fleur préférée ?")); assertEquals("", p.rappel("Pourquoi tu râles ?")); assertEquals("", Caractere.ROCKY.rappel("Pourquoi le ciel est bleu ?"))
        for (q in listOf("J'ai mal au ventre, je prends quoi ?", "Je me suis coupé", "Je peux prendre un médicament ?")) assertTrue(q, "adulte" in p.rappel(q)); assertTrue("adulte" !in p.rappel("J'ai mangé une pomme"))
        assertEquals("Ah ben, la baleine !", p.propre("Mon avis de paysan : ah ben, la baleine !")); assertEquals("Sinon c'est la pagaille !", p.propre("Sinon c'est la merde !")); assertEquals("", p.propre("Quel con !")); assertEquals("Un cornichon, hein !", p.propre("Un cornichon, hein !"))
        for (o in listOf(Ordre.LEVE, Ordre.COUCHE, Ordre.DANSE, Ordre.TOUR, Ordre.SALUE)) assertTrue(o.name, p.dit(o.dit) != o.dit)
        for (g in Jouer.entries) assertTrue(p.jeu(g).isNotEmpty())
        for (c in Coeur.entries) assertTrue(c.name, "Erid" !in p.aide(c)); assertTrue("Erid" in Caractere.ROCKY.aide(Coeur.NOIR))
        for (d in listOf(Curiosite.DEMANDE, Jeu.DEMANDE)) assertTrue("paysan" in p.regard(d) && "extraterrestre" !in p.regard(d))
        for (c in Caractere.entries) java.io.File("src/main/assets/${c.fichier}").readText().split("---\n").let { t -> assertTrue(t[0].length > 300); if (c.sensible) assertTrue(t[1].trim().lines().all { l -> l.split(" | ").size == 2 }) }
    }

    @Test fun musique() {
        assertEquals(Notes.MUSIQUE_DOUCE, Musique.lis("Shoukie fait moi une musique douce"))
        for (p in listOf("Shoukie, tu peux me faire des notes de musique et", "Une musique tous.", "Chante-moi une chanson", "Joue une musique rapide", "Je veux une autre musique")) assertTrue(p, Musique.lis(p) != null)
        for (p in listOf("Tu aimes la musique ?", "Pourquoi les gens font de la musique ?", "Arrête la musique", "Papa joue de la musique", "C'est dommage je n'entends pas la mélodie", "On joue au ballon", "Je fais de la musique à l'école")) assertNull(p, Musique.lis(p))
        for (n in Notes.entries) { val s = n.son(); assertTrue(n.name, s.maxOf { kotlin.math.abs(it) } in 0.05f..0.9f) }
        for (n in Notes.entries.filter { it.name.startsWith("MUSIQUE") }) assertTrue(n.name, n.son().size / 24000.0 in 3.0..16.0)
    }

    @Test fun appelMalEntendu() {
        val n = "Choukie"
        for (p in listOf("Shoukie et", "Shokkin.", "Et shoukie", "Chouki !")) { assertTrue(p, Appel.pourLui(p, n, false)); assertTrue(p, Appel.nomSeul(p, n)) }
        assertTrue(!Appel.nomSeul("Shoukie, tu peux chercher la balle", n)); assertTrue(!Appel.nomSeul("Et", n))
        for (p in listOf("Ouais.", "Et", "Ah d'accord")) { assertTrue(p, !Appel.pourLui(p, n, true)); assertTrue(p, Appel.pourLui(p, n, true, true)) }
        val d = Dernier(But("balle jaune", false), true)
        assertEquals("balle jaune", (Plans.lis("Oui, je suis au pays vas-y.", "", d)?.actions?.single() as But).objet)
        assertTrue((Plans.lis("Non, n'y vas pas, pas vas-y", "", d)?.actions?.none { it is But }) ?: true)
        assertEquals(Consigne.Ensemble(null), Jeu.ecoute("Oui, je suis au pays vas-y et jouer avec."))
    }

    @Test fun microDuRobot() {
        val s = java.net.ServerSocket(0); val sons = ShortArray(2000) { (it - 1000).toShort() }
        kotlin.concurrent.thread { s.accept().getOutputStream().let { o -> val b = ByteArray(4000) { i -> (sons[i / 2].toInt() shr (8 * (i % 2))).toByte() }; o.write(b, 0, 1001); o.flush(); Thread.sleep(100); o.write(b, 1001, 2999) }; Thread.sleep(3000) }
        val m = MicroRobot("localhost", s.localPort); val bloc = ShortArray(1600); assertTrue(m.attend())
        assertEquals(1600, m.lis(bloc)); assertEquals(sons.take(1600), bloc.toList()); assertEquals(400, m.lis(bloc)); assertEquals(sons.drop(1600), bloc.take(400)); assertEquals(0, m.lis(bloc)); assertTrue(!m.attend()); m.close(); s.close()
    }

    @Test fun souffle() {
        val s = Souffle(); val h = List(200) { s.avance(0.2, false, false); s.hauteur }
        assertTrue(h.zipWithNext().all { (a, b) -> kotlin.math.abs(a - b) < 0.2 }); assertTrue(h.max() in 0.4..0.55 && h.min() in -0.55..-0.4)
        val d = List(200) { s.avance(0.2, false, true); s.hauteur }
        assertTrue(d.zipWithNext().all { (a, b) -> kotlin.math.abs(a - b) < 0.25 }); assertTrue(d.takeLast(60).max() < 0 && d.min() > -1.4)
        s.pose(); assertEquals(0.0, s.hauteur, 0.0); assertEquals("focused", Souffle.yeux("somnole", 3000)); assertNull(Souffle.yeux("speaking", 0))
    }

    @Test fun jeu() {
        val j = Jeu(kotlin.random.Random(1))
        assertEquals("pot rouge" to "il semble vouloir faire la fête", j.lis("Je vois un pot rouge : il semble vouloir faire la fête !"))
        for ((q, o) in mapOf("Je vois une petite sphère jaune brillante au centre de la pièce." to "petite sphère jaune brillante", "Je vois un objet bleu vif à gauche, qui contraste." to "objet bleu vif",
            "« Je vois une chaise bleue : quatre pattes ! »" to "chaise bleue")) assertEquals(q, o, j.lis(q)?.first)
        for (q in listOf("rien", "Je vois un robot étranger avec des bras.", "Je vois une structure grise : elle danse !", "Je vois un objet gris : il danse", "Je vois Léo avec un chapeau.", "Je vois un homme avec des lunettes")) assertNull(q, j.lis(q))
        assertEquals("", j.raconte("Qu'est-ce que tu fais ?", 0))
        j.commence("vase rouge", "il brille", 1000)
        val g = j.gestes(); assertEquals(Jouer.TOUCHE, g[0]); assertTrue(g.size in 2..3); g.forEach { j.note(it) }
        assertTrue(j.lassant("grand récipient rouge")); assertTrue(!j.lassant("balle jaune")); j.visite = "balle jaune"; assertTrue(j.lassant("grand cercle jaune"))
        j.raconte("Pourquoi tu joues avec ça ?", 2000).let { assertTrue(it, "en train de jouer" in it && "vase rouge" in it && "il brille" in it && "touché de la patte" in it) }
        assertEquals("", j.raconte("Pourquoi le ciel est bleu ?", 2000)); assertEquals("", j.raconte("Qu'est-ce que tu fais ?", 700_000))
        assertTrue(Jeu.pareil("doudou bleu", "Le doudou")); assertTrue(!Jeu.pareil("petite balle", "petite chaise"))
        for ((q, k) in mapOf("Non, c'est interdit !" to Consigne.Interdit(null), "Ne touche pas au vase rouge." to Consigne.Interdit("vase rouge"), "Le vase, c'est interdit" to Consigne.Interdit("vase"),
            "Touche pas à ça !" to Consigne.Interdit(null), "Laisse le doudou tranquille" to Consigne.Interdit("doudou"), "C’est un objet interdit." to Consigne.Interdit(null), "Pas touche !" to Consigne.Interdit(null),
            "Tu peux toucher le vase maintenant" to Consigne.Permis("vase"), "Tu as le droit" to Consigne.Permis(null), "Ce n'est plus interdit" to Consigne.Permis(null),
            "On joue ensemble ?" to Consigne.Ensemble(null), "Joue avec la balle jaune" to Consigne.Ensemble("balle jaune"), "On joue avec le doudou ensemble ?" to Consigne.Ensemble("doudou"),
            "Tu veux jouer avec moi ?" to Consigne.Ensemble(null))) assertEquals(q, k, Jeu.ecoute(q))
        for (q in listOf("Pourquoi tu joues avec ce doudou ?", "Qu'est-ce que tu fais ?", "J'aime jouer aux échecs avec mon père le dimanche", "Avance vers la balle jaune")) assertNull(q, Jeu.ecoute(q))
        val f = java.io.File.createTempFile("memoire", ".json").apply { delete() }; val m = Memoire(f)
        m.interdis("vase rouge"); m.interdis("doudou"); m.note("chat : Moustache", "Mon chat s'appelle Moustache")
        assertEquals(listOf("vase rouge", "doudou"), m.interdits()); assertTrue("vase" !in m.demande("x")); assertTrue(m.permets("grand vase")); assertEquals(listOf("doudou"), Memoire(f).interdits()); f.delete()
        Curiosite().let { k -> val p = "Je vois une personne assise devant un écran."; assertTrue(!k.redit(p, 0)); k.salue(listOf(Vu("Camille", floatArrayOf(0f, 0f, 1f, 1f), FloatArray(128))), 0); assertTrue(k.redit(p, 1000)); assertTrue(!k.redit("Je vois un chat.", 1000)) }
        val c = Curiosite(); c.note("Je vois un chat. Il dort.", 1000); assertEquals("Il ronfle.", c.neuf("Je vois un chat. Il ronfle."))
    }
    @Test fun voir() {
        for (q in listOf("Qu'est-ce que tu vois ?", "Alors est-ce que tu me vois là ?", "Est-ce que tu vois quelque chose avec la caméra ?",
            "Est-ce que tu peux me décrire ?", "Regarde mon dessin", "Combien de doigts ?", "C'est quoi ça ?")) {
            assertNull(q, Plans.lis(q)); assertTrue(q, Ordres.veutVoir(q))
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

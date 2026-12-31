package fr.essai.brainpoche

import android.graphics.Bitmap
import android.graphics.Canvas
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.android.controller.ActivityController
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import org.robolectric.shadows.ShadowLooper
import java.io.File

/** Les écrans s'ouvrent, tournent et se ferment, sans bibliothèque native. Les images vont dans build/ecrans/, à regarder. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h914dp-port-420dpi")
class EcranTest {
    private lateinit var c: ActivityController<MainActivity>
    private val racine get() = c.get().window.decorView

    private fun ouvre(robot: String? = null) {
        val a = Robolectric.buildActivity(MainActivity::class.java)
        if (robot != null) a.get().getPreferences(0).edit().putString("robot", robot).commit()
        c = a.setup()
        laisse()
    }
    private fun laisse(ms: Long = 0) { if (ms > 0) Thread.sleep(ms); ShadowLooper.runUiThreadTasks() }
    private fun vues(v: View = racine): Sequence<View> = sequence { yield(v); if (v is ViewGroup) for (i in 0 until v.childCount) yieldAll(vues(v.getChildAt(i))) }
    private fun trouve(texte: String) = vues().filterIsInstance<TextView>().lastOrNull { it.text.toString() == texte && it.isShown }
    private fun touche(texte: String) { val v = trouve(texte); assertNotNull("pas de bouton « $texte »", v); v!!.performClick(); laisse() }
    private fun tourne(couche: Boolean) { RuntimeEnvironment.setQualifiers(if (couche) "+land" else "+port"); c.configurationChange(); laisse() }
    private fun image(nom: String) {
        laisse()
        val i = Bitmap.createBitmap(racine.width, racine.height, Bitmap.Config.ARGB_8888)
        racine.draw(Canvas(i))
        garde(nom, i)
        assertTrue(racine.width > 0)
    }
    private fun garde(nom: String, i: Bitmap) { File("build/ecrans").mkdirs(); File("build/ecrans/$nom.png").outputStream().use { i.compress(Bitmap.CompressFormat.PNG, 100, it) } }

    @Test fun premierLancement() {
        ouvre()
        image("debout"); touche("Options"); image("debout-options"); touche("Content"); touche("Fermer"); assertNull(trouve("Fermer"))
        tourne(true); image("couche"); touche("Options"); image("couche-options"); touche("Une seule"); touche("Fermer"); image("couche-une-manette")
        touche("Œil"); image("oeil-couche"); tourne(false); image("oeil-debout"); touche("✕")
        c.pause().stop().start().resume().pause().stop().destroy()
    }

    @Test fun credits() {
        ouvre(); touche("Options"); image("options"); for (n in listOf("Voix", "Caractère", "Effet hologramme")) assertNull(n, trouve(n)); assertNotNull(trouve("Manette"))
        touche(Credits.TITRE); image("credits"); assertEquals(2, vues().filterIsInstance<VueOeil>().count())
        touche("Voir la liste : Claude, Gemma, Kyutai, Kroko…"); assertNotNull(trouve(Credits.OUTILS[0])); image("credits-outils")
        touche("Instagram @fabien.bizot")
        assertEquals("https://www.instagram.com/fabien.bizot/", org.robolectric.Shadows.shadowOf(c.get()).nextStartedActivity.dataString)
        touche("Fermer"); assertEquals(1, vues().filterIsInstance<VueOeil>().count())
        tourne(true); touche("Options"); touche(Credits.TITRE); image("credits-couche")
        for (q in listOf("Qui t'a fabriqué ?", "Rocky, qui est-ce qui t'a créé ?", "Qui est ton créateur ?")) assertNotNull(q, Credits.reponse(q))
        for (q in listOf("Qui t'a fait mal ?", "Qui a construit la tour Eiffel ?", "Qui est là ?")) assertNull(q, Credits.reponse(q))
        c.pause().stop().destroy()
    }

    /** L'œil vu de face, de côté et d'en haut. */
    @Test fun hologramme() {
        ouvre()
        val v = vues().filterIsInstance<VueOeil>().first()
        val vus = listOf("face" to (0f to 0f), "gauche" to (-0.45f to 0f), "droite" to (0.45f to 0f), "haut" to (0f to 0.45f)).map { (n, o) ->
            Bitmap.createBitmap(360, 360, Bitmap.Config.ARGB_8888).also { v.peins(Canvas(it), 360f, 360f, OeilLibre().avance(0.03f, Mine("standby"), 0f), null, o.first, o.second); garde("holo-$n", it) } }
        for (i in vus.indices) for (j in 0 until i) assertTrue(!vus[i].sameAs(vus[j]))
        c.pause().stop().destroy()
    }

    /** Relié au simulateur étendu, s'il tourne à côté : SIMULATEUR=localhost. L'œil de l'app est celui de son écran rond, et les manettes le font marcher. */
    @Test fun relieAuSimulateur() {
        val ou = System.getenv("SIMULATEUR"); org.junit.Assume.assumeTrue(ou != null)
        ouvre(ou)
        val v = vues().filterIsInstance<VueOeil>().first()
        val robot = VueOeil::class.java.getDeclaredField("robot").apply { isAccessible = true }.get(v) as Robot
        repeat(40) { if (robot.oeil == null) laisse(200) }
        assertNotNull("le simulateur n'envoie pas son œil", robot.oeil)
        if (!robot.etat.debout) { touche("Se lever"); repeat(40) { if (!robot.etat.debout) laisse(200) }; laisse(2000) }
        assertTrue(robot.etat.debout); image("relie-debout"); tourne(true); laisse(300); image("relie-couche")
        touche("Options"); touche("Content"); laisse(1500); image("relie-content")
        assertTrue("l'œil du robot sourit aussi", robot.oeil!!.dessin!!.yeux.all { it.sourire > 0.9f })
        assertNotNull(vues().filterIsInstance<TextView>().firstOrNull { it.text == "Content" && it.isSelected })
        touche("Fermer"); laisse(1500); assertTrue(robot.oeil!!.dessin!!.yeux.all { it.sourire < 0.1f })
        // Tourner : l'œil du robot suit le virage, puis tout s'arrête
        val manettes = vues().filterIsInstance<Manette>().toList(); assertEquals(2, manettes.size); assertTrue(manettes.all { it.isEnabled })
        repeat(20) { robot.conduis(0f, 0f, 1f); laisse(100) }
        val vire = robot.oeil!!.dessin!!.yeux.map { it.x }.average(); image("relie-vire")
        assertTrue("l'œil suit le virage : $vire", vire < 110)
        robot.conduis(0f, 0f, 0f); laisse(1500)
        touche("Se coucher"); repeat(40) { if (robot.etat.debout) laisse(200) }; laisse(2500); assertFalse(robot.etat.debout); image("relie-dort")
        assertTrue("couché : deux fentes", robot.oeil!!.dessin!!.yeux.all { it.haut < 12 })
        c.pause().stop().destroy()
    }
}

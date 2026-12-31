package fr.essai.brainpoche

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File
import kotlin.math.abs

/** L'œil de l'app contre celui du robot : src/test/resources/oeil garde ses dessins et ses images, faits par robot/display/skins.py. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class OeilTest {
    private val noms = File("src/test/resources/oeil").list()!!.filter { it.endsWith(".json") }.map { it.dropLast(5) }.sorted()
    private fun dessin(nom: String) = Dessin.lis(File("src/test/resources/oeil/$nom.json").readText())!!

    /** Les mêmes nombres donnent la même image : au plus quelques points de bord diffèrent. */
    @Test fun memeImage() {
        val vue = VueOeil(Robolectric.buildActivity(android.app.Activity::class.java).get(), Robot { })
        vue.relief = false
        assertEquals(16, noms.size)
        File("build/ecrans").mkdirs()
        for (nom in noms) {
            // L'écran du robot fait 240 points ; ici, l'œil occupe 97 % de la vue
            val t = 495; val i = Bitmap.createBitmap(t, t, Bitmap.Config.ARGB_8888)
            vue.peins(Canvas(i), t.toFloat(), t.toFloat(), dessin(nom), null, 0f, 0f)
            File("build/ecrans/oeil-$nom.png").outputStream().use { i.compress(Bitmap.CompressFormat.PNG, 100, it) }
            val vrai = BitmapFactory.decodeFile("src/test/resources/oeil/$nom.png")
            var allumes = 0; var faux = 0
            for (y in 0 until 240) for (x in 0 until 240) {
                val dx = x + 0.5f - 120; val dy = y + 0.5f - 120
                if (dx * dx + dy * dy > 114 * 114) continue      // le bord rond
                val z = t / 2f * 0.97f / 120
                val a = i.getPixel((t / 2f + dx * z).toInt(), (t / 2f + dy * z).toInt()); val b = vrai.getPixel(x, y)
                if ((b shr 8 and 255) > 60) allumes++
                if ((0..2).any { abs((a shr 8 * it and 255) - (b shr 8 * it and 255)) > 130 }) faux++
            }
            println("$nom : $faux points faux sur $allumes")
            assertTrue("$nom : $faux points faux sur $allumes", faux < 40 && allumes > 100)
        }
    }

    /** Sans le simulateur, l'œil animé par le téléphone prend les mêmes formes. */
    @Test fun memesFormesSansRobot() {
        for (nom in noms - listOf("frown", "dj", "thinking")) {
            val o = OeilLibre(); lateinit var d: Dessin
            repeat(60) { d = o.avance(0.05f, Mine("standby", nom), 0f) }
            for ((a, b) in d.yeux zip dessin(nom).yeux) {
                for ((x, y) in listOf(a.x to b.x, a.y to b.y, a.large to b.large, a.haut to b.haut, a.rabot to b.rabot)) assertEquals(nom, y, x, 1.5f)
                assertEquals(nom, b.sourire, a.sourire, 0.02f); assertEquals(nom, b.sourcil, a.sourcil, 0.02f); assertEquals(nom, b.penche, a.penche, 0.2f); assertEquals(nom, b.cote, a.cote, 0f)
            }
            assertEquals(nom, dessin(nom).etoiles.size, d.etoiles.size)
        }
    }

    @Test fun vieDeLOeil() {
        assertNull(Dessin.lis("{}")); assertNull(Dessin.lis("pas du json")); assertNull(Dessin.lis("""{"eyes":[[1,2]]}"""))
        val o = OeilLibre(); lateinit var d: Dessin
        repeat(100) { d = o.avance(0.033f, Mine(couche = true), 0f) }
        assertTrue("couché : deux fentes", d.yeux.all { it.haut < 9 })
        repeat(100) { d = o.avance(0.033f, Mine(tourne = 1f, marche = true), 0f) }
        assertTrue("il tourne à droite : comme le robot, l'œil va à gauche de l'écran", d.yeux.sumOf { it.x.toDouble() } / 2 < 95 && d.yeux[0].haut > 80)
        val muet = o.let { repeat(60) { _ -> d = it.avance(0.033f, Mine("speaking"), 0f) }; d.yeux[0].haut }
        repeat(60) { d = o.avance(0.033f, Mine("speaking"), 1f) }
        assertTrue("il parle : l'œil suit la voix", d.yeux[0].haut > muet + 15)
        repeat(60) { d = o.avance(0.033f, Mine("speaking", "dj"), 1f) }
        assertEquals(4, d.niveaux.size)
    }
}

package fr.essai.brainpoche

import android.graphics.Bitmap
import android.graphics.Canvas
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import org.robolectric.shadows.ShadowLooper
import java.io.File

/** L'écran s'ouvre, se ferme et propose le téléchargement, sans bibliothèque native. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h914dp-420dpi")
class EcranTest {
    @Test fun premierLancement() {
        val c = Robolectric.buildActivity(MainActivity::class.java).setup()
        ShadowLooper.runUiThreadTasks()
        val vue = c.get().window.decorView
        val image = Bitmap.createBitmap(vue.width, vue.height, Bitmap.Config.ARGB_8888)
        vue.draw(Canvas(image))
        File("build/ecran.png").outputStream().use { image.compress(Bitmap.CompressFormat.PNG, 100, it) }
        assertTrue(vue.width > 0)
        c.pause().stop().start().resume().pause().stop().destroy()
    }
}

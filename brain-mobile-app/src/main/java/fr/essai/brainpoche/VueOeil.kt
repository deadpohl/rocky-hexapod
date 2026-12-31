package fr.essai.brainpoche

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RadialGradient
import android.graphics.RectF
import android.graphics.Shader
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.os.SystemClock
import android.view.Surface
import android.view.View
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sign
import kotlin.math.sin

/**
 * D'où regarde la personne, d'après l'inclinaison du téléphone. Elle est supposée rester en place : quand le téléphone tourne, son regard se
 * déplace devant la vitre. La position de repos suit doucement, pour que l'effet revienne au centre. Sans Android ici.
 */
class Inclinaison {
    var x = 0f; private set      // tangente de l'angle : positif si la personne est à droite, ou au-dessus
    var y = 0f; private set
    private val repos = FloatArray(3)
    private var connu = false

    /** r : du téléphone vers la pièce, 3 x 3. dt : secondes. */
    fun mesure(r: FloatArray, dt: Float) {
        // La normale à l'écran, dans la pièce : la troisième colonne
        val n = floatArrayOf(r[2], r[5], r[8])
        if (!connu) { n.copyInto(repos); connu = true }
        val k = 1 - exp(-dt / RETOUR_S)
        for (i in 0..2) repos[i] += (n[i] - repos[i]) * k
        val l = kotlin.math.sqrt(repos[0] * repos[0] + repos[1] * repos[1] + repos[2] * repos[2]).coerceAtLeast(1e-3f)
        // La direction de la personne, revue depuis le téléphone
        val vx = (r[0] * repos[0] + r[3] * repos[1] + r[6] * repos[2]) / l
        val vy = (r[1] * repos[0] + r[4] * repos[1] + r[7] * repos[2]) / l
        val vz = max(0.35f, (r[2] * repos[0] + r[5] * repos[1] + r[8] * repos[2]) / l)
        val d = 1 - exp(-dt / 0.05f)
        x += ((vx / vz).coerceIn(-MAX, MAX) - x) * d
        y += ((vy / vz).coerceIn(-MAX, MAX) - y) * d
    }

    fun repart() { connu = false; x = 0f; y = 0f }

    private companion object { const val RETOUR_S = 5f; const val MAX = 0.9f }
}

/**
 * L'œil rond de Rocky. Relié au simulateur, il montre exactement ce que montre l'écran du robot simulé ; sinon, le téléphone l'anime.
 * Il ne se redessine que s'il bouge : 30 images par seconde au plus.
 */
class VueOeil(contexte: Context, private val robot: Robot) : View(contexte), SensorEventListener {
    /** L'effet hologramme : 0 éteint, 1 normal, 2 fort. */
    var relief = 1; set(v) { field = v; capteur(); invalidate() }

    private val libre = OeilLibre()
    private val redessine: () -> Unit = { postInvalidateOnAnimation() }
    private val incline = Inclinaison()
    private val capteurs = contexte.getSystemService(SensorManager::class.java)
    private var ecoute = false
    private val rotation = FloatArray(9)
    private var dernierCapteur = 0L
    private var avant = 0L
    private var image: Bitmap? = null
    private var imageDe: ByteArray? = null

    private val plein = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
    private val trait = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
    private val chemin = Path()
    private val coupe = Path()
    private val rond = Path()

    private fun capteur() {
        val voulu = relief > 0 && isAttachedToWindow && windowVisibility == VISIBLE
        if (voulu == ecoute) return
        ecoute = voulu
        if (voulu) capteurs?.getDefaultSensor(Sensor.TYPE_GAME_ROTATION_VECTOR)?.let { capteurs.registerListener(this, it, 33_000) }
        else { capteurs?.unregisterListener(this); incline.repart() }
    }
    override fun onAttachedToWindow() { super.onAttachedToWindow(); robot.oeilChange += redessine; capteur() }
    override fun onDetachedFromWindow() { robot.oeilChange -= redessine; capteurs?.unregisterListener(this); ecoute = false; super.onDetachedFromWindow() }
    override fun onWindowVisibilityChanged(v: Int) { super.onWindowVisibilityChanged(v); capteur(); if (v == VISIBLE) { avant = 0; invalidate() } }
    override fun onAccuracyChanged(s: Sensor?, precision: Int) {}

    override fun onSensorChanged(e: SensorEvent) {
        SensorManager.getRotationMatrixFromVector(rotation, e.values)
        val dt = if (dernierCapteur == 0L) 0.03f else ((e.timestamp - dernierCapteur) / 1e9f).coerceIn(0f, 0.2f)
        dernierCapteur = e.timestamp
        val x = incline.x; val y = incline.y
        incline.mesure(rotation, dt)
        if (abs(incline.x - x) + abs(incline.y - y) > 0.002f) postInvalidateOnAnimation()
    }

    /** L'inclinaison, dans le sens où l'écran est tenu. */
    private fun oeilDeLaPersonne(): Pair<Float, Float> = when (display?.rotation) {
        Surface.ROTATION_90 -> -incline.y to incline.x
        Surface.ROTATION_180 -> -incline.x to -incline.y
        Surface.ROTATION_270 -> incline.y to -incline.x
        else -> incline.x to incline.y
    }

    override fun onDraw(c: Canvas) {
        val la = SystemClock.uptimeMillis()
        val dt = if (avant == 0L) 0.033f else ((la - avant) / 1000f).coerceAtMost(0.1f)
        avant = la
        val (ox, oy) = if (relief > 0) oeilDeLaPersonne() else 0f to 0f
        val suivi = robot.oeil
        if (suivi != null) {
            peins(c, width.toFloat(), height.toFloat(), suivi.dessin, suivi.image, ox, oy)
            // Chaque nouveau dessin fait redessiner ; ceci ne sert qu'à voir que le lien s'est tu
            return postInvalidateDelayed(1000)
        }
        val m = robot.mine()
        peins(c, width.toFloat(), height.toFloat(), libre.avance(dt, m, robot.niveau()), null, ox, oy)
        postInvalidateDelayed(if (m.couche) 200 else if (libre.vivant || m.etat == "speaking") 33 else 100)
    }

    /** versX, versY : d'où regarde la personne (à droite, en haut). Ce qui est derrière la vitre glisse vers elle. */
    fun peins(c: Canvas, l: Float, h: Float, d: Dessin?, jpeg: ByteArray?, versX: Float, versY: Float) {
        c.drawColor(Color.BLACK)
        if (l <= 0 || h <= 0) return
        val r = min(l, h) / 2 * 0.97f
        val fond = r * if (relief == 2) 0.42f else 0.22f
        val dx = versX * fond; val dy = -versY * fond
        c.save()
        c.translate(l / 2, h / 2)
        rond.rewind(); rond.addCircle(0f, 0f, r, Path.Direction.CW)
        // Le tube au fond duquel est l'écran : ses parois s'éclairent à peine, du côté qu'on découvre
        if (relief > 0) {
            c.save(); c.clipPath(rond)
            plein.shader = RadialGradient(dx, dy, r * 1.35f, intArrayOf(0xFF000000.toInt(), 0xFF000000.toInt(), 0xFF2A2F38.toInt()), floatArrayOf(0f, 0.62f, 1f), Shader.TileMode.CLAMP)
            c.drawCircle(0f, 0f, r, plein)
            plein.shader = null
            c.restore()
        }
        c.save()
        c.clipPath(rond)
        val s = r / 120
        val couches = if (relief > 0 && jpeg == null) COUCHES else 1
        for (n in 0 until couches) {
            // De l'arrière vers l'avant : une matière lumineuse un peu épaisse
            val rang = if (couches == 1) 1f else n / (couches - 1f)
            val prof = 1f + (1 - rang) * 0.35f
            c.save()
            c.translate(dx * prof, dy * prof)
            c.scale(s, s)
            c.translate(-120f, -120f)
            if (jpeg != null) photo(jpeg)?.let { c.drawBitmap(it, null, RectF(0f, 0f, 240f, 240f), plein) }
            else if (d != null) yeux(c, d, rang)
            c.restore()
        }
        c.restore()
        trait.strokeWidth = max(2f, r * 0.018f)
        trait.color = 0xFF343A45.toInt()
        c.drawCircle(0f, 0f, r - trait.strokeWidth / 2, trait)
        c.restore()
    }

    private fun photo(jpeg: ByteArray): Bitmap? {
        if (jpeg !== imageDe) { image = BitmapFactory.decodeByteArray(jpeg, 0, jpeg.size); imageDe = jpeg }
        return image
    }

    private fun yeux(c: Canvas, d: Dessin, rang: Float) {
        val devant = rang == 1f
        for (o in d.yeux) {
            c.save()
            c.translate(o.x, o.y)
            c.rotate(o.penche)
            contour(o)
            plein.color = if (devant) teinte(d.couleur, 1f, 1 - d.force) else teinte(d.couleur, 0.25f + 0.25f * rang, 0.5f)
            c.drawPath(chemin, plein)
            c.restore()
            if (devant && d.force > 0 && d.niveaux.isNotEmpty()) barres(c, o, d)
        }
        plein.color = if (devant) d.couleur else teinte(d.couleur, 0.3f, 0.5f)
        for ((x, y, taille) in d.etoiles) if (taille >= 1) { etoile(x, y, taille * 0.92f); c.drawPath(chemin, plein) }
    }

    /** Un rectangle arrondi, raboté en haut, creusé en bas par le sourire, coupé en biais par le sourcil. */
    private fun contour(o: Forme) {
        val l = o.large; val h = o.haut; val r = min(o.rayon, min(l, h) / 2)
        chemin.rewind()
        chemin.addRoundRect(-l / 2, -h / 2, l / 2, h / 2, r, r, Path.Direction.CW)
        val haut = -h / 2 + o.rabot
        if (o.rabot > 0.5f) { coupe.rewind(); coupe.addRect(-l, haut, l, h, Path.Direction.CW); chemin.op(coupe, Path.Op.INTERSECT) }
        if (o.sourire > 0.01f) {
            val gros = l * 0.95f; val y = h / 2 + gros * 0.55f - o.sourire * h * 0.42f
            coupe.rewind(); coupe.addOval(-gros, y - gros * 0.8f, gros, y + gros * 0.8f, Path.Direction.CW)
            chemin.op(coupe, Path.Op.DIFFERENCE)
        }
        if (abs(o.sourcil) > 0.01f) {
            val dedans = haut + max(o.sourcil, 0f) * 0.42f * h; val dehors = haut + max(-o.sourcil, 0f) * 0.42f * h
            val x = o.cote * l; val pente = dedans - dehors          // prolongé de part et d'autre : de -l à l
            coupe.rewind(); coupe.moveTo(-x, dehors - pente / 2); coupe.lineTo(x, dedans + pente / 2); coupe.lineTo(x, 2 * h); coupe.lineTo(-x, 2 * h); coupe.close()
            chemin.op(coupe, Path.Op.INTERSECT)
        }
    }

    private fun barres(c: Canvas, o: Forme, d: Dessin) {
        val n = d.niveaux.size; val pas = o.large / n; val bas = o.y + o.haut / 2
        c.save()
        c.translate(o.x, o.y); c.rotate(o.penche); contour(o); c.clipPath(chemin); c.rotate(-o.penche); c.translate(-o.x, -o.y)
        plein.color = Color.WHITE
        plein.shader = LinearGradient(0f, bas, 0f, bas - o.haut, VERT_A_ROUGE, floatArrayOf(0f, 0.55f, 0.9f), Shader.TileMode.CLAMP)
        for (i in 0 until n) {
            val b = if (o.cote > 0) n - 1 - i else i        // les graves du côté du nez
            val g = o.x - o.large / 2 + i * pas + 1.5f; val dr = g + pas - 3
            plein.alpha = (255 * 0.12f * d.force).toInt(); c.drawRect(g, o.y - o.haut / 2, dr, bas, plein)
            plein.alpha = (255 * d.force).toInt(); c.drawRect(g, bas - d.niveaux[b] * o.haut, dr, bas, plein)
            val pic = bas - d.pics.getOrElse(b) { 0f } * o.haut - 2; c.drawRect(g, pic - 1.1f, dr, pic + 1.1f, plein)
        }
        plein.shader = null
        plein.alpha = 255
        c.restore()
    }

    private fun etoile(x: Float, y: Float, taille: Float) {
        chemin.rewind()
        for (i in 0..48) {
            val a = i * 2 * PI / 48; val cs = cos(a).toFloat(); val sn = sin(a).toFloat()
            val px = x + taille * sign(cs) * abs(cs * cs * cs); val py = y + taille * sign(sn) * abs(sn * sn * sn)
            if (i == 0) chemin.moveTo(px, py) else chemin.lineTo(px, py)
        }
        chemin.close()
    }

    private fun teinte(c: Int, clair: Float, a: Float) =
        Color.argb((255 * a).toInt().coerceIn(0, 255), (Color.red(c) * clair).toInt(), (Color.green(c) * clair).toInt(), (Color.blue(c) * clair).toInt())

    private companion object {
        const val COUCHES = 5
        val VERT_A_ROUGE = intArrayOf(0xFF28E65A.toInt(), 0xFFEBE132.toInt(), 0xFFFF3223.toInt())
    }
}

package fr.essai.brainpoche

import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.view.HapticFeedbackConstants
import android.view.MotionEvent
import android.view.View
import kotlin.math.abs
import kotlin.math.hypot
import kotlin.math.min

/**
 * Une manette ronde. bouge reçoit (droite, haut), de -1 à 1, dix fois par seconde tant que le doigt est posé, puis une fois (0, 0).
 */
class Manette(contexte: Context, private val nom: String, private val bouge: (Float, Float) -> Unit) : View(contexte) {
    private var x = 0f
    private var y = 0f
    private var tenue = false
    private val pinceau = Paint(Paint.ANTI_ALIAS_FLAG)
    private val d = resources.displayMetrics.density

    private val rythme = object : Runnable {
        override fun run() { if (tenue) { bouge(x, y); postDelayed(this, 100) } }
    }

    init { contentDescription = nom }

    override fun setEnabled(actif: Boolean) { super.setEnabled(actif); alpha = if (actif) 1f else 0.35f }

    override fun onTouchEvent(e: MotionEvent): Boolean {
        if (!isEnabled) return false
        when (e.actionMasked) {
            MotionEvent.ACTION_DOWN -> { parent?.requestDisallowInterceptTouchEvent(true); performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY); tenue = true; place(e); removeCallbacks(rythme); post(rythme) }
            MotionEvent.ACTION_MOVE -> place(e)
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> lache()
        }
        return true
    }

    private fun place(e: MotionEvent) {
        val course = min(width, height) / 2f * COURSE
        var a = (e.x - width / 2f) / course
        var b = -(e.y - height / 2f) / course
        val r = hypot(a, b)
        if (r > 1) { a /= r; b /= r }
        x = zone(a); y = zone(b)
        invalidate()
    }

    /** Un petit creux au centre : on roule droit sans viser parfaitement. */
    private fun zone(v: Float) = if (abs(v) < CREUX) 0f else (abs(v) - CREUX) / (1 - CREUX) * if (v < 0) -1 else 1

    private fun lache() {
        if (!tenue) return
        tenue = false
        removeCallbacks(rythme)
        x = 0f; y = 0f
        bouge(0f, 0f)
        invalidate()
    }

    override fun onDetachedFromWindow() { lache(); super.onDetachedFromWindow() }

    override fun onDraw(c: Canvas) {
        val r = min(width, height) / 2f
        val cx = width / 2f; val cy = height / 2f
        pinceau.style = Paint.Style.FILL
        pinceau.color = 0xB3262B34.toInt()
        c.drawCircle(cx, cy, r - d, pinceau)
        pinceau.style = Paint.Style.STROKE
        pinceau.strokeWidth = d
        pinceau.color = Style.TRAIT
        c.drawCircle(cx, cy, r - d, pinceau)
        pinceau.style = Paint.Style.FILL
        pinceau.color = if (tenue) Style.ACCENT else 0xFF566070.toInt()
        c.drawCircle(cx + x * r * COURSE, cy - y * r * COURSE, r * 0.38f, pinceau)
        pinceau.color = Style.DOUX
        pinceau.textSize = 11 * resources.displayMetrics.scaledDensity
        pinceau.textAlign = Paint.Align.CENTER
        if (!tenue) c.drawText(nom, cx, cy + r * 0.84f, pinceau)
    }

    private companion object { const val COURSE = 0.6f; const val CREUX = 0.08f }
}

// Les formes et les réglages de l'œil reprennent ceux du robot (robot/display/skins.py et behaviors.py), pour montrer exactement le même.
// Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
package fr.essai.brainpoche

import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin
import kotlin.random.Random

/** Un œil, en points de l'écran rond de 240 : sa place, sa taille, et ce qui le déforme. cote : 1 si le centre de l'écran est à sa droite. */
data class Forme(val x: Float, val y: Float, val large: Float, val haut: Float, val rayon: Float, val sourire: Float = 0f, val rabot: Float = 0f,
    val sourcil: Float = 0f, val cote: Float = 1f, val penche: Float = 0f)

/** Tout ce qui est dessiné à un instant. etoiles : x, y, taille. barres : la force de l'égaliseur, puis les niveaux et les pics. */
class Dessin(val yeux: List<Forme>, val etoiles: List<FloatArray> = emptyList(), val couleur: Int = BLANC, val force: Float = 0f, val niveaux: FloatArray = FloatArray(0), val pics: FloatArray = FloatArray(0)) {
    companion object {
        const val BLANC = 0xFFF4F4F0.toInt()

        /** Ce que le simulateur envoie sur /sim/eye ; null si ce n'est pas un dessin (« {} » : rien n'a bougé). */
        fun lis(texte: String): Dessin? = runCatching {
            val j = JSONObject(texte)
            fun nombres(a: JSONArray) = FloatArray(a.length()) { a.getDouble(it).toFloat() }
            fun listes(nom: String) = j.optJSONArray(nom)?.let { a -> (0 until a.length()).map { nombres(a.getJSONArray(it)) } }.orEmpty()
            val yeux = listes("eyes").map { Forme(it[0], it[1], it[2], it[3], it[4], it[5], it[6], it[7], it[8], it[9]) }
            if (yeux.isEmpty()) return null
            val c = j.optJSONArray("color")?.let { nombres(it) }
            val e = j.optJSONArray("eq")
            Dessin(yeux, listes("stars"), if (c == null) BLANC else (0xFF shl 24) or (c[0].toInt() shl 16) or (c[1].toInt() shl 8) or c[2].toInt(),
                e?.getDouble(0)?.toFloat() ?: 0f, e?.let { nombres(it.getJSONArray(1)) } ?: FloatArray(0), e?.let { nombres(it.getJSONArray(2)) } ?: FloatArray(0))
        }.getOrNull()
    }
}

/**
 * Ce que l'œil doit montrer. etat : listening, thinking, speaking ou standby ; null : sa vie normale. expr : une expression de la liste du
 * robot. tourne : le stick de rotation, l'œil suit le virage. couche : le robot est couché, il ferme les yeux.
 */
data class Mine(val etat: String? = null, val expr: String? = null, val bas: Boolean = false, val tourne: Float = 0f, val marche: Boolean = false, val couche: Boolean = false)

/**
 * L'œil animé par le téléphone, quand personne ne lui dit ce que montre celui du robot : sans robot, ou avec un vrai robot, qui n'envoie
 * pas son œil. Mêmes formes, mêmes vitesses ; seuls les coups d'œil au hasard ne tombent pas au même moment. Sans Android ici.
 */
class OeilLibre {
    private val forme = NEUTRE.toMutableMap()
    private var temps = 0.0
    private var gx = 0f; private var gy = 0f          // où il va regarder
    private var cx = 0f; private var cy = 0f          // où il regarde
    private var prochain = 0.0
    private var paupiere = 1f
    private var voix = 0f
    private var surprisA = -1.0
    private var pics = FloatArray(BARRES)

    /** Vrai si l'œil bouge encore : sinon, on peut le redessiner moins souvent. */
    var vivant = true; private set

    fun avance(dt: Float, m: Mine, niveau: Float): Dessin {
        temps += dt
        val avant = cx to cy
        regarde(m)
        // Le robot dessine 20 images par seconde, avec une part fixe par image : ramenée ici au temps écoulé
        val vitesse = if (m.couche) 0.05f else if (m.marche || abs(m.tourne) > 0.15f) 0.16f else if (m.etat == "thinking") 0.06f else if (m.etat != null) 0.2f else 0.55f
        val part = 1 - exp(20 * dt * kotlin.math.ln(1 - vitesse))
        cx += (gx - cx) * part; cy += (gy - cy) * part
        val fente = 0.05f + 0.03f * (0.5f + 0.5f * sin(temps * 2 * PI / 5).toFloat())
        val ouvre = if (m.couche) fente else 1f
        paupiere += (ouvre - paupiere).coerceIn(-dt / 1.6f, dt / 0.6f)
        voix += (niveau - voix) * if (niveau > voix) 0.6f else 0.2f

        val k = 1 - exp(-dt / 0.12f); val vite = 1 - exp(-dt / 0.03f)
        var ecart = 0f
        for ((nom, v) in cibles(m)) { val d = v - forme.getValue(nom); ecart = max(ecart, abs(d)); forme[nom] = forme.getValue(nom) + d * if (nom.startsWith("open")) vite else k }
        fun f(nom: String) = forme.getValue(nom)
        vivant = ecart > 0.01f || abs(cx - avant.first) + abs(cy - avant.second) > 0.002f || abs(paupiere - ouvre) > 0.01f || voix > 0.02f || f("sparkle") > 0.05f || f("eq") > 0.05f || f("sweep") > 0.05f

        val large = LARGE * f("sx"); val haut = max(4f, HAUT * f("sy") * max(0.05f, paupiere))
        val x = 120 + (cx + f("look_x") + f("sweep") * 0.75f * sin(temps * 2.4).toFloat()).coerceIn(-1.2f, 1.2f) * 34
        val y = 120 + (cy + f("look_y")).coerceIn(-1.2f, 1.2f) * 26
        val a = Math.toRadians(f("tilt").toDouble()); val ca = cos(a).toFloat(); val sa = sin(a).toFloat()
        val yeux = listOf("l" to 1f, "r" to -1f).map { (o, cote) ->
            val ecartement = -cote * (ENTRE / 2 + LARGE / 2)
            val h = max(4f, haut * f("scale_$o") * max(0.04f, f("open_$o")))
            val plisse = if ((cx > 0) == (o == "r")) f("squint") else 0f
            val dy = f("dy_$o")
            Forme(x + ecartement * ca - dy * sa, y + ecartement * sa + dy * ca, large * f("scale_$o"), h, 18 * f("round"), f("cut"), h * max(f("lid_top"), plisse), f("brow") + f("brow_$o"), cote, f("tilt"))
        }
        val brille = if (f("sparkle") > 0.05f) f("sparkle") * (0.65f + 0.35f * sin(temps * 7).toFloat()) else 0f
        val etoiles = if (brille > 0) yeux.map { floatArrayOf(it.x - it.cote * it.large * 0.66f, it.y - it.haut * 0.56f, 16 * brille) } else emptyList()
        val force = min(1f, f("eq"))
        val niveaux = if (force > 0.05f) FloatArray(BARRES) { barre(it) } else FloatArray(0)
        pics = if (niveaux.isEmpty()) FloatArray(BARRES) else FloatArray(BARRES) { max(niveaux[it], pics[it] - 0.9f * dt) }
        return Dessin(yeux, etoiles, Dessin.BLANC, if (niveaux.isEmpty()) 0f else force, niveaux, pics)
    }

    private fun regarde(m: Mine) {
        val t = temps
        when {
            m.couche -> { gx = 0f; gy = 0.9f }
            abs(m.tourne) > 0.15f -> { gx = -m.tourne; gy = 0f }
            m.marche -> { gx = 0.18f * sin(t * 0.35).toFloat(); gy = 0.10f * sin(t * 0.23 + 1.7).toFloat() }
            m.bas -> { gx = 0f; gy = 0.45f }
            m.etat == "thinking" -> { gx = 0.45f; gy = -0.45f }
            m.etat != null -> { gx = 0.05f * sin(t * 0.6).toFloat(); gy = 0.035f * sin(t * 0.45 + 1.3).toFloat() }
            t >= prochain -> {
                gx = (Random.nextFloat() * 1.8f - 0.9f) * 0.5f; gy = (Random.nextFloat() * 1.6f - 0.8f) * 0.5f
                prochain = t + 1.5 + Random.nextDouble() * 2.5
            }
        }
    }

    private fun cibles(m: Mine): Map<String, Float> {
        val s = NEUTRE.toMutableMap()
        if (m.couche) return s
        when (m.etat) {
            "speaking" -> s["sy"] = 0.82f + 0.3f * voix.coerceIn(0f, 1f)
            "listening" -> { s["sx"] = 1.07f; s["sy"] = 1.07f }
            "thinking" -> s["squint"] = 0.35f
        }
        EXPRESSIONS[m.expr]?.let { s.putAll(it) }
        if (m.expr == "surprised") {
            if (surprisA < 0) surprisA = temps
            val k = exp(-(temps - surprisA) / 1.2).toFloat()
            s["sx"] = 1.05f + 0.25f * k; s["sy"] = 1.08f + 0.35f * k
        } else surprisA = -1.0
        return s
    }

    /** L'égaliseur, pendant la musique : 120 battements par minute, les graves du côté du nez. */
    private fun barre(b: Int): Float {
        val x = temps / 0.5; val n = floor(x).toLong(); val p = (x - floor(x)).toFloat()
        fun hasard(k: Long) = ((k * 2654435761L + b * 40503) and 0xFFFF) / 65535f
        val chute = floatArrayOf(2.6f, 3.4f, 4.5f, 6.5f)[b]; val sol = floatArrayOf(0.22f, 0.18f, 0.14f, 0.12f)[b]
        var coup = if (b == BARRES - 1) (0.5f + 0.5f * hasard(2 * n + if (p >= 0.5f) 1 else 0)) * exp(-(p * 2 % 1) * chute) else (0.55f + 0.45f * hasard(n)) * exp(-p * chute)
        if (b == BARRES - 2 && p >= 0.5f) coup = max(coup, 0.6f * hasard(2 * n + 1) * exp(-(p - 0.5f) * chute))
        return (sol + (1 - sol) * coup + 0.05f * sin(temps * (5 + 3.1 * b) + b).toFloat()).coerceIn(0f, 1f)
    }

    companion object {
        const val BARRES = 4
        private const val LARGE = 52f
        private const val HAUT = 84f
        private const val ENTRE = 40f
        private val NEUTRE = mapOf("sx" to 1f, "sy" to 1f, "scale_l" to 1f, "scale_r" to 1f, "dy_l" to 0f, "dy_r" to 0f, "open_l" to 1f, "open_r" to 1f, "cut" to 0f, "brow" to 0f,
            "brow_l" to 0f, "brow_r" to 0f, "lid_top" to 0f, "squint" to 0f, "sparkle" to 0f, "round" to 1f, "tilt" to 0f, "look_x" to 0f, "look_y" to 0f, "sweep" to 0f, "eq" to 0f)

        /** Les expressions du robot (commande rocky_face) : chacune ne change que quelques valeurs. */
        private val EXPRESSIONS = mapOf(
            "happy" to mapOf("cut" to 1f, "sy" to 0.95f),
            "curious" to mapOf("sx" to 1.08f, "sy" to 1.12f, "tilt" to -8f, "look_y" to -0.2f),
            "amazed" to mapOf("sx" to 1.15f, "sy" to 1.15f, "sparkle" to 1f),
            "focused" to mapOf("sy" to 0.55f, "sx" to 1.05f),
            "searching" to mapOf("sy" to 0.55f, "sx" to 1.05f, "sweep" to 1f),
            "puzzled" to mapOf("dy_l" to -10f, "dy_r" to 8f, "scale_r" to 0.9f),
            "sad" to mapOf("brow" to -0.8f, "sy" to 0.92f, "look_y" to 0.3f),
            "impatient" to mapOf("lid_top" to 0.45f, "look_x" to 0.55f, "look_y" to -0.6f),
            "wink" to mapOf("open_r" to 0.06f),
            "wary" to mapOf("brow_r" to 1f, "scale_r" to 0.92f, "look_x" to 0.3f),
            "tender" to mapOf("tilt" to 12f, "cut" to 0.4f, "sx" to 0.94f, "sy" to 0.94f),
            "closed" to mapOf("open_l" to 0.06f, "open_r" to 0.06f),
            "dj" to mapOf("eq" to 1f, "sx" to 1.12f, "sy" to 1.05f, "round" to 0.45f))

        /** Celles qu'on peut essayer dans les options, avec leur nom à l'écran. */
        val NOMS = listOf("happy" to "Content", "surprised" to "Surpris", "curious" to "Curieux", "amazed" to "Émerveillé", "focused" to "Concentré", "searching" to "Il cherche", "puzzled" to "Perplexe",
            "sad" to "Triste", "impatient" to "Impatient", "wink" to "Clin d'œil", "wary" to "Méfiant", "tender" to "Tendre", "closed" to "Yeux fermés", "dj" to "Musique")
    }
}

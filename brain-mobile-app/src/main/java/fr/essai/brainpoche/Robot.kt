package fr.essai.brainpoche

import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.io.InputStream
import java.net.Inet4Address
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.net.Socket
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledFuture
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import kotlin.math.abs

/** Où est le robot : « 192.168.1.20 », avec ou sans port (8000 par défaut). */
data class Adresse(val hote: String, val port: Int = 8000) {
    override fun toString() = if (port == 8000) hote else "$hote:$port"

    companion object {
        private val FORME = Regex("^(?:(?:ws|http)s?://)?([A-Za-z0-9.-]+)(?::(\\d{1,5}))?(?:/.*)?$")
        fun lis(texte: String): Adresse? {
            val (hote, port) = FORME.find(texte.trim())?.destructured ?: return null
            val p = if (port.isEmpty()) 8000 else port.toInt()
            return if (p in 1..65535) Adresse(hote, p) else null
        }
    }
}

/**
 * Le lien avec le robot ou le simulateur étendu, selon docs/protocol.md. Sans Android ici, pour pouvoir
 * l'essayer sur un ordinateur. Le robot n'obéit à un cerveau que si on lui a donné la main (manette ou simulateur).
 * change() est appelé, depuis n'importe quel fil, quand un état affiché a changé.
 */
class Robot(private val change: () -> Unit) {
    data class Etat(val relie: Boolean = false, val autonome: Boolean = false, val debout: Boolean = false, val arme: Boolean = true, val telemetre: Boolean = false)

    @Volatile var etat = Etat()
        private set
    @Volatile var adresse: Adresse? = null
        private set

    private val client = OkHttpClient.Builder().connectTimeout(3, TimeUnit.SECONDS).readTimeout(0, TimeUnit.SECONDS).build()
    private val camera = client.newBuilder().callTimeout(4, TimeUnit.SECONDS).build()
    private val rythme = Executors.newSingleThreadScheduledExecutor { Thread(it, "robot").apply { isDaemon = true } }
    private val gestes = Executors.newSingleThreadExecutor { Thread(it, "gestes").apply { isDaemon = true } }
    @Volatile private var prise: WebSocket? = null
    private val enCours = AtomicInteger()
    @Volatile private var geste = 0            // change à chaque nouvel ordre : l'ancien s'arrête
    @Volatile private var marche = false       // lu dans la télémétrie, seulement pendant qu'un geste attend
    @Volatile private var attendImmobile = false
    @Volatile private var dernierSigne = 0L
    @Volatile private var distance: Double? = null
    @Volatile private var signes = 0
    @Volatile private var humeur: String? = null
    /** Le regard du moment (« tender », « happy »...), jusqu'à la fin de la réponse. */
    @Volatile var expression: String? = null
    @Volatile private var niveau: () -> Float = { 0f }
    private var arrets = -1
    @Volatile private var calmeA = 0L          // quand le corps sera revenu à sa pose neutre, d'après nos ordres
    @Volatile var nezLeve = false
        private set
    private val souffle = Souffle()
    @Volatile private var plat = false         // vrai pendant un geste qui demande un corps immobile
    @Volatile private var enMarche = false
    private var corps = Triple(0.0, 0.0, 0.0)
    private var poumons: ScheduledFuture<*>? = null
    private var battement: ScheduledFuture<*>? = null
    private var visage: ScheduledFuture<*>? = null
    @Volatile private var vire = 0f            // le stick de rotation du moment, que l'œil suit
    private var essais = 0

    // ------------------------------------------------------------ le lien

    @Synchronized fun relie(a: Adresse) {
        if (adresse == a && battement != null) return
        debranche()
        adresse = a
        essais = 0
        ouvre(a)
        battement = rythme.scheduleWithFixedDelay({ runCatching { bat() } }, BATTEMENT_MS, BATTEMENT_MS, TimeUnit.MILLISECONDS)
        poumons = rythme.scheduleWithFixedDelay({ runCatching { respire() } }, SOUFFLE_MS, SOUFFLE_MS, TimeUnit.MILLISECONDS)
    }

    @Synchronized fun debranche() {
        geste++
        battement?.cancel(false); battement = null
        poumons?.cancel(false); poumons = null
        synchronized(souffle) { souffle.pose(); corps = Triple(0.0, 0.0, 0.0) }
        visage?.cancel(false); visage = null
        prise?.let {
            if (etat.relie) { freine(it); it.send("""{"cmd":"rocky_face","state":"standby"}""") }
            it.close(1000, null)
        }
        prise = null
        fermeOeil()
        adresse = null
        montre(Etat())
    }

    /** Pour de bon : l'objet ne sert plus ensuite. */
    fun ferme() {
        debranche()
        rythme.shutdownNow()
        gestes.shutdownNow()
        client.dispatcher.executorService.shutdown()
    }

    private fun ouvre(a: Adresse) {
        dernierSigne = maintenant()
        arrets = -1
        nezLeve = false
        prise = client.newWebSocket(Request.Builder().url("http://${a.hote}:${a.port}/ws").build(), Ecoute())
    }

    private inner class Ecoute : WebSocketListener() {
        override fun onOpen(webSocket: WebSocket, response: Response) {
            if (webSocket === prise) bats(webSocket) else webSocket.cancel()
        }
        override fun onMessage(webSocket: WebSocket, text: String) {
            if (webSocket !== prise) return
            // La télémétrie arrive dix fois par seconde : on ne la lit que si un geste en a besoin
            val vie = text.contains("\"heartbeat\"")
            if (!vie && !attendImmobile) return
            val j = runCatching { JSONObject(text) }.getOrNull() ?: return
            if (!vie) { marche = j.optBoolean("walking"); return }
            dernierSigne = maintenant()
            essais = 0
            if (!etat.relie) ouvreOeil()
            val n = j.optInt("halt_seq")
            if (arrets != -1 && n != arrets) geste++   // STOP à la manette
            arrets = n
            distance = if (!j.optBoolean("tof_ok")) null else if (j.optBoolean("obstacle")) minOf(j.optDouble("tof_mm", 250.0), 250.0) / 1000 else j.optDouble("tof_mm", 9000.0) / 1000
            signes++
            montre(Etat(true, j.optBoolean("autonomous"), j.optBoolean("standing"), j.optBoolean("armed", true), distance != null))
        }
        override fun onClosing(webSocket: WebSocket, code: Int, reason: String) { webSocket.close(1000, null); perdu(webSocket) }
        override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) = perdu(webSocket)
    }

    private fun perdu(p: WebSocket) {
        if (p !== prise) return
        prise = null
        fermeOeil()
        geste++
        montre(Etat())
    }

    private fun montre(e: Etat) { if (e != etat) { etat = e; change() } }

    /** Chaque seconde : un signe de vie, ou une nouvelle tentative, de plus en plus espacée. */
    @Synchronized private fun bat() {
        val a = adresse ?: return
        val p = prise
        if (vu != null && oeil == null) { vu = null; ouvreOeil() }     // ce lien-là s'est tu : on le rouvre
        val silence = maintenant() - dernierSigne
        if (p == null) {
            if (silence > minOf(20_000L, 2000L * (essais + 1))) { essais++; ouvre(a) }
        } else if (silence > SILENCE_MS) {
            p.cancel()
            perdu(p)
        } else bats(p)
    }

    private fun bats(p: WebSocket) { p.send("""{"cmd":"rocky_heartbeat","id":1}""") }

    private fun envoie(cmd: String, vararg champs: Pair<String, Any>): Boolean {
        val j = JSONObject().put("cmd", cmd)
        champs.forEach { (n, v) -> j.put(n, v) }
        return prise?.send(j.toString()) ?: false
    }

    // ------------------------------------------------------------ les manettes de l'écran

    /** Conduit par la personne, comme avec la manette du robot : sans lui avoir donné la main. De -1 à 1, à répéter ; tout à zéro l'arrête. */
    fun conduis(cote: Float, avant: Float, tourne: Float) {
        if (!enMarche) { geste++; if (nezLeve) pose() }
        vire = tourne
        enMarche = cote != 0f || avant != 0f || tourne != 0f
        repeat(if (enMarche) 1 else 3) { envoie("sticks", "lx" to centieme(cote), "ly" to centieme(-avant), "rx" to centieme(tourne), "ry" to 0) }
    }

    private fun centieme(v: Float) = Math.round(v * 100) / 100.0

    // ------------------------------------------------------------ les gestes

    /** Lance l'ordre, sans attendre. Rend null, ou ce qui l'empêche. */
    fun fais(o: Ordre): String? {
        empeche(o)?.let { return it }
        if (o == Ordre.STOP) { stop(); return null }
        val g = ++geste
        lance(g) { bouge(o, g) }
        return null
    }

    /** Ce qui empêche ce geste maintenant, ou null. */
    fun empeche(o: Ordre): String? {
        val e = etat
        when {
            !e.relie -> return "Je ne suis pas relié à mon corps."
            o == Ordre.STOP -> return null
            !e.arme -> return "L'arrêt d'urgence est mis. Il faut d'abord me réarmer."
            o == Ordre.LEVE && e.debout -> return "Je suis déjà debout."
            o == Ordre.COUCHE && !e.debout -> return "Je suis déjà couché."
            !o.libre && !e.debout -> return "Je suis couché. Demande-moi d'abord de me lever."
            !o.libre && !e.autonome -> return "Donne-moi d'abord la main, sur la manette ou dans le simulateur."
        }
        return null
    }

    /** Vrai tant qu'un geste n'est pas fini. */
    val occupe get() = enCours.get() > 0 || maintenant() < calmeA

    private fun lance(g: Int, action: () -> Unit) {
        enCours.incrementAndGet()
        gestes.execute {
            try { if (g == geste) action() } catch (_: Exception) { } finally { if (enCours.decrementAndGet() == 0) plat = false }
        }
    }

    /** Attend la fin du geste en cours. Si encore() devient faux, l'arrête. Rend vrai s'il est allé au bout. */
    fun attends(encore: () -> Boolean): Boolean {
        val g = geste
        val fini = gestes.submit { immobile(g) }
        while (!fini.isDone) {
            if (!encore()) { stop(); return false }
            Thread.sleep(50)
        }
        return g == geste
    }

    /** Tourne de tant de degrés (à droite si positif), ou marche. Sans attendre : voir attends(). */
    fun tourne(degres: Double) = (++geste).let { g -> lance(g) {
        nezDroit()
        roule(g, ((abs(degres) - ELAN_DEGRES) / DEGRES_PAR_S * 1000).toLong().coerceIn(150, 7500), rx = if (degres > 0) 1.0 else -1.0)
    } }
    fun marche(metres: Double) = (++geste).let { g -> lance(g) { nezDroit(); roule(g, (metres / METRES_PAR_S * 1000).toLong().coerceIn(400, 6000), ly = -0.6) } }

    private fun bouge(o: Ordre, g: Int) {
        when (o) {
            Ordre.LEVE, Ordre.COUCHE -> {
                nezDroit()
                immobile(g)
                if (g != geste || etat.debout == (o == Ordre.LEVE)) return
                envoie("toggle_stand")
                // La même commande fait les deux : pas de second envoi tant que le premier n'a pas abouti
                val fin = maintenant() + 5000
                while (etat.relie && etat.debout != (o == Ordre.LEVE) && maintenant() < fin) Thread.sleep(50)
            }
            Ordre.SALUE -> emote("wave", 4200, g)
            Ordre.TAPE -> emote("foot_stomp", 3200, g)
            Ordre.FORT -> emote("aggressive_stance", 4200, g)
            Ordre.DEFEND -> emote("defensive_aggressive", 6600, g)
            Ordre.DANSE -> danse("hula", g)
            Ordre.BALANCE -> danse("sway", g)
            Ordre.RIT -> { retientSouffle(); immobile(g); if (va(g)) { envoie("rocky_laugh"); retient(2000) } }
            Ordre.HAUT -> { immobile(g); if (va(g)) { pose(nez = 1.0) } }
            Ordre.VERS_GAUCHE -> regarde(-0.8, g)
            Ordre.VERS_DROITE -> regarde(0.8, g)
            Ordre.BAS -> nezDroit()
            Ordre.AVANCE -> roule(g, 3000, ly = -0.6)
            Ordre.RECULE -> roule(g, 2500, ly = 0.6)
            Ordre.GAUCHE -> roule(g, 1600, rx = -1.0)
            Ordre.DROITE -> roule(g, 1600, rx = 1.0)
            Ordre.DEMI_TOUR -> roule(g, 4700, rx = -1.0)
            Ordre.TOUR -> roule(g, ((360 - ELAN_DEGRES) / DEGRES_PAR_S * 1000).toLong(), rx = 1.0)
            Ordre.STOP -> stop()
        }
    }

    private fun va(g: Int) = g == geste && etat.autonome

    /** Le robot s'arrête seul 0,8 s après le dernier message : on les répète. */
    private fun roule(g: Int, duree: Long, ly: Double = 0.0, rx: Double = 0.0, lx: Double = 0.0) {
        immobile(g)
        val fin = maintenant() + duree
        enMarche = true
        vire = rx.toFloat()
        while (maintenant() < fin && va(g)) {
            envoie("rocky_sticks", "lx" to lx, "ly" to ly, "rx" to rx, "ry" to 0.0)
            Thread.sleep(100)
        }
        enMarche = false
        vire = 0f
        prise?.let { freine(it) }
    }

    private fun freine(p: WebSocket) = repeat(3) { p.send("""{"cmd":"rocky_sticks","lx":0,"ly":0,"rx":0,"ry":0}""") }

    /** Un jeu devant un objet. droite : de quel côté il est. Sans attendre : voir attends(). */
    fun joue(j: Jouer, droite: Boolean) = (++geste).let { g -> lance(g) {
        nezDroit()
        retientSouffle()
        immobile(g)
        if (va(g)) when (j) {
            Jouer.TOUCHE -> repeat(2) {
                if (!va(g)) return@repeat
                envoie("curious_hold", "pressed" to true, "leg" to if (droite) "R1" else "L1")
                patiente(g, 1900)
                envoie("curious_hold", "pressed" to false)
                patiente(g, 1500)
            }
            Jouer.TAPE -> { envoie("rocky_tap", "period" to 0.5, "count" to 6); retient(5500) }
            Jouer.POUSSE -> { roule(g, 1200, ly = -0.6); roule(g, 1500, ly = 0.6) }
            Jouer.AUTOUR -> roule(g, 4500, lx = if (droite) 0.6 else -0.6, rx = if (droite) -0.45 else 0.45)
            Jouer.PENCHE -> {
                pose(roulis = if (droite) 0.8 else -0.8)
                patiente(g, 1800)
                nezDroit()
            }
            Jouer.DANSE -> {
                envoie("rocky_dance", "style" to "nod", "period" to 1.0, "amp" to 1.0)
                retient(4500)
                patiente(g, 4000)
                envoie("rocky_dance")
                retient(1500)
            }
            Jouer.RECULE -> { roule(g, 1200, ly = 0.6); immobile(g); if (va(g)) { envoie("rocky_laugh"); retient(2000) } }
        }
    } }

    private fun patiente(g: Int, duree: Long) {
        val fin = maintenant() + duree
        while (maintenant() < fin && va(g)) Thread.sleep(30)
    }

    private fun danse(style: String, g: Int) {
        retientSouffle()
        immobile(g)
        if (!va(g)) return
        envoie("rocky_dance", "style" to style, "period" to 2.0, "amp" to 1.0)
        val fin = maintenant() + DANSE_MS
        retient(DANSE_MS)
        while (maintenant() < fin && va(g)) Thread.sleep(50)
        envoie("rocky_dance")
        retient(RETOUR_MS)
    }

    /** duree : mesurée dans le simulateur, avec un peu de marge. */
    private fun emote(nom: String, duree: Long, g: Int) {
        nezDroit()
        retientSouffle()
        immobile(g)
        if (va(g)) { envoie("rocky_emote", "name" to nom); retient(duree) }
    }

    /** Le corps pivote sur ses pattes, puis revient seul. */
    private fun regarde(cote: Double, g: Int) {
        immobile(g)
        if (!va(g)) return
        pose(cote = cote)
        val fin = maintenant() + REGARD_MS
        while (maintenant() < fin && va(g)) Thread.sleep(50)
        nezDroit()
    }

    private fun nezDroit() {
        if (!nezLeve) return
        pose()
        retient(RETOUR_MS)
    }

    /** Le corps, pattes fixes : le nez levé, tourné, penché. Sans rien : droit. La respiration s'y ajoute. */
    private fun pose(nez: Double = 0.0, cote: Double = 0.0, roulis: Double = 0.0) = synchronized(souffle) {
        corps = Triple(nez, cote, roulis)
        nezLeve = nez != 0.0 || cote != 0.0 || roulis != 0.0
        envoieCorps()
    }

    private fun envoieCorps() = envoie("rocky_look", "tilt" to corps.first, "yaw" to corps.second, "roll" to corps.third,
        "height" to Math.round(souffle.hauteur * 100) / 100.0, "nose" to Math.round(souffle.nez * 100) / 100.0)

    /** Il respire, immobile comme en marche ; plus bas et plus lentement quand il somnole. */
    private fun respire() = synchronized(souffle) {
        if (!etat.autonome || !etat.debout || !etat.arme || plat || maintenant() < calmeA) return@synchronized
        souffle.avance(SOUFFLE_MS / 1000.0, enMarche, humeur == "somnole" || humeur == "dort")
        envoieCorps()
    }

    /** Le robot refuse une emote hors de sa pose neutre : il retient son souffle jusqu'à la fin du geste. */
    private fun retientSouffle() {
        val h = synchronized(souffle) { plat = true; abs(souffle.hauteur).also { if (it > 0) { souffle.pose(); envoieCorps() } } }
        if (h > 0) Thread.sleep(400 + (h * 500).toLong())
    }

    private fun retient(duree: Long) { calmeA = maintenant() + duree }

    /** Attend la fin du geste précédent : le robot ignore ce qu'on lui demande en marchant ou hors de sa pose neutre. */
    private fun immobile(g: Int) {
        while (g == geste && maintenant() < calmeA) Thread.sleep(30)
        marche = true
        attendImmobile = true
        val fin = maintenant() + 3000
        while (marche && g == geste && maintenant() < fin) Thread.sleep(30)
        attendImmobile = false
    }

    /** Arrête la marche et la danse. Une emote commencée va jusqu'au bout : le protocole ne permet pas de la couper. */
    fun stop() {
        geste++
        prise?.let { freine(it) }
        envoie("rocky_dance")
        envoie("curious_hold", "pressed" to false)
    }

    /** Coupe tous les moteurs : s'il est debout, il tombe. */
    fun urgence() { geste++; envoie("emergency_stop") }
    fun rearme() { envoie("arm") }

    // ------------------------------------------------------------ le capteur de distance

    /** Mètres jusqu'à ce qui est droit devant, d'après le capteur du robot ; 9 s'il n'y a rien à portée, null s'il n'a pas de capteur. */
    fun mesure(): Double? {
        if (!etat.telemetre) return null
        val avant = signes
        bats(prise ?: return null)
        val fin = maintenant() + 500
        while (signes == avant && maintenant() < fin) Thread.sleep(10)
        return if (signes == avant) null else distance
    }

    // ------------------------------------------------------------ la caméra

    /** Une seule image (JPEG) de la caméra du robot, ou null. Le flux est refermé aussitôt : filmer sans cesse userait la batterie. */
    fun photo(): ByteArray? {
        val a = adresse.takeIf { etat.relie } ?: return null
        val appel = camera.newCall(Request.Builder().url("http://${a.hote}:$PORT_CAMERA/stream?fps=5").build())
        return try {
            appel.execute().use { r -> if (r.isSuccessful) premiere(r.body!!.byteStream()) else null }
        } catch (_: IOException) { null } finally { appel.cancel() }
    }

    // ------------------------------------------------------------ l'œil

    /** listening, thinking, speaking, somnole (yeux mi-clos) ou dort ; null rend l'œil à sa vie normale et n'envoie plus rien. */
    @Synchronized fun humeur(nouvelle: String?, son: () -> Float = { 0f }) {
        niveau = son
        if (nouvelle == null) expression = null
        if (humeur == nouvelle) return
        humeur = nouvelle
        envoieVisage()
    }

    /** Une expression à essayer, à la place de celle du moment ; null : fini. */
    var forcee: String? = null
        @Synchronized set(v) { if (field != v) { field = v; envoieVisage(); oeilChange.forEach { it() } } }

    /** Ce que l'œil montre en ce moment, d'après nos ordres. */
    fun mine(): Mine {
        val h = humeur; val f = forcee
        val yeux = h?.let { Souffle.yeux(it, maintenant()) }
        val e = etat
        return when {
            f != null -> Mine("standby", f)
            yeux != null -> Mine("standby", yeux, bas = true, couche = e.relie && !e.debout)
            else -> Mine(h, expression, tourne = vire, marche = enMarche, couche = e.relie && !e.debout)
        }
    }
    fun niveau() = if (humeur == "speaking") niveau.invoke().coerceIn(0f, 1f) else 0f

    private fun envoieVisage() {
        visage?.cancel(false)
        visage = null
        if (humeur == null && forcee == null) envoie("rocky_face", "state" to "standby")
        else if (adresse != null) visage = rythme.scheduleWithFixedDelay({ runCatching {
            // L'œil oublie après 1,5 s ; pendant la parole, il suit le volume
            val m = mine()
            envoie("rocky_face", "state" to m.etat!!, "level" to centieme(niveau()), "look" to if (m.bas) JSONArray(listOf(0.5, 0.75)) else "ahead", *(m.expr?.let { arrayOf<Pair<String, Any>>("expr" to it) } ?: emptyArray()))
        } }, 0, if (humeur == "speaking") 100 else 500, TimeUnit.MILLISECONDS)
    }

    /** Ce que montre l'œil du robot simulé : un dessin, ou l'image elle-même (JPEG) pour ses autres apparences. */
    class Oeil(val dessin: Dessin?, val image: ByteArray?)
    @Volatile private var vu: Oeil? = null
    @Volatile private var vuA = 0L
    /** Null sans nouvelles : pas de robot, un vrai robot (il n'envoie pas son œil) ou un simulateur plus ancien. */
    val oeil get() = vu?.takeIf { maintenant() - vuA < OEIL_MS }
    /** Appelés, depuis n'importe quel fil, à chaque nouveau dessin. */
    val oeilChange = java.util.concurrent.CopyOnWriteArraySet<() -> Unit>()
    private var priseOeil: WebSocket? = null

    @Synchronized private fun ouvreOeil() {
        val a = adresse ?: return
        priseOeil?.cancel()
        priseOeil = client.newWebSocket(Request.Builder().url("http://${a.hote}:${a.port}/sim/eye").build(), object : WebSocketListener() {
            override fun onMessage(webSocket: WebSocket, text: String) { if (webSocket === priseOeil) { vuA = maintenant(); Dessin.lis(text)?.let { montreOeil(Oeil(it, null)) } } }
            override fun onMessage(webSocket: WebSocket, bytes: okio.ByteString) { if (webSocket === priseOeil) { vuA = maintenant(); montreOeil(Oeil(null, bytes.toByteArray())) } }
        })
    }
    private fun montreOeil(o: Oeil) { vu = o; oeilChange.forEach { it() } }
    @Synchronized private fun fermeOeil() { priseOeil?.cancel(); priseOeil = null; vu = null; oeilChange.forEach { it() } }

    companion object {
        const val PORT_CAMERA = 8080
        private const val OEIL_MS = 3000L          // il donne signe de vie chaque seconde
        private const val SOUFFLE_MS = 200L
        private const val IMAGE_MAX = 2_000_000

        /** La première image JPEG d'un flux MJPEG : de FF D8 à FF D9 (ce dernier n'apparaît jamais au milieu des données). */
        fun premiere(flux: InputStream): ByteArray? {
            val entree = flux.buffered()
            val image = ByteArrayOutputStream()
            var avant = -1
            while (image.size() < IMAGE_MAX) {
                val o = entree.read()
                if (o < 0) return null
                if (image.size() > 0) image.write(o)
                else if (avant == 0xFF && o == 0xD8) { image.write(0xFF); image.write(0xD8) }
                if (image.size() > 2 && avant == 0xFF && o == 0xD9) return image.toByteArray()
                avant = o
            }
            return null
        }

        const val BATTEMENT_MS = 1000L
        const val SILENCE_MS = 8000L     // comme le robot : au-delà, il reprend la main
        // Mesurés dans le simulateur ; il finit son pas après le dernier ordre, d'où l'élan
        const val DEGRES_PAR_S = 47.0
        const val ELAN_DEGRES = 11.0
        const val METRES_PAR_S = 0.14
        const val DANSE_MS = 12_000L
        const val REGARD_MS = 4000L
        const val RETOUR_MS = 2500L      // pour revenir en douceur à la pose neutre
        private fun maintenant() = System.nanoTime() / 1_000_000

        /** Cherche un robot sur le réseau Wi-Fi du téléphone (les 254 adresses voisines). Dure quelques secondes. */
        fun cherche(port: Int = 8000): Adresse? {
            val reseaux = NetworkInterface.getNetworkInterfaces().toList()
                .filter { it.isUp && Regex("^(wlan|swlan|ap|eth|en)").containsMatchIn(it.name) }   // jamais le réseau mobile
                .flatMap { it.inetAddresses.toList() }.filterIsInstance<Inet4Address>()
                .map { it.hostAddress!!.substringBeforeLast('.') }.distinct()
            val fils = Executors.newFixedThreadPool(48)
            val web = OkHttpClient.Builder().callTimeout(2, TimeUnit.SECONDS).build()
            try {
                val essais = reseaux.flatMap { r -> (1..254).map { "$r.$it" } }.map { hote ->
                    fils.submit<Adresse?> {
                        runCatching {
                            Socket().use { it.connect(InetSocketAddress(hote, port), 500) }
                            web.newCall(Request.Builder().url("http://$hote:$port/status").build()).execute().use {
                                val j = JSONObject(it.body!!.string())
                                if (j.has("standing") && j.has("gait")) Adresse(hote, port) else null
                            }
                        }.getOrNull()
                    }
                }
                return essais.firstNotNullOfOrNull { it.get() }
            } finally { fils.shutdownNow() }
        }
    }
}

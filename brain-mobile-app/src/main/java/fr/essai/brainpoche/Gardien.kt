package fr.essai.brainpoche

import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.BatteryManager
import android.os.PowerManager
import android.os.SystemClock

data class Etat(
    val temperature: Float,   // batterie, en °C
    val niveau: Int,          // en %
    val branche: Boolean,
    val chauffe: Int,         // PowerManager.THERMAL_STATUS_*, 0 = normal
)

/** Les limites qui protègent la batterie. Sans Android ici, pour pouvoir les tester. */
class Limites {
    var niveauDepart = -1
    var travailMs = 0L
    private var tropChaud = false

    fun nouvelleSeance() { niveauDepart = -1; travailMs = 0 }

    /** null : on peut travailler. Sinon, la raison de l'arrêt. */
    fun arret(e: Etat): String? {
        if (niveauDepart < 0 || e.branche) niveauDepart = e.niveau
        // On s'arrête à 38 °C, et on ne reprend qu'une fois redescendu à 36 °C.
        tropChaud = if (tropChaud) e.temperature > REPRISE || e.chauffe >= PowerManager.THERMAL_STATUS_LIGHT
        else e.temperature >= CHAUD || e.chauffe >= PowerManager.THERMAL_STATUS_MODERATE
        return when {
            tropChaud -> "Le téléphone est chaud (${e.temperature} °C). Je me repose jusqu'à ${REPRISE.toInt()} °C."
            e.branche -> "Débranchez le téléphone : calculer pendant la charge le ferait chauffer."
            e.niveau < NIVEAU_MIN -> "Batterie sous $NIVEAU_MIN %. Rechargez le téléphone, puis débranchez-le."
            seanceFinie(e) -> "Séance finie : ${niveauDepart - e.niveau} % de batterie, ${travailMs / 60000} min de travail."
            else -> null
        }
    }

    fun seanceFinie(e: Etat) = niveauDepart - e.niveau >= BUDGET || travailMs >= DUREE_MS

    companion object {
        const val CHAUD = 38f
        const val REPRISE = 36f
        const val NIVEAU_MIN = 10
        const val BUDGET = 5            // points de batterie par séance
        const val DUREE_MS = 15 * 60_000L // de travail réel, pas d'attente
    }
}

class Gardien(private val contexte: Context) {
    val limites = Limites()
    private val batterie = contexte.getSystemService(BatteryManager::class.java)
    private val alimentation = contexte.getSystemService(PowerManager::class.java)

    private fun intention(): Intent? = contexte.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))

    fun etat(): Etat {
        val i = intention()
        return Etat(
            temperature = (i?.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, 0) ?: 0) / 10f,
            niveau = batterie.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY),
            branche = (i?.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) ?: 0) != 0,
            chauffe = alimentation.currentThermalStatus,
        )
    }

    private fun watts(): Double {
        val ampere = Math.abs(batterie.getIntProperty(BatteryManager.BATTERY_PROPERTY_CURRENT_NOW)) / 1e6
        val volt = (intention()?.getIntExtra(BatteryManager.EXTRA_VOLTAGE, 0) ?: 0) / 1000.0
        return ampere * volt
    }

    /** Mesure ce que tire tout le téléphone (écran compris) pendant un échange. */
    inner class Mesure : Thread("mesure") {
        @Volatile private var fini = false
        private val debut = SystemClock.elapsedRealtime()
        private var joules = 0.0
        private var dernier = debut

        init { isDaemon = true; start() }

        override fun run() {
            while (!fini) {
                val w = watts()
                try { sleep(500) } catch (_: InterruptedException) { }
                val t = SystemClock.elapsedRealtime()
                joules += w * (t - dernier) / 1000
                dernier = t
            }
        }

        /** (joules, secondes) */
        fun termine(): Pair<Double, Double> {
            fini = true
            interrupt()
            join(1000)
            val ms = SystemClock.elapsedRealtime() - debut
            limites.travailMs += ms
            return joules to ms / 1000.0
        }
    }

    companion object {
        // Pixel 8 : 4575 mAh (valeur typique) sous 3,87 V environ.
        const val BATTERIE_JOULES = 4.575 * 3.87 * 3600
    }
}

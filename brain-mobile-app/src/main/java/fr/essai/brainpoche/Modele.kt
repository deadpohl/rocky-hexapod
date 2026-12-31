package fr.essai.brainpoche

import android.app.DownloadManager
import android.content.Context
import android.net.Uri
import java.io.File
import java.security.MessageDigest

/** Le modèle de langage : 2,5 Go, téléchargés une fois, en Wi-Fi seulement, par Android lui-même. */
class Modele(private val contexte: Context) {
    private val dossier = contexte.getExternalFilesDir(null) ?: error("stockage indisponible")
    val fichier = File(dossier, "gemma-4-E2B-it.litertlm")
    private val partiel = File(dossier, "modele.partiel")
    private val reglages = contexte.getSharedPreferences("modele", Context.MODE_PRIVATE)
    private val telechargeur = contexte.getSystemService(DownloadManager::class.java)

    fun present() = fichier.length() == TAILLE
    fun enCours() = reglages.contains("id")
    fun place() = dossier.usableSpace >= TAILLE + 1_000_000_000L   // et un peu d'air, pour le cache du moteur

    fun demande() {
        partiel.delete()
        val id = telechargeur.enqueue(DownloadManager.Request(Uri.parse(ADRESSE))
            .setTitle("Brain de poche : le modèle")
            .setAllowedOverMetered(false)
            .setAllowedOverRoaming(false)
            .setDestinationInExternalFilesDir(contexte, null, partiel.name))
        reglages.edit().putLong("id", id).apply()
    }

    fun abandonne() {
        telechargeur.remove(reglages.getLong("id", -1))
        reglages.edit().remove("id").apply()
        partiel.delete()
    }

    /** (état DownloadManager.STATUS_*, octets reçus, raison) */
    fun avancement(): Triple<Int, Long, Int> =
        telechargeur.query(DownloadManager.Query().setFilterById(reglages.getLong("id", -1))).use { c ->
            if (!c.moveToFirst()) return Triple(DownloadManager.STATUS_FAILED, 0, 0)
            fun lis(nom: String) = c.getLong(c.getColumnIndexOrThrow(nom))
            Triple(lis(DownloadManager.COLUMN_STATUS).toInt(), lis(DownloadManager.COLUMN_BYTES_DOWNLOADED_SO_FAR),
                lis(DownloadManager.COLUMN_REASON).toInt())
        }

    /** Contrôle l'empreinte puis met le fichier en place. Long : à appeler hors de l'écran. */
    fun verifie(): Boolean {
        if (present()) return true   // déjà fait, l'écran a été fermé entre-temps
        val empreinte = MessageDigest.getInstance("SHA-256")
        val bon = partiel.length() == TAILLE && partiel.inputStream().use { e ->
            val bloc = ByteArray(1 shl 20)
            while (true) { val n = e.read(bloc); if (n < 0) break; empreinte.update(bloc, 0, n) }
            empreinte.digest().joinToString("") { "%02x".format(it) } == EMPREINTE
        } && partiel.renameTo(fichier)
        if (bon) reglages.edit().remove("id").apply() else abandonne()
        return bon
    }

    companion object {
        const val TAILLE = 2481831936L
        const val EMPREINTE = "3bbd6af6e175fec302cf1a0ebbbf13a0dd15a446215e20abec980042d9f27415"
        const val ADRESSE = "https://huggingface.co/litert-community/gemma-4-E2B-it-litert-lm/resolve/" +
            "c6a1202a829ddd234650c1adaebfa7215c935c8b/gemma-4-E2B-it.litertlm"
    }
}

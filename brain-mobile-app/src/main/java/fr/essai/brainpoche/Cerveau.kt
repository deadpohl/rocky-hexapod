package fr.essai.brainpoche

import com.google.ai.edge.litertlm.Backend
import com.google.ai.edge.litertlm.Content
import com.google.ai.edge.litertlm.Contents
import com.google.ai.edge.litertlm.Conversation
import com.google.ai.edge.litertlm.ConversationConfig
import com.google.ai.edge.litertlm.Engine
import com.google.ai.edge.litertlm.EngineConfig
import com.google.ai.edge.litertlm.ExperimentalApi
import com.google.ai.edge.litertlm.ExperimentalFlags
import com.google.ai.edge.litertlm.Message
import com.google.ai.edge.litertlm.MessageCallback
import com.google.ai.edge.litertlm.SamplerConfig
import java.io.File
import java.util.concurrent.CountDownLatch

/**
 * Le modèle de langage, sur le processeur : sur les Pixel 8, LiteRT-LM a des pannes connues
 * avec la puce graphique (tickets 1850 et 1860). À utiliser depuis un seul fil, sauf annule().
 */
@OptIn(ExperimentalApi::class)
class Cerveau(modele: File, cache: File, private val exemples: List<Pair<String, String>> = emptyList(), private val consigne: () -> String) : AutoCloseable {
    private val moteur = Engine(EngineConfig(
        modelPath = modele.path,
        backend = Backend.CPU(threadCount = 4),
        maxNumTokens = CONTEXTE,
        visionBackend = Backend.CPU(threadCount = 4),
        maxNumImages = 1,
        cacheDir = cache.path,
    ))
    private val verrou = Any()
    private var conversation: Conversation? = null
    @Volatile private var annule = false
    private var dernier = emptyList<Message>()   // le dernier échange complet, pour repartir avec

    init {
        // Le plus petit budget du modèle : reconnaît aussi bien un chat ou une tasse, trois fois plus vite que 280
        ExperimentalFlags.visualTokenBudget = 70
        moteur.initialize()
        try { ouvre(emptyList()) } catch (e: Throwable) { moteur.close(); throw e }
    }

    private fun ouvre(debut: List<Message>) {
        val nouvelle = moteur.createConversation(ConversationConfig(
            systemInstruction = Contents.of(consigne()),
            // Des échanges à imiter : le modèle les suit bien mieux que des règles
            initialMessages = exemples.flatMap { (q, r) -> listOf(Message.user(q), Message.model(r)) } + debut,
            samplerConfig = SamplerConfig(topK = 40, topP = 0.95, temperature = 0.6),
            prefillPrefaceOnInit = true,   // la consigne est lue maintenant, pas à la première question
            maxOutputToken = 160,
        ))
        synchronized(verrou) { conversation = nouvelle }
    }

    private fun ferme() = synchronized(verrou) {
        conversation?.close()
        conversation = null
    }

    fun prepare() { annule = false }

    /** rappel : ce qui a changé depuis la consigne, ou vide. image : ce que voit la caméra (JPEG), ou null. Bloque jusqu'à la fin de la réponse ; morceau est appelé au fil de l'eau. Rend le texte complet. */
    fun repond(question: String, rappel: String, image: ByteArray?, morceau: (String) -> Unit): String {
        val c = conversation ?: error("conversation fermée")
        val fin = CountDownLatch(1)
        val texte = StringBuilder()
        var erreur: Throwable? = null
        if (annule) return ""
        val texteEnvoye = if (rappel.isEmpty()) question else "($rappel) $question"
        val envoi = if (image == null) Contents.of(texteEnvoye) else Contents.of(Content.ImageBytes(image), Content.Text(texteEnvoye))
        c.sendMessageStream(envoi, object : MessageCallback {
            override fun onMessage(message: Message) {
                val t = message.toString()
                if (t.isNotEmpty() && !annule) { texte.append(t); morceau(t) }
            }
            override fun onDone() = fin.countDown()
            override fun onError(throwable: Throwable) { erreur = throwable; fin.countDown() }
        })
        if (annule) annule()   // annulé entre le test et le départ
        fin.await()
        if (annule) { ferme(); ouvre(dernier); return texte.toString() }
        erreur?.let { ferme(); ouvre(emptyList()); throw it }
        return texte.toString()
    }

    /** Où est l'objet dans l'image : gauche, haut, droite, bas, de 0 à 1 ; null s'il n'y est pas. Hors de la conversation. */
    fun situe(objet: String, image: ByteArray): FloatArray? {
        val r = seul("Détecte : $objet. Réponds seulement par le JSON [{\"box_2d\": [y1, x1, y2, x2]}], ou [] si ce n'est pas dans l'image.", image, 45)
        val (y1, x1, y2, x2) = BOITE.find(r)?.groupValues?.drop(1)?.map { it.toInt() / 1000f } ?: return null
        return floatArrayOf(x1, y1, x2, y2).takeIf { x2 > x1 && y2 > y1 }
    }

    /** gros : l'image de l'objet seul, agrandie. */
    fun estCe(objet: String, gros: ByteArray): Boolean = !simplifie(seul("Est-ce que cet objet est : $objet ? Réponds seulement oui ou non.", gros, 4)).startsWith("non")

    /** Une question à part, avec ou sans image, sans rien laisser dans la conversation. */
    fun seul(demande: String, image: ByteArray?, longueur: Int, consigne: String? = null): String {
        if (annule) return ""
        val c = moteur.createConversation(ConversationConfig(systemInstruction = consigne?.let { Contents.of(it) }, samplerConfig = SamplerConfig(topK = 1, topP = 1.0, temperature = 0.0),
            maxOutputToken = longueur))
        val principale = synchronized(verrou) { conversation.also { conversation = c } }   // pour qu'annule() la coupe
        try {
            return c.sendMessage(if (image == null) Contents.of(demande) else Contents.of(Content.ImageBytes(image), Content.Text(demande))).toString()
        } catch (e: Exception) {
            if (annule) return "" else throw e
        } finally {
            synchronized(verrou) { conversation = principale }
            c.close()
        }
    }

    /** Après une réponse : si la mémoire est presque pleine, repart avec le dernier échange seulement. */
    fun range(question: String, reponse: String) {
        val c = conversation ?: return
        dernier = listOf(Message.user(question), Message.model(reponse))
        if (c.getTokenCount() < CONTEXTE - 350) return
        ferme()
        ouvre(dernier)
    }

    /** Depuis n'importe quel fil. */
    fun annule() {
        annule = true
        synchronized(verrou) { conversation?.let { runCatching { it.cancelProcess() } } }
    }

    override fun close() {
        ferme()
        moteur.close()
    }

    private companion object {
        const val CONTEXTE = 2048
        val BOITE = Regex("\\[\\s*(\\d{1,4})\\s*,\\s*(\\d{1,4})\\s*,\\s*(\\d{1,4})\\s*,\\s*(\\d{1,4})\\s*]")
    }
}

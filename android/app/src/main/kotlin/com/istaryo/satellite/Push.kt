package com.istaryo.satellite

import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.util.Log
import androidx.work.Constraints
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.OutOfQuotaPolicy
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import com.google.android.gms.common.ConnectionResult
import com.google.android.gms.common.GoogleApiAvailabilityLight
import com.google.android.gms.tasks.Tasks
import com.google.firebase.FirebaseApp
import com.google.firebase.FirebaseOptions
import com.google.firebase.messaging.FirebaseMessaging
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URI
import java.util.Base64
import java.util.concurrent.TimeUnit
import org.json.JSONObject
import org.unifiedpush.android.connector.FailedReason
import org.unifiedpush.android.connector.MessagingReceiver
import org.unifiedpush.android.connector.UnifiedPush
import org.unifiedpush.android.connector.data.PushEndpoint
import org.unifiedpush.android.connector.data.PushMessage
import org.unifiedpush.android.connector.data.PublicKeySet
import org.unifiedpush.android.connector.keys.KeyManager

/** The phone's side of ADR 0513: it registers for push, hands its endpoint and
 * keys to the paired devices through the pair, and shows what arrives at once.
 * FCM through the relay's gateway when this build has a Firebase config and
 * Google Play services answer, else a UnifiedPush distributor such as ntfy,
 * else nothing: periodic sync remains the safety net either way. */
// A registration is written before the pairs hear of it; the app does not depend on core-ktx.
@SuppressLint("ApplySharedPref", "UseKtx")
internal object Push {
    private const val TAG = "Istaryo"
    const val INSTANCE = "default"
    const val FCM = "fcm"
    const val UNIFIED_PUSH = "unifiedpush"
    /** The tag of the notifications that something needs the person. */
    const val NOTICE = "push"

    private fun prefs(context: Context) = context.getSharedPreferences("push", Context.MODE_PRIVATE)

    /** Firebase starts from the values the build read from its config, or not at all. */
    fun startFirebase(context: Context): Boolean {
        if (BuildConfig.FIREBASE_APP_ID.isEmpty()) return false
        if (FirebaseApp.getApps(context).isEmpty()) {
            FirebaseApp.initializeApp(context, FirebaseOptions.Builder()
                .setApplicationId(BuildConfig.FIREBASE_APP_ID)
                .setApiKey(BuildConfig.FIREBASE_API_KEY)
                .setProjectId(BuildConfig.FIREBASE_PROJECT_ID)
                .setGcmSenderId(BuildConfig.FIREBASE_SENDER_ID)
                .build())
        }
        return true
    }

    /** What the paired devices get in the encrypted snapshot (docs/sync.md). */
    fun subscription(context: Context): String? {
        val endpoint = prefs(context).getString("endpoint", null) ?: return null
        val (p256dh, auth) = PushKeys.publicSet(context)
        return JSONObject().put("endpoint", endpoint)
            .put("keys", JSONObject().put("p256dh", p256dh).put("auth", auth)).toString()
    }

    fun transport(context: Context): String? = prefs(context).getString("via", null)

    /** The transport the last registration chose, which an endpoint arriving later must match. */
    fun mode(context: Context): String? = prefs(context).getString("mode", null)

    /** Register again once per unlock and whenever FCM rotates the token. */
    fun schedule(context: Context) {
        val request = OneTimeWorkRequestBuilder<PushRegistration>()
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork("push-registration", ExistingWorkPolicy.REPLACE, request)
    }

    /** Blocking; a worker calls it. A failure throws, so the worker retries and keeps the old endpoint. */
    fun register(context: Context) {
        val google = startFirebase(context) &&
            GoogleApiAvailabilityLight.getInstance().isGooglePlayServicesAvailable(context) == ConnectionResult.SUCCESS
        val prefs = prefs(context)
        prefs.edit().putString("mode", if (google) FCM else UNIFIED_PUSH).commit()
        if (google) {
            val token = Tasks.await(FirebaseMessaging.getInstance().token, 30, TimeUnit.SECONDS)
            val digest = Releases.hex(Releases.sha256().digest(token.toByteArray()))
            // Each registration seals the token anew, so the pairs would hear of a new endpoint on every unlock.
            if (transport(context) == FCM && prefs.getString("endpoint", null) != null &&
                prefs.getString("token", null) == digest &&
                System.currentTimeMillis() - prefs.getLong("registered", 0) < TimeUnit.DAYS.toMillis(7)) return
            val before = transport(context)
            save(context, gateway(token), FCM)
            prefs.edit().putString("token", digest).putLong("registered", System.currentTimeMillis()).commit()
            if (before == UNIFIED_PUSH) UnifiedPush.unregister(context, INSTANCE, PushKeyManager(context))
            return
        }
        val distributor = UnifiedPush.getAckDistributor(context)
            ?: UnifiedPush.getDistributors(context).firstOrNull()?.also { UnifiedPush.saveDistributor(context, it) }
        if (distributor != null) {
            // The endpoint arrives in UnifiedPushReceiver.onNewEndpoint.
            UnifiedPush.register(context, INSTANCE, null, null, PushKeyManager(context))
        } else {
            save(context, null, null)
        }
    }

    /** The gateway seals the token into an endpoint and keeps nothing (cmd/relay_push.go). */
    private fun gateway(token: String): String {
        val connection = URI(BuildConfig.PUSH_GATEWAY.trimEnd('/') + "/v1/register").toURL()
            .openConnection() as HttpURLConnection
        try {
            connection.connectTimeout = 15_000
            connection.readTimeout = 15_000
            connection.instanceFollowRedirects = false
            connection.requestMethod = "POST"
            connection.doOutput = true
            connection.setRequestProperty("Content-Type", "application/json")
            connection.outputStream.use { it.write(JSONObject().put("token", token).toString().toByteArray()) }
            check(connection.responseCode == 201) { "Gateway refused the registration (HTTP ${connection.responseCode})" }
            val reply = connection.inputStream.use { readAtMost(it, 16 * 1024) }.decodeToString()
            val endpoint = JSONObject(reply).getString("endpoint")
            check(endpoint.startsWith("https://") && endpoint.length <= 4096) { "Gateway sent no HTTPS endpoint" }
            return endpoint
        } finally {
            connection.disconnect()
        }
    }

    /** A changed endpoint reaches every paired device at the next exchange, which this asks for. */
    fun save(context: Context, endpoint: String?, via: String?) {
        val prefs = prefs(context)
        if (prefs.getString("endpoint", null) == endpoint && prefs.getString("via", null) == via) return
        prefs.edit().putString("endpoint", endpoint).putString("via", via).commit()
        Log.i(TAG, "Push subscription ${if (endpoint == null) "withdrawn" else "set through $via"}")
        Satellite.executor.execute {
            try {
                Satellite.python(context).callAttr("set_push", subscription(context))
            } catch (error: Exception) {
                Log.w(TAG, "Could not hand the push subscription to sync (${error.javaClass.simpleName})")
            }
        }
        catchUp(context)
    }

    /** Decrypt, show at once, then bring the details by a short sync. */
    fun received(context: Context, plaintext: ByteArray?, via: String) {
        val notice = plaintext?.let(PushNotice::parse)
        if (notice == null) {
            Log.w(TAG, "Dropped a push message through $via that did not decrypt or parse")
            return
        }
        show(context, notice)
        catchUp(context)
    }

    private fun show(context: Context, notice: PushNotice) {
        val manager = context.getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel("needs", "Needs you", NotificationManager.IMPORTANCE_HIGH))
        val id = notice.event.hashCode()
        val open = PendingIntent.getActivity(context, id,
            Intent(context, MainActivity::class.java).putExtra(MainActivity.OPEN, notice.open),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        // The lock screen shows only that something waits; the title needs the phone unlocked.
        val hidden = Notification.Builder(context, "needs")
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle("Istaryo")
            .setContentText("Something needs you")
            .build()
        manager.notify(NOTICE, id, Notification.Builder(context, "needs")
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(notice.heading)
            .setContentText(notice.text)
            .setCategory(Notification.CATEGORY_MESSAGE)
            .setVisibility(Notification.VISIBILITY_PRIVATE)
            .setPublicVersion(hidden)
            .setContentIntent(open)
            .setDeleteIntent(OrbService.dismissed(context))
            .setAutoCancel(true)
            .build())
        OrbService.refresh()
        Log.i(TAG, "Showed a notification (${notice.kind})")
    }

    fun catchUp(context: Context) {
        val request = OneTimeWorkRequestBuilder<SyncWorker>()
            .setExpedited(OutOfQuotaPolicy.RUN_AS_NON_EXPEDITED_WORK_REQUEST)
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork("push-sync", ExistingWorkPolicy.KEEP, request)
    }
}

class PushRegistration(context: Context, params: WorkerParameters) : Worker(context, params) {
    override fun doWork(): Result = try {
        Push.register(applicationContext)
        Result.success()
    } catch (error: Exception) {
        Log.w("Istaryo", "Push registration failed (${error.javaClass.simpleName})")
        Result.retry()
    }
}

/** FCM data messages from the relay's gateway: {"ciphertext": base64 of the RFC 8291 body}. */
class PushMessagingService : FirebaseMessagingService() {
    override fun onMessageReceived(message: RemoteMessage) {
        val body = message.data["ciphertext"]?.let { runCatching { Base64.getDecoder().decode(it) }.getOrNull() }
        Push.received(this, body?.let { runCatching { PushKeys.decrypt(this, it) }.getOrNull() }, Push.FCM)
    }

    override fun onNewToken(token: String) = Push.schedule(this)
}

/** The UnifiedPush connector decrypts with this phone's own key set, the one FCM uses. */
internal class PushKeyManager(private val context: Context) : KeyManager {
    override fun decrypt(instance: String, sealed: ByteArray) = runCatching { PushKeys.decrypt(context, sealed) }.getOrNull()
    override fun generate(instance: String) { PushKeys.get(context) }
    override fun getPublicKeySet(instance: String) = PushKeys.publicSet(context).let { PublicKeySet(it.first, it.second) }
    override fun exists(instance: String) = true
    // Shared with FCM, so an unregistration keeps it.
    override fun delete(instance: String) {}
}

class UnifiedPushReceiver : MessagingReceiver() {
    override fun getKeyManager(context: Context): KeyManager = PushKeyManager(context)

    override fun onNewEndpoint(context: Context, endpoint: PushEndpoint, instance: String) {
        if (Push.mode(context) == Push.UNIFIED_PUSH) Push.save(context, endpoint.url, Push.UNIFIED_PUSH)
    }

    override fun onMessage(context: Context, message: PushMessage, instance: String) =
        Push.received(context, message.content.takeIf { message.decrypted }, Push.UNIFIED_PUSH)

    override fun onRegistrationFailed(context: Context, reason: FailedReason, instance: String) {
        Log.w("Istaryo", "UnifiedPush registration failed ($reason)")
    }

    override fun onUnregistered(context: Context, instance: String) {
        if (Push.transport(context) == Push.UNIFIED_PUSH) Push.save(context, null, null)
    }
}

/** A reply read only up to its limit: a server cannot fill memory. */
internal fun readAtMost(stream: InputStream, limit: Int): ByteArray {
    val buffer = ByteArray(limit + 1)
    var size = 0
    while (size <= limit) {
        val read = stream.read(buffer, size, buffer.size - size)
        if (read < 0) break
        size += read
    }
    check(size <= limit) { "Reply larger than $limit bytes" }
    return buffer.copyOf(size)
}

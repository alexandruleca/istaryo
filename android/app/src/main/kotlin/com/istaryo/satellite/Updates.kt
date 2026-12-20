package com.istaryo.satellite

import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInfo
import android.content.pm.PackageInstaller
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import android.util.Log
import android.widget.Toast
import androidx.work.Constraints
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import java.io.File
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URI
import java.security.MessageDigest
import java.util.concurrent.TimeUnit
import org.json.JSONArray
import org.json.JSONObject

/** Which release to offer and whether a downloaded APK may be offered
 * (ADR 0516): the release's own SHA256SUMS line, this app's package, the
 * release's version code and this app's signing certificate. */
internal object Releases {
    /** The APK's asset names, the preferred first (ADR 0536): 1.x releases carry the same APK
     * under both, and releases made before the app was named Ranyar only under the second. */
    val APKS = listOf("istaryo-ranyar-arm64.apk", "istaryo-android-arm64.apk")
    const val SUMS = "SHA256SUMS"
    private val VERSION = Regex("""v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-dev\.([1-9]\d*))?""")

    /** scripts/android_release.py's version code, or null for a tag the app cannot order. */
    fun versionCode(tag: String): Long? {
        val match = VERSION.matchEntire(tag) ?: return null
        val (major, minor, patch) = (1..3).map { match.groupValues[it].toLong() }
        val dev = match.groups[4]?.value?.toLongOrNull()
        if (minor > 999 || patch > 999 || (dev != null && dev > 98)) return null
        return (((major * 1000 + minor) * 1000 + patch) * 100 + (dev ?: 99)).takeIf { it <= 2_100_000_000 }
    }

    /** A release to offer: [apks] maps each of APKS the release carries to its download URL. */
    class Candidate(val name: String, val code: Long, val apks: Map<String, String>, val sums: String)

    /** The APK asset to download, and the checksum its release's SHA256SUMS lists for it. */
    class Download(val asset: String, val url: String, val sha256: String)

    /** The path under the repository's API URL: the stable channel asks GitHub for its latest
     * release, which is never a prerelease; dev reads the 30 most recent, as the desktop does. */
    fun query(channel: String) = if (channel == "dev") "/releases?per_page=30" else "/releases/latest"

    /** The highest release on the channel that carries both the APK and SHA256SUMS. */
    fun pick(json: String, channel: String): Candidate? {
        val releases = if (channel == "dev") JSONArray(json).let { list -> (0 until list.length()).map(list::getJSONObject) }
            else listOf(JSONObject(json))
        return releases.mapNotNull { candidate(it, channel == "dev") }.maxByOrNull { it.code }
    }

    private fun candidate(release: JSONObject, dev: Boolean): Candidate? {
        val tag = release.optString("tag_name")
        if (release.optBoolean("draft") || (!dev && (release.optBoolean("prerelease") || "-dev." in tag))) return null
        val code = versionCode(tag) ?: return null
        val assets = release.optJSONArray("assets") ?: return null
        fun url(name: String) = (0 until assets.length()).map(assets::getJSONObject)
            .singleOrNull { it.optString("name") == name }?.optString("browser_download_url")?.takeIf { it.isNotEmpty() }
        val apks = APKS.mapNotNull { name -> url(name)?.let { name to it } }.toMap()
        if (apks.isEmpty()) return null
        return Candidate(tag.removePrefix("v"), code, apks, url(SUMS) ?: return null)
    }

    /** The first of APKS that the release carries and its SHA256SUMS lists, so the checksum
     * is always the one listed under the name of the file downloaded. */
    fun download(candidate: Candidate, sums: String): Download? = APKS.firstNotNullOfOrNull { asset ->
        val url = candidate.apks[asset]
        val sha256 = expectedSha256(sums, asset)
        if (url != null && sha256 != null) Download(asset, url, sha256) else null
    }

    /** The checksum SHA256SUMS lists for exactly this file, read as the desktop updater reads it. */
    fun expectedSha256(sums: String, asset: String): String? {
        val lines = sums.lines().map { it.trim().split(Regex("\\s+")) }
            .filter { it.size == 2 && it[1].removePrefix("*") == asset }
        return lines.singleOrNull()?.get(0)?.lowercase()?.takeIf { Regex("[0-9a-f]{64}").matches(it) }
    }

    class Apk(val packageName: String, val versionCode: Long, val signers: List<ByteArray>)

    /** Why a downloaded APK must not be offered, or null when it may be. */
    fun refusal(sha256: String, expected: String, candidate: Apk?, installed: Apk, code: Long): String? = when {
        !sha256.equals(expected, ignoreCase = true) -> "its SHA-256 does not match SHA256SUMS"
        candidate == null -> "Android cannot read it as an APK"
        candidate.packageName != installed.packageName -> "it is another app"
        candidate.versionCode != code -> "its version code is not its release's"
        candidate.versionCode <= installed.versionCode -> "it is not newer than this app"
        !sameSigners(candidate.signers, installed.signers) -> "it is signed with another certificate"
        else -> null
    }

    /** The same set of signing certificates, compared by SHA-256. */
    fun sameSigners(a: List<ByteArray>, b: List<ByteArray>): Boolean {
        fun digests(certificates: List<ByteArray>) = certificates.map { hex(sha256().digest(it)) }.toSet()
        return a.isNotEmpty() && digests(a) == digests(b)
    }

    fun sha256(): MessageDigest = MessageDigest.getInstance("SHA-256")
    fun hex(bytes: ByteArray) = bytes.joinToString("") { "%02x".format(it) }
}

/** The app checks its update channel every few hours, downloads a newer APK,
 * offers it only once it passed Releases.refusal, and installs it through
 * PackageInstaller after the person confirms twice: here, then in Android. */
// The offer is written before its notification; the app does not depend on core-ktx.
@SuppressLint("ApplySharedPref", "UseKtx")
internal object Updates {
    private const val TAG = "Istaryo"
    /** How the app names itself in full; Android lists it by its label, R.string.app_name (ADR 0536). */
    private const val NAME = "Istaryo Ranyar"
    private const val APK_LIMIT = 64L * 1024 * 1024

    private fun prefs(context: Context) = context.getSharedPreferences("updates", Context.MODE_PRIVATE)

    fun schedule(context: Context) {
        val request = PeriodicWorkRequestBuilder<UpdateWorker>(6, TimeUnit.HOURS)
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED)
                .setRequiresBatteryNotLow(true).build())
            .build()
        WorkManager.getInstance(context).enqueueUniquePeriodicWork("update-check", ExistingPeriodicWorkPolicy.KEEP, request)
    }

    fun checkNow(context: Context) {
        val request = OneTimeWorkRequestBuilder<UpdateWorker>()
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork("update-check-now", ExistingWorkPolicy.REPLACE, request)
        prefs(context).edit().putString("status", "Checking…").commit()
    }

    class Ready(val file: File, val name: String, val code: Long, val sha256: String)

    fun ready(context: Context): Ready? {
        val prefs = prefs(context)
        val file = File(prefs.getString("path", null) ?: return null)
        val code = prefs.getLong("code", 0)
        if (!file.isFile || code <= installed(context).versionCode) return null
        return Ready(file, prefs.getString("name", "")!!, code, prefs.getString("sha256", "")!!)
    }

    /** For the Devices page. */
    fun status(context: Context): String {
        installedAlready(context)
        return JSONObject()
            .put("version", packageInfo(context, 0).versionName)
            .put("status", prefs(context).getString("status", ""))
            .put("checked", prefs(context).getLong("checked", 0) / 1000)
            .put("ready", ready(context)?.name ?: JSONObject.NULL)
            .toString()
    }

    /** Blocking; UpdateWorker runs it. */
    fun check(context: Context) {
        val prefs = prefs(context)
        val channel = Satellite.python(context).callAttr("update_channel").toString()
        val candidate = Releases.pick(read(BuildConfig.RELEASES_API + Releases.query(channel), 2 * 1024 * 1024)
            .decodeToString(), channel)
        val installed = installed(context)
        prefs.edit().putLong("checked", System.currentTimeMillis()).commit()
        if (candidate == null || candidate.code <= installed.versionCode) {
            forget(context, "Up to date on the $channel channel")
            return
        }
        if (ready(context)?.code == candidate.code) {
            // Downloaded and checked already; the installer checks it once more.
            prefs.edit().putString("status", "$NAME ${candidate.name} is ready to install").commit()
            return
        }
        val apk = Releases.download(candidate, read(candidate.sums, 256 * 1024).decodeToString())
        if (apk == null) {
            refused(context, candidate.name, "SHA256SUMS does not list ${candidate.apks.keys.joinToString(" or ")}")
            return
        }
        val folder = File(context.noBackupFilesDir, "updates").apply { deleteRecursively(); mkdirs() }
        val file = File(folder, "istaryo-${candidate.code}.apk")
        val sha256 = download(apk.url, file)
        val refusal = Releases.refusal(sha256, apk.sha256, archive(context, file), installed, candidate.code)
        if (refusal != null) {
            file.delete()
            refused(context, candidate.name, refusal)
            return
        }
        prefs.edit().putString("path", file.path).putString("name", candidate.name).putLong("code", candidate.code)
            .putString("sha256", sha256).putString("status", "$NAME ${candidate.name} is ready to install").commit()
        Log.i(TAG, "Offering the update to ${candidate.name}")
        notifyReady(context, candidate.name)
    }

    fun failed(context: Context, error: Exception) {
        Log.w(TAG, "Update check failed (${error.javaClass.simpleName})")
        prefs(context).edit().putString("status", "Could not check for updates. $NAME tries again later.").commit()
    }

    /** Drops a downloaded update once this app is that version or newer, as after it installed. */
    fun installedAlready(context: Context) {
        val code = prefs(context).getLong("code", 0)
        if (code != 0L && code <= installed(context).versionCode) {
            forget(context, "$NAME ${packageInfo(context, 0).versionName} is installed")
        }
    }

    private fun refused(context: Context, name: String, reason: String) {
        Log.w(TAG, "Refused the update to $name: $reason")
        forget(context, "Refused $name: $reason")
    }

    private fun forget(context: Context, status: String) {
        prefs(context).edit().remove("path").remove("name").remove("code").remove("sha256").putString("status", status).commit()
        File(context.noBackupFilesDir, "updates").deleteRecursively()
    }

    private fun notifyReady(context: Context, name: String) {
        val manager = context.getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel("updates", "Updates", NotificationManager.IMPORTANCE_DEFAULT))
        val open = PendingIntent.getActivity(context, 1,
            Intent(context, MainActivity::class.java).putExtra(MainActivity.UPDATE, true),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        manager.notify("update", 1, Notification.Builder(context, "updates")
            .setSmallIcon(R.drawable.istaryo)
            .setContentTitle("$NAME $name is ready")
            .setContentText("Open ${context.getString(R.string.app_name)} to install the update")
            .setContentIntent(open)
            .setAutoCancel(true)
            .build())
    }

    /** The first confirmation; Android's installer asks for the second. */
    fun offer(activity: Activity) {
        val ready = ready(activity) ?: return
        AlertDialog.Builder(activity)
            .setTitle("Update $NAME to ${ready.name}?")
            .setMessage("The download matches its release's SHA-256 and this app's signing certificate. " +
                "Android asks you to confirm the installation.")
            .setPositiveButton("Install") { _, _ -> install(activity, ready) }
            .setNegativeButton("Later", null)
            .show()
    }

    private fun install(activity: Activity, ready: Ready) {
        if (!activity.packageManager.canRequestPackageInstalls()) {
            activity.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                Uri.parse("package:${activity.packageName}")))
            Toast.makeText(activity, "Allow ${activity.getString(R.string.app_name)} to install apps, then choose Install again.", Toast.LENGTH_LONG).show()
            return
        }
        val app = activity.applicationContext
        Satellite.executor.execute {
            try {
                commit(app, ready)
            } catch (error: Exception) {
                Log.w(TAG, "Update installation failed (${error.javaClass.simpleName})")
                activity.runOnUiThread { Toast.makeText(app, "Could not install the update.", Toast.LENGTH_LONG).show() }
            }
        }
    }

    /** The file is checked again, and hashed as it streams into the session, which
     * is abandoned unless the bytes are those that passed. */
    private fun commit(context: Context, ready: Ready) {
        val refusal = Releases.refusal(ready.sha256, ready.sha256, archive(context, ready.file), installed(context), ready.code)
        check(refusal == null) { refusal!! }
        val installer = context.packageManager.packageInstaller
        val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
            setAppPackageName(context.packageName)
            if (Build.VERSION.SDK_INT >= 31) setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_REQUIRED)
        }
        val id = installer.createSession(params)
        installer.openSession(id).use { session ->
            val digest = Releases.sha256()
            session.openWrite("istaryo.apk", 0, ready.file.length()).use { out ->
                ready.file.inputStream().use { input ->
                    val buffer = ByteArray(64 * 1024)
                    while (true) {
                        val read = input.read(buffer)
                        if (read < 0) break
                        digest.update(buffer, 0, read)
                        out.write(buffer, 0, read)
                    }
                }
                session.fsync(out)
            }
            if (Releases.hex(digest.digest()) != ready.sha256) {
                session.abandon()
                error("The update changed on disk")
            }
            val done = PendingIntent.getBroadcast(context, id, Intent(context, InstallReceiver::class.java),
                PendingIntent.FLAG_MUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
            session.commit(done.intentSender)
        }
    }

    private fun connect(url: String): HttpURLConnection {
        val connection = URI(url).toURL().openConnection() as HttpURLConnection
        connection.connectTimeout = 20_000
        connection.readTimeout = 60_000
        connection.setRequestProperty("Accept", "application/vnd.github+json, application/octet-stream")
        connection.setRequestProperty("User-Agent", "Istaryo-Android")
        check(connection.responseCode == 200) { "HTTP ${connection.responseCode}" }
        return connection
    }

    private fun read(url: String, limit: Int): ByteArray {
        val connection = connect(url)
        try {
            return connection.inputStream.use { readAtMost(it, limit) }
        } finally {
            connection.disconnect()
        }
    }

    /** Returns the file's SHA-256. */
    private fun download(url: String, file: File): String {
        val connection = connect(url)
        try {
            val digest = Releases.sha256()
            var size = 0L
            connection.inputStream.use { input: InputStream ->
                file.outputStream().use { out ->
                    val buffer = ByteArray(64 * 1024)
                    while (true) {
                        val read = input.read(buffer)
                        if (read < 0) break
                        size += read
                        check(size <= APK_LIMIT) { "Update larger than $APK_LIMIT bytes" }
                        digest.update(buffer, 0, read)
                        out.write(buffer, 0, read)
                    }
                }
            }
            return Releases.hex(digest.digest())
        } finally {
            connection.disconnect()
        }
    }

    @Suppress("DEPRECATION") // The flags overloads need Android 13.
    private fun packageInfo(context: Context, flags: Int): PackageInfo =
        context.packageManager.getPackageInfo(context.packageName, flags)

    private fun facts(info: PackageInfo) = Releases.Apk(info.packageName, info.longVersionCode,
        info.signingInfo?.apkContentsSigners?.map { it.toByteArray() } ?: emptyList())

    fun installed(context: Context) = facts(packageInfo(context, PackageManager.GET_SIGNING_CERTIFICATES))

    @Suppress("DEPRECATION")
    private fun archive(context: Context, file: File) =
        context.packageManager.getPackageArchiveInfo(file.path, PackageManager.GET_SIGNING_CERTIFICATES)?.let(::facts)
}

class UpdateWorker(context: Context, params: WorkerParameters) : Worker(context, params) {
    override fun doWork(): Result {
        try {
            Updates.check(applicationContext)
        } catch (error: Exception) {
            Updates.failed(applicationContext, error)
        }
        return Result.success()
    }
}

/** PackageInstaller's answer: Android's own confirmation, then the result. */
class InstallReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        when (val status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                @Suppress("DEPRECATION")
                val confirm = if (Build.VERSION.SDK_INT >= 33) intent.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java)
                    else intent.getParcelableExtra(Intent.EXTRA_INTENT)
                confirm?.let { context.startActivity(it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
            }
            PackageInstaller.STATUS_SUCCESS -> {
                Log.i("Istaryo", "Update installed")
                Updates.installedAlready(context)
            }
            else -> {
                Log.w("Istaryo", "Update not installed (status $status)")
                Toast.makeText(context, "The update was not installed.", Toast.LENGTH_LONG).show()
            }
        }
    }
}

package com.istaryo.satellite

import android.Manifest
import android.annotation.SuppressLint
import android.content.Intent
import android.content.pm.PackageManager
import android.hardware.biometrics.BiometricManager.Authenticators
import android.hardware.biometrics.BiometricPrompt
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.CancellationSignal
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.View
import android.view.WindowInsets
import android.view.WindowManager
import android.webkit.JsPromptResult
import android.webkit.MimeTypeMap
import android.webkit.URLUtil
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebChromeClient.FileChooserParams
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.FrameLayout
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts.RequestPermission
import com.chaquo.python.PyObject
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import java.util.UUID
import org.json.JSONObject

class MainActivity : ComponentActivity() {
    private val gate = Confirmation()
    private var signal: CancellationSignal? = null
    private var dashboard: PyObject? = null
    private var web: WebView? = null
    // Pages already locked away that may still save a Note's last words (ADR 0593).
    private val leaving = mutableMapOf<WebView, PageClose>()
    private val main = Handler(Looper.getMainLooper())
    // The page's address without its fragment, and the agent actions it waits for.
    private var page: String? = null
    private val replies = AgentReplies()
    private var generation = 0
    private var scanned: String? = null
    private lateinit var frame: FrameLayout
    private lateinit var unlock: Button
    private val scanner = registerForActivityResult(ScanContract()) { scan ->
        scanned = scan.contents
        if (scan.originalIntent?.getBooleanExtra("MISSING_CAMERA_PERMISSION", false) == true)
            notice("Allow camera access to scan or enter the code by hand.")
    }
    // From a notification: the page to open after unlock (ADR 0513), and an update to offer.
    private var target: String? = null
    private var offerUpdate = false
    // A recording waiting for the microphone permission: its title and the page's prompt.
    private var recordAsked: Pair<String, JsPromptResult>? = null
    // Echo and recordings ask for the microphone through one request.
    private val microphone = Microphone(this)
    private val echo = Echo(this, microphone)
    private val picker = AttachmentPicker(this)
    private var pickerLocked = false
    // An alert due before the person allowed notifications stayed new (AlarmPlan.postEach): post it now.
    private val notifications = registerForActivityResult(RequestPermission()) { granted -> if (granted) refreshAlarms() }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        picker.clearAbandonedCaptures()
        take(intent)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        frame = FrameLayout(this)
        frame.setOnApplyWindowInsetsListener { view, insets ->
            val area = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.ime() or
                WindowInsets.Type.displayCutout())
            view.setPadding(area.left, area.top, area.right, area.bottom)
            WindowInsets.CONSUMED
        }
        unlock = Button(this).apply {
            setText(R.string.unlock)
            setOnClickListener { authenticate("Unlock Ranyar", ::open) }
        }
        frame.addView(unlock, FrameLayout.LayoutParams(-2, -2, Gravity.CENTER))
        setContentView(frame)
        showBars(null)
    }

    /** The bars and the strips behind them: the page's theme while it shows, else Android's (ADR 0573). */
    private fun showBars(dark: Boolean?) {
        val color = dark?.let(SystemBars::background)
        if (color == null) frame.background = null else frame.setBackgroundColor(color)
        SystemBars.apply(window, dark ?: SystemBars.night(resources.configuration.uiMode), color)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        take(intent)
    }

    /** An open dashboard follows the link at once; a locked one after unlock. */
    private fun take(intent: Intent) {
        PushNotice.validTarget(intent.getStringExtra(OPEN))?.let { open ->
            val view = web?.takeUnless { pickerLocked }
            if (view != null) view.evaluateJavascript("location.hash = ${JSONObject.quote("open=$open")}", null)
            else target = open
        }
        if (intent.getBooleanExtra(UPDATE, false)) {
            if (web != null && !pickerLocked) Updates.offer(this) else offerUpdate = true
        }
        intent.removeExtra(OPEN)
        intent.removeExtra(UPDATE)
    }

    override fun onStart() {
        super.onStart()
        if (pickerLocked) authenticate("Unlock Ranyar", ::returnToPicker, ::closeDashboard)
        else authenticate("Unlock Ranyar", ::open)
    }

    override fun onStop() {
        generation++
        gate.cancel()
        recordAsked = null
        microphone.cancel()
        signal?.cancel()
        signal = null
        echo.stop()
        stopService(Intent(this, SyncService::class.java))
        // A file callback belongs to this WebView. Keep it hidden and deny the
        // page's requests until a fresh unlock. A second stop closes it normally.
        if (picker.choices.active && !pickerLocked && !isFinishing) {
            pickerLocked = true
            picker.choices.suspendResult()
            replies.suspend()
            dashboard?.put("locked", true)
            web?.visibility = View.INVISIBLE
            web?.onPause()
        } else closeDashboard()
        super.onStop()
    }

    private fun returnToPicker() {
        startForegroundService(Intent(this, SyncService::class.java))
        dashboard?.put("locked", false)
        pickerLocked = false
        web?.onResume()
        web?.visibility = View.VISIBLE
        picker.choices.resumeResult()
        replies.resume().forEach(::deliver)
        target?.let { web?.evaluateJavascript("location.hash = ${JSONObject.quote("open=$it")}", null) }
        target = null
        if (offerUpdate) Updates.offer(this)
        offerUpdate = false
    }

    /** Locks at once: the page is hidden and no longer [web], so it cannot show or ask the app for anything again.
     * Only its removal, and its server's, waits for a Note's last words. */
    private fun closeDashboard() {
        val canSave = !pickerLocked  // The server refuses a page kept for the picker.
        pickerLocked = false
        replies.clear()
        picker.close()
        val view = web
        val server = dashboard
        web = null
        dashboard = null
        if (view != null) {
            view.visibility = View.INVISIBLE
            val close = PageClose({ ms, run -> main.postDelayed(run, ms) }) {
                leaving.remove(view)
                frame.removeView(view)
                view.destroy()
                server?.let { Satellite.executor.execute { it.callAttr("close") } }
            }
            leaving[view] = close
            if (canSave) view.evaluateJavascript(PageClose.SAVE, close::asked) else close.now()
        }
        unlock.visibility = View.VISIBLE
        unlock.isEnabled = true
        showBars(null)
    }

    override fun onDestroy() {
        if (pickerLocked) closeDashboard()
        super.onDestroy()
    }

    private fun authenticate(title: String, allowed: () -> Unit, denied: () -> Unit = {}) {
        val accept = gate.request(allowed) ?: return denied()
        val attempt = CancellationSignal()
        signal = attempt
        BiometricPrompt.Builder(this)
            .setTitle(title)
            .setAllowedAuthenticators(Authenticators.BIOMETRIC_STRONG or Authenticators.DEVICE_CREDENTIAL)
            .build().authenticate(attempt, mainExecutor, object : BiometricPrompt.AuthenticationCallback() {
                override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                    if (signal !== attempt) return
                    signal = null
                    accept()
                }
                override fun onAuthenticationError(code: Int, message: CharSequence) {
                    if (signal !== attempt) return
                    signal = null
                    gate.cancel()
                    notice(message.toString())
                    denied()
                }
            })
    }

    private fun open() {
        unlock.isEnabled = false
        startForegroundService(Intent(this, SyncService::class.java))
        val current = generation
        val code = scanned
        scanned = null
        Satellite.executor.execute {
            try {
                val server = Satellite.python(this).callAttr("open_dashboard", DashboardAssets(assets),
                    CloudKeys(applicationContext))
                val url = server.callAttr("url").toString()
                runOnUiThread {
                    if (current != generation) {
                        Satellite.executor.execute { server.callAttr("close") }
                    } else {
                        dashboard = server
                        showDashboard(url + (target?.let { "&open=$it" } ?: ""))
                        target = null
                        unlocked()
                        if (code != null) Satellite.executor.execute {
                            try {
                                server["pairing"]!!.callAttr("start", code)
                            } catch (_: Exception) {
                                runOnUiThread { notice("Scan a fresh share code from Devices and sync.") }
                            }
                        }
                    }
                }
            } catch (_: Exception) {
                runOnUiThread {
                    if (current == generation) {
                        unlock.isEnabled = true
                        notice("Could not start Ranyar. Unlock to retry.")
                    }
                }
            }
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun showDashboard(url: String) {
        val page = url.substringBefore('#').also { this.page = it }
        val origin = page.removeSuffix("satellite/")
        val inputs = FileInputs("application/x-ranyar-" + UUID.randomUUID())
        fun ownPage(view: WebView) = !pickerLocked && web === view && view.url?.substringBefore('#') == page
        unlock.visibility = View.GONE
        web = WebView(this).apply {
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            settings.javaScriptEnabled = true
            settings.setSupportMultipleWindows(false)
            webViewClient = object : WebViewClient() {
                override fun onPageFinished(view: WebView, url: String) {
                    if (ownPage(view) && url.substringBefore('#') == page) {
                        view.evaluateJavascript(inputs.install, null)
                        view.evaluateJavascript(SystemBars.MARK, null)
                    }
                }
                // The page never navigates; an Artifact's frame moves only between its own files (ADR 0553).
                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) =
                    PageLoads.stops(request.url.toString(), origin, request.isForMainFrame)
                override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? {
                    if (PageLoads.loads(request.url.toString(), origin)) return null
                    return WebResourceResponse("text/plain", "utf-8", null)
                }
            }
            // No JavascriptInterface visible in untrusted Artifact frames.
            webChromeClient = object : WebChromeClient() {
                override fun onShowFileChooser(view: WebView, callback: ValueCallback<Array<Uri>>,
                                               params: FileChooserParams): Boolean {
                    if (!ownPage(view) || params.mode !in listOf(FileChooserParams.MODE_OPEN,
                            FileChooserParams.MODE_OPEN_MULTIPLE)) return false
                    val types = inputs.types(params.acceptTypes, MimeTypeMap.getSingleton()::getMimeTypeFromExtension)
                        ?: return false
                    picker.show(types, callback)
                    return true
                }

                override fun onJsPrompt(view: WebView, url: String, message: String, value: String?,
                                        result: JsPromptResult): Boolean {
                    val close = leaving[view]
                    if (close != null && message == PageClose.SAVED && url.substringBefore('#') == page) {
                        result.confirm("")
                        close.saved()
                    } else if (!ownPage(view) || url.substringBefore('#') != page) {
                        result.cancel()
                    } else if (message == "listen") {
                        echo.listen(result)
                    } else if (message == "speak" || message == "hush") {
                        if (message == "speak" && value != null) echo.speak(value) else echo.hush()
                        result.confirm("")
                    } else if (message == "scan") {
                        result.confirm("")
                        scanner.launch(ScanOptions().setDesiredBarcodeFormats(ScanOptions.QR_CODE)
                            .setOrientationLocked(false).setBeepEnabled(false).setPrompt("Scan the code on your laptop"))
                    } else if (message == "agent" && value != null) {
                        confirmAction(value, result)
                    } else if (message == "update") {
                        update(value, result)
                    } else if (message == "record" && value != null) {
                        record(value, result)
                    } else if (message == "theme") {
                        showBars(SystemBars.dark(value))
                        result.confirm("")
                    } else if (message == "stop-recording") {
                        startService(Intent(this@MainActivity, RecorderService::class.java).setAction(RecorderService.STOP))
                        result.confirm("")
                    } else result.cancel()
                    return true
                }
            }
            // Download on Recordings: a recording's audio, the only file the page saves (ADR 0562).
            setDownloadListener { address, _, disposition, mime, _ ->
                if (ownPage(this) && Downloads.saves(address, origin))
                    saveDownload(address, Downloads.name(disposition, URLUtil.guessFileName(address, disposition, mime)), mime)
            }
        }.also { frame.addView(it); it.loadUrl(url) }
    }

    /** Copies a download into Downloads on a thread of its own: an hour of audio must not hold up the recorder or alarms. */
    private fun saveDownload(address: String, name: String, mime: String?) {
        val app = applicationContext
        Thread({
            val saved = runCatching { Downloads.save(app, address, name, mime?.takeIf { it.isNotBlank() } ?: "audio/webm") }.isSuccess
            runOnUiThread { notice(if (saved) "Saved $name in Downloads." else "Could not save the audio. Try again.") }
        }, "istaryo-download").start()
    }

    /** The prompt is answered at once with a token, so the page goes on while Android
     * confirms and the action runs; its reply reaches the page under that token (ADR 0594). */
    private fun confirmAction(payload: String, result: JsPromptResult) {
        val op = runCatching { JSONObject(payload).getString("op") }.getOrNull()
        val body = runCatching { JSONObject(payload).getJSONObject("body") }.getOrNull()
        val title = when (op) {
            "answer" -> "Send this answer?"
            "message" -> "Send this message?"
            "prompt" -> "Send this prompt?"
            "stop" -> "Stop this run?"
            "cancel" -> "Stop this turn?"
            "start" -> "Start this session?"
            // The device keeps it on for the hours given, also while this phone is locked (ADR 0554).
            "automode" -> body?.takeIf { it.optBoolean("on") }?.let {
                val more = if (it.optBoolean("extend")) " more" else ""
                "Allow its agents' requests without asking for ${it.optInt("hours")} h$more?"
            } ?: "Turn off automode?"
            else -> return result.cancel()
        }
        val token = replies.ask()
        result.confirm(token)
        authenticate(title, {
            replies.confirmed(token)
            val act = Runnable {
                val response = try {
                    Satellite.python(this).callAttr("confirmed_action", payload).toString()
                } catch (_: Exception) {
                    """{"error":"Could not reach this agent."}"""
                }
                runOnUiThread { deliver(replies.reply(token, response)) }
            }
            // Off the shared executor: a start may wait up to 90 s for a device to begin the
            // session, and files up to 60 s to arrive (ADR 0596), while pairing, closing and unlock work queue there.
            val slow = op == "start" || (body?.optJSONArray("attachments")?.length() ?: 0) > 0
            if (slow) Thread(act, "istaryo-action").start() else Satellite.executor.execute(act)
        }, { deliver(replies.reply(token, null)) })
    }

    /** Runs a reply's script in the page that asked, and in no other. */
    private fun deliver(script: String?) {
        if (script != null) web?.takeIf { it.url?.substringBefore('#') == page }?.evaluateJavascript(script, null)
    }

    /** Push, updates and the reminders' alarm start with the first unlock: there is nothing to sync before pairing. */
    private fun unlocked() {
        Push.schedule(this)
        Updates.schedule(this)
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            notifications.launch(Manifest.permission.POST_NOTIFICATIONS)
        if (offerUpdate) Updates.offer(this)
        offerUpdate = false
        // Reminders ring as notifications (ADR 0524); set their alarm on each unlock.
        refreshAlarms()
    }

    private fun refreshAlarms() {
        val app = applicationContext
        Satellite.background.execute { runCatching { Alarms.refresh(app) } }
    }

    private fun update(action: String?, result: JsPromptResult) {
        when (action) {
            "check" -> Updates.checkNow(this)
            "install" -> Updates.offer(this)
        }
        result.confirm(Updates.status(this))
    }

    /** The page asked to record; the meeting's consent was confirmed there (ADR 0523). */
    private fun record(payload: String, result: JsPromptResult) {
        val request = runCatching { JSONObject(payload) }.getOrNull()
        if (request == null || !request.optBoolean("consent") || recordAsked != null) return result.cancel()
        val title = request.optString("title")
        val asked = title to result
        recordAsked = asked
        microphone.use { granted ->
            if (recordAsked !== asked) return@use
            recordAsked = null
            if (granted) startRecorder(title)
            result.confirm(if (granted) "" else "Allow the microphone to record a meeting.")
        }
    }

    // Started while the app is visible, as a microphone foreground service must be.
    private fun startRecorder(title: String) = startForegroundService(Intent(this, RecorderService::class.java)
        .setAction(RecorderService.START).putExtra(RecorderService.TITLE, title).putExtra(RecorderService.CONSENT, true))

    private fun notice(text: String) = Toast.makeText(this, text, Toast.LENGTH_LONG).show()

    companion object {
        const val OPEN = "open"
        const val UPDATE = "update"
    }
}

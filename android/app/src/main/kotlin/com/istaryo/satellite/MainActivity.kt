package com.istaryo.satellite

import android.Manifest
import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.Settings
import android.speech.SpeechRecognizer
import android.util.Log
import android.view.View
import android.view.ViewGroup
import android.view.WindowInsets
import android.view.WindowManager
import android.webkit.JsPromptResult
import android.webkit.MimeTypeMap
import android.webkit.RenderProcessGoneDetail
import android.webkit.URLUtil
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebChromeClient.FileChooserParams
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts.RequestPermission
import androidx.lifecycle.Lifecycle
import com.chaquo.python.PyObject
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import java.util.UUID
import org.json.JSONArray
import org.json.JSONObject

class MainActivity : ComponentActivity() {
    private val gate = Confirmation()
    private var dashboard: PyObject? = null
    private var web: WebView? = null
    // Pages already locked away that may still save a Note's last words (ADR 0593).
    private val leaving = mutableMapOf<WebView, PageClose>()
    private val main = Handler(Looper.getMainLooper())
    // The page's address without its fragment, and the agent actions it waits for.
    private var page: String? = null
    private val replies = AgentReplies()
    private var generation = 0
    // When the page last opened again after its process ended.
    private var reopened = 0L
    // A share code from the camera that waits for the dashboard, which pairs with it.
    private var scanned: String? = null
    private lateinit var frame: FrameLayout
    private lateinit var door: PinDoor
    // Back leaves a question asked over the open page, as Cancel does.
    private val back = object : OnBackPressedCallback(false) {
        override fun handleOnBackPressed() = door.cancel()
    }
    // The open page goes back itself while it said that it can (ADR 0695), so that Android shows the way out of Ranyar
    // only where Back takes it.
    private val pageBack = object : OnBackPressedCallback(false) {
        override fun handleOnBackPressed() {
            val view = web ?: return
            view.evaluateJavascript(PAGE_BACK) { left -> if (left == "true" && web === view && isEnabled) leave() }
        }

        /** The page had changed meanwhile: nothing is left to go back to in it. */
        private fun leave() {
            isEnabled = false
            onBackPressedDispatcher.onBackPressed()
        }
    }
    private var pageGoesBack = false
    // Of this window alone: Android can open Ranyar in a second one, as when its assistant is called over it.
    private var pageReached = false
    private val scanner = registerForActivityResult(ScanContract()) { scan ->
        scanned = scan.contents
        if (scan.originalIntent?.getBooleanExtra("MISSING_CAMERA_PERMISSION", false) == true)
            notice("Allow camera access to scan or enter the code by hand.")
        pairScanned()
    }
    // From a notification or the floating button: what to open after unlock (ADR 0513), and an update to offer.
    private val next = NextPage()
    // Where the visit after one to Android's own settings opens.
    private var returnTo: QuickAction? = null
    private var offerUpdate = false
    // A recording waiting for the microphone permission: its title and the page's prompt.
    private var recordAsked: Pair<String, JsPromptResult>? = null
    private val lights get() = (application as IstaryoApp).lights
    private val model get() = (application as IstaryoApp).model
    // Echo and recordings ask for the microphone through one request.
    private val microphone = Microphone(this)
    private val voice by lazy { Voice(this) }
    private val conversation by lazy {
        Conversation(OpenEars(this), voice.speaks(), { text, begins, then -> lights.hear(text, unlocked = true, begins, then) }, { ms, run -> main.postDelayed(run, ms) }, SystemClock::elapsedRealtime,
            { on -> keepScreenOn(on, "conversation") }, ::deliver)
    }
    private val dictation = Dictation(SystemRecognizer(this), microphone::use, { ms, run -> main.postDelayed(run, ms) },
        SystemClock::elapsedRealtime, { on -> keepScreenOn(on, "dictation") }, ::deliver)
    private val picker = AttachmentPicker(this)
    private var pickerLocked = false
    // The theme the page said it shows, for Android's bars; null until it does.
    private var pageDark: Boolean? = null
    // An alert due before the person allowed notifications stayed new (AlarmPlan.postEach): post it now.
    private val notifications = registerForActivityResult(RequestPermission()) { granted -> if (granted) refreshAlarms() }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        picker.clearAbandonedCaptures()
        take(intent)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        model.working = { on -> main.post { keepScreenOn(on, "model") } }
        frame = FrameLayout(this)
        frame.setOnApplyWindowInsetsListener { view, insets ->
            val area = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.ime() or
                WindowInsets.Type.displayCutout())
            view.setPadding(area.left, area.top, area.right, area.bottom)
            WindowInsets.CONSUMED
        }
        door = PinDoor(this, again = ::askToUnlock)
        onBackPressedDispatcher.addCallback(this, pageBack)
        onBackPressedDispatcher.addCallback(this, back)  // The later one goes first.
        // The lock lies over the page's frame, so nothing under it shows while it is up.
        setContentView(FrameLayout(this).apply {
            addView(frame)
            addView(door.lock)
        })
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
        val quick = QuickAction.take(intent)
        (quick ?: PushNotice.validTarget(intent.getStringExtra(OPEN)))?.let { open ->
            val view = web?.takeUnless { pickerLocked }
            if (view != null) view.evaluateJavascript("location.hash = ${JSONObject.quote("open=$open")}", null)
            else if (quick != null) next.quick(quick)
            else next.notified(open)
        }
        if (intent.getBooleanExtra(UPDATE, false)) {
            if (web != null && !pickerLocked) Updates.offer(this) else offerUpdate = true
        }
        // Also after a tap on the short line, which stood for it (ADR 0694).
        if (intent.hasExtra(NOTICE))
            app.needs.cancel(setOf(NoticeId(intent.getStringExtra(NOTICE_TAG) ?: Push.NOTICE, intent.getIntExtra(NOTICE, 0))))
        intent.removeExtra(NOTICE)
        intent.removeExtra(OPEN)
        intent.removeExtra(UPDATE)
    }

    override fun onStart() {
        super.onStart()
        askToUnlock()
    }

    /** Coming to Ranyar takes the PIN each time (ADR 0623); it still counts after Ranyar's own camera. */
    private fun askToUnlock() {
        val opens = if (pickerLocked) ::returnToPicker else ::open
        if (door.open) return opens()
        showLock(LockScreen.State.LOCKED)
        val accept = gate.request(opens) ?: return
        door.ask { accept() }
    }

    override fun onStop() {
        generation++
        gate.cancel()
        recordAsked = null
        next.left()
        returnTo?.let { next.quick(it.target) }
        returnTo = null
        microphone.cancel()
        door.stop()
        back.isEnabled = false
        conversation.end(null)
        voice.close()
        dictation.close("Dictation stopped when you left Ranyar.")
        stopService(Intent(this, SyncService::class.java))
        // What waited until now was there to see, and the floating button counts from here.
        if (web != null && !pickerLocked) Orb.looked(this)
        // A file callback belongs to this WebView. Keep it hidden and deny the
        // page's requests until a fresh unlock. A second stop closes it normally.
        if (picker.choices.active && !pickerLocked && !isFinishing) {
            pickerLocked = true
            picker.choices.suspendResult()
            replies.suspend()
            dashboard?.put("locked", true)
            web?.visibility = View.INVISIBLE
            web?.onPause()
            showLock(LockScreen.State.LOCKED)
        } else closeDashboard()
        super.onStop()
    }

    private fun returnToPicker() {
        startSync()
        dashboard?.put("locked", false)
        pickerLocked = false
        web?.onResume()
        web?.visibility = View.VISIBLE
        hideLock()
        picker.choices.resumeResult()
        replies.resume().forEach(::deliver)
        next.take()?.let { web?.evaluateJavascript("location.hash = ${JSONObject.quote("open=$it")}", null) }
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
        Satellite.background.execute { model.close() }  // The model's memory comes back once Chat is gone.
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
        pageDark = null
        pageGoesBack = false
        showLock(LockScreen.State.LOCKED)
    }

    /** The process that drew [view] is gone: the page opens again, or waits for a tap when that happened just now. */
    private fun reopen(view: WebView) {
        if (web !== view) return  // It is closing already.
        val before = reopened
        reopened = SystemClock.elapsedRealtime()
        generation++
        gate.cancel()
        door.stop()
        back.isEnabled = false
        conversation.end(null)
        dictation.close("Dictation stopped because Ranyar's page had to open again.")
        closeDashboard()
        if (!lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) return  // [onStart] opens it.
        if (before != 0L && reopened - before < REOPEN_MS) showLock(LockScreen.State.FAILED) else askToUnlock()
    }

    private fun showLock(state: LockScreen.State) {
        door.lock.show(state)
        app.pageOpen = false
        reachPage(false)
        showBars(null)
    }

    private fun hideLock() {
        door.lock.hide()
        app.pageOpen = true
        reachPage(true)
        showBars(pageDark)
    }

    /** Keys, TalkBack and Back reach the page only while no lock lies over it. */
    private fun reachPage(reach: Boolean) {
        pageReached = reach
        pageBack.isEnabled = reach && pageGoesBack
        frame.importantForAccessibility = if (reach) View.IMPORTANT_FOR_ACCESSIBILITY_AUTO
            else View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS
        frame.descendantFocusability = if (reach) ViewGroup.FOCUS_BEFORE_DESCENDANTS else ViewGroup.FOCUS_BLOCK_DESCENDANTS
    }

    override fun onDestroy() {
        if (pickerLocked) closeDashboard()
        model.working = {}
        super.onDestroy()
    }

    /** The PIN over the open page, which goes on behind the lock and shows again whatever the answer. */
    private fun askOverPage(reason: String?, change: Boolean, allowed: () -> Unit, denied: () -> Unit) {
        val accept = gate.request(allowed) ?: return denied()
        dictation.stop(why = "Dictation stopped while Ranyar asked for your PIN.")
        window.insetsController?.hide(WindowInsets.Type.ime())
        showLock(LockScreen.State.LOCKED)
        back.isEnabled = true
        door.ask(reason, cancel = true, change) { passed ->
            back.isEnabled = false
            hideLock()
            web?.requestFocus()
            if (passed) accept() else {
                gate.cancel()
                denied()
            }
        }
    }

    /** An action on a laptop's agent, which can run commands there: at once while the last PIN counts. [words]: it is to
     * count there as the person's own, which takes a newer PIN than one that a longer time still covers (ADR 0693).
     * [allowed] gets how long ago the PIN was entered. */
    private fun confirm(title: String, words: Boolean, allowed: (Long?) -> Unit, denied: () -> Unit) {
        if (door.covers(words)) return allowed(door.age)
        val reason = if (door.open) title + "\n" + getString(R.string.words_pin) else title
        askOverPage(reason, false, { allowed(0) }, denied)
    }

    /** Sync while Ranyar shows. Not startForegroundService: Android ends the app when a service started that
     * way is stopped before it is up, as leaving right after the unlock does. The app is on screen here, so it may start it plainly. */
    private fun startSync() = startService(Intent(this, SyncService::class.java))

    private fun open() {
        showLock(LockScreen.State.OPENING)
        startSync()
        val current = generation
        Satellite.executor.execute {
            try {
                val server = Satellite.python(this).callAttr("open_dashboard", DashboardAssets(assets),
                    CloudKeys(applicationContext), PageSize.real(resources.displayMetrics), model)
                val url = server.callAttr("url").toString()
                runOnUiThread {
                    if (current != generation) {
                        Satellite.executor.execute { server.callAttr("close") }
                    } else {
                        dashboard = server
                        // Asked with "Listen Echo" while Ranyar was locked: its answer comes first.
                        if (ListenEcho.asked.waits) next.quick(QuickAction.TALK.target)
                        showDashboard(url + (next.take()?.let { "&open=$it" } ?: ""))
                        unlocked()
                        pairScanned()
                    }
                }
            } catch (_: Exception) {
                runOnUiThread {
                    if (current == generation) {
                        showLock(LockScreen.State.FAILED)
                    }
                }
            }
        }
    }

    /** Android hands over the scan after [onStart], and while the PIN counts Ranyar is already opening by then:
     * whichever of the code and the dashboard comes last starts the pairing. */
    private fun pairScanned() {
        val server = dashboard?.takeUnless { pickerLocked } ?: return
        val code = scanned ?: return
        scanned = null
        Satellite.executor.execute {
            try {
                server["pairing"]!!.callAttr("start", code)
            } catch (_: Exception) {
                runOnUiThread { notice("Scan a fresh share code from Devices and sync.") }
            }
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun showDashboard(url: String) {
        val page = url.substringBefore('#').also { this.page = it }
        val origin = page.removeSuffix("satellite/")
        val inputs = FileInputs("application/x-ranyar-" + UUID.randomUUID())
        fun ownPage(view: WebView) = !pickerLocked && web === view && view.url?.substringBefore('#') == page
        hideLock()
        web = WebView(this).apply {
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            settings.javaScriptEnabled = true
            settings.useWideViewPort = true  // The page's viewport tag sets its scale (ADR 0617).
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
                // Unanswered, it ends the whole app, and a recording with it.
                override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
                    Log.w("Istaryo", "The page's process ended: ${if (detail.didCrash()) "it crashed" else "Android took its memory"}")
                    reopen(view)
                    return true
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
                    } else if (message == "talk") {
                        talk(value, result)
                    } else if (message == "talk-say" && value != null) {
                        result.confirm("")
                        val part = JSONObject(value)
                        conversation.say(part.getInt("number"), part.getString("text"), part.getBoolean("last"))
                    } else if (message == "open-link") {
                        result.confirm(openLink(value))
                    } else if (message == "dictate") {
                        dictate(result)
                    } else if (message == "stop-dictation" && value != null) {
                        result.confirm("")
                        dictation.stop(value)
                    } else if (message == "scan") {
                        result.confirm("")
                        scanner.launch(ScanOptions().setDesiredBarcodeFormats(ScanOptions.QR_CODE)
                            .setOrientationLocked(false).setBeepEnabled(false).setPrompt("Scan the code on your laptop"))
                    } else if (message == "agent" && value != null) {
                        confirmAction(value, result)
                    } else if (message == "update") {
                        update(value, result)
                    } else if (message == "pin") {
                        result.confirm(pinCard(value))
                    } else if (message == "floating-button") {
                        result.confirm(floatingButton(value))
                    } else if (message == "lights") {
                        if (value == "connect") startActivity(Intent(this@MainActivity, LightsActivity::class.java))
                        result.confirm(lights.card(value))
                    } else if (message == "listen-echo") {
                        result.confirm(listenEcho(value))
                    } else if (message == "echo-place") {
                        result.confirm(EchoPlace.card(this@MainActivity, value))
                    } else if (message == "model") {
                        result.confirm(model.card(value))
                    } else if (message == "voices") {
                        result.confirm(app.voices.card(value))
                    } else if (message == "looked-at" && value != null) {
                        // An Artifact, as a notification's target names it: the next visitor's Comment on it is told again (ADR 0700).
                        app.needs.cancel(setOf(PushNotice.commentsOn(value)))
                        result.confirm("")
                    } else if (message == "record" && value != null) {
                        record(value, result)
                    } else if (message == "theme") {
                        pageDark = SystemBars.dark(value)
                        showBars(pageDark)
                        result.confirm("")
                    } else if (message == "back") {
                        pageGoesBack = value == "on"
                        pageBack.isEnabled = pageGoesBack && pageReached
                        result.confirm("")
                    } else if (message == "stop-recording") {
                        startService(Intent(this@MainActivity, RecorderService::class.java).setAction(RecorderService.STOP))
                        result.confirm("")
                    } else if (message == "share-link") {
                        result.confirm(shareLink(value))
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

    /** Start is answered at once with a token, and what is said reaches the page under it. */
    private fun talk(action: String?, result: JsPromptResult) {
        if (action != "start") {
            result.confirm("")
            when (action) {
                "tap" -> conversation.tap()
                "mute", "unmute" -> conversation.mute(action == "mute")
                "end" -> conversation.end(null)
            }
            return
        }
        val refusal = if (dictation.active) "Stop dictation before you talk to Echo."
            else if (RecorderService.holdsMicrophone) "Stop the recording before you talk to Echo." else null
        if (refusal != null) return result.confirm(JSONObject().put("error", refusal).toString())
        val token = UUID.randomUUID().toString()
        // Asked aloud before Ranyar was unlocked.
        val first = ListenEcho.asked.take()
        voice.prepare()
        result.confirm(JSONObject().put("token", token).put("look", Look.chosen(this).id).toString())
        microphone.use { granted ->
            conversation.start(token, first?.question, first?.said)
            if (!granted) conversation.end(Speech.problem(SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS))
        }
    }

    /** Answered at once, so the page stays usable: each phrase, and the end, reaches it under the token (ADR 0628). */
    private fun dictate(result: JsPromptResult) {
        val token = UUID.randomUUID().toString()
        result.confirm(token)
        conversation.end(null)
        dictation.start(token, if (RecorderService.holdsMicrophone) "Stop the recording before dictating." else null)
    }

    // Dictation and the model on this device each keep the screen on while they work.
    private val keepingOn = mutableSetOf<String>()
    private fun keepScreenOn(on: Boolean, why: String) {
        if (on) keepingOn += why else keepingOn -= why
        if (keepingOn.isEmpty()) window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        else window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
    }

    /** Copies a download into Downloads on a thread of its own: an hour of audio must not hold up the recorder or alarms. */
    private fun saveDownload(address: String, name: String, mime: String?) {
        val app = applicationContext
        Thread({
            val saved = runCatching { Downloads.save(app, address, name, mime?.takeIf { it.isNotBlank() } ?: "audio/webm") }.isSuccess
            runOnUiThread { notice(if (saved) "Saved $name in Downloads." else "Could not save the audio. Try again.") }
        }, "istaryo-download").start()
    }

    /** Share on a link held down (ADR 0627): the person picks the app in Android's share sheet. What stopped it, or nothing. */
    private fun shareLink(address: String?): String {
        if (address == null || !PageLoads.shares(address)) return "Ranyar cannot share this link"
        startActivity(Intent.createChooser(Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, address), null))
        return ""
    }

    /** The prompt is answered at once with a token, so the page goes on while the person
     * confirms and the action runs; its reply reaches the page under that token (ADR 0594). */
    private fun confirmAction(payload: String, result: JsPromptResult) {
        val op = runCatching { JSONObject(payload).getString("op") }.getOrNull()
        // The page can only make Android ask sooner by it: what the laptop takes as the person's own goes by the PIN's age.
        val words = runCatching { JSONObject(payload).getBoolean("own") }.getOrDefault(false)
        val body = runCatching { JSONObject(payload).getJSONObject("body") }.getOrNull()
        AgentActions.ON_LAPTOP[op.orEmpty()]?.let { return askLaptop(it, payload, result) }
        // It says how many files go with a message (ADR 0602).
        val title = AgentActions.title(op, body) ?: return result.cancel()
        val token = replies.ask()
        result.confirm(token)
        confirm(title, words, { pinAge ->
            replies.confirmed(token)
            val lasts = app.pin.minutes * 60_000L
            val act = Runnable {
                val response = try {
                    // The PIN's age comes from here, never from the page: only it says that a PIN counts (ADR 0629).
                    Satellite.python(this).callAttr("confirmed_action", payload, pinAge, lasts).toString()
                } catch (_: Exception) {
                    """{"error":"Could not reach this agent."}"""
                }
                runOnUiThread { deliver(replies.reply(token, response)) }
            }
            if (AgentActions.slow(op, body)) Thread(act, "istaryo-action").start() else Satellite.executor.execute(act)
        }, { deliver(replies.reply(token, null)) })
    }

    /** It takes the PIN by what the laptop says it does there, which the page has no say in (ADRs 0701, 0711). */
    private fun askLaptop(function: String, payload: String, result: JsPromptResult) {
        val token = replies.ask()
        result.confirm(token)
        val asked = generation
        AgentActions.onLaptop(door.covers(words = false), send = { confirmed, answer ->
            if (confirmed) replies.confirmed(token)
            // A laptop may take seconds to answer, twice; pairing and closing go on meanwhile.
            Thread({
                val response = try {
                    Satellite.python(this).callAttr(function, payload, confirmed).toString()
                } catch (_: Exception) {
                    """{"error":"Could not ask the laptop. Try again."}"""
                }
                runOnUiThread { answer(response) }
            }, "istaryo-laptop").start()
        }, pin = { words, allowed, denied ->
            // The person may have left meanwhile, and nothing asks for the PIN over a page that is gone.
            if (asked != generation || pickerLocked) denied() else confirm(words, false, { allowed() }, denied)
        }, reply = { deliver(replies.reply(token, it)) })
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

    /** The PIN card in Settings: has Android change it, or choose how many minutes one entry counts. The page only asks:
     * [AppPin] keeps the choice, and a longer one waits for the PIN, which `asking` tells the page to wait for. */
    private fun pinCard(action: String?): String {
        if (action == "change") askOverPage(null, true, { notice(getString(R.string.pin_changed)) }, {})
        action?.toIntOrNull()?.let { minutes ->
            app.pin.choose(minutes) { then -> askOverPage(getString(R.string.longer_pin, TimerOrder(minutes * 60).spoken()), false, then, {}) }
            val lasts = app.pin.minutes * 60_000L
            Satellite.executor.execute {
                // A message that waits for its laptop is no longer covered than the PIN it was sent under.
                runCatching { Satellite.python(this).callAttr("pin_counts", lasts) }
                    .onFailure { Log.w("Istaryo", "Waiting messages did not hear how long a PIN counts (${it.javaClass.simpleName})") }
            }
        }
        return JSONObject().put("minutes", app.pin.minutes).put("choices", JSONArray(AppPin.CHOICES)).put("asking", door.asks).toString()
    }

    /** The Floating button card in Settings: turns it on or off, and says whether Android lets it show. */
    private fun floatingButton(action: String?): String {
        if (action == "on" || action == "off") Orb.turn(this, action == "on")
        if (!Orb.allowed(this) && (action == "on" || action == "allow")) {
            Orb.start(this, asked = true)
            openFromEcho(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.fromParts("package", packageName, null)),
                "Android offers no setting for it on this device.")
        }
        return JSONObject().put("on", Orb.on(this)).put("allowed", Orb.allowed(this)).toString()
    }

    /** The Listen Echo card in Settings: turns it on or off, asks for the microphone, and opens Android's own list of assistants. */
    private fun listenEcho(action: String?): String {
        if (action == "on" || action == "off") ListenEcho.turn(this, action == "on")
        if (action == "on" || action == "microphone") microphone.use { ListenEchoService.follow() }
        if (action == "assistant") openFromEcho(Intent(Settings.ACTION_VOICE_INPUT_SETTINGS), "Android offers no choice of assistant on this device.")
        return ListenEcho.card(this)
    }

    /** One of Android's own settings, asked for in Echo's part of Ranyar's, which the way back opens again. */
    private fun openFromEcho(setting: Intent, missing: String) = try {
        startActivity(setting)
        returnTo = QuickAction.ECHO
    } catch (_: ActivityNotFoundException) {
        notice(missing)
    }

    private fun update(action: String?, result: JsPromptResult) {
        when (action) {
            "check" -> Updates.checkNow(this)
            "install" -> Updates.offer(this)
        }
        result.confirm(Updates.status(this))
    }

    /** A web link the person tapped, in Android's browser; what stopped it, or nothing. The page itself never navigates (ADR 0553). */
    private fun openLink(address: String?): String {
        if (!PageLoads.leaves(address)) return "Ranyar cannot open this link"
        return try {
            startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(address)).addCategory(Intent.CATEGORY_BROWSABLE)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            ""
        } catch (_: ActivityNotFoundException) {
            "No app on this device opens web links"
        }
    }

    /** The page asked to record; the meeting's consent was confirmed there (ADR 0523). */
    private fun record(payload: String, result: JsPromptResult) {
        val request = runCatching { JSONObject(payload) }.getOrNull()
        if (request == null || !request.optBoolean("consent") || recordAsked != null) return result.cancel()
        if (dictation.active) return result.confirm("Stop dictation before you record a meeting.")
        conversation.end(null)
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
        /** Whether the page left Back alone, having nothing to go back to. */
        private const val PAGE_BACK = "dispatchEvent(new Event('ranyar-back',{cancelable:true}))"
        const val UPDATE = "update"
        /** The notification that opened Ranyar, which goes with that. */
        const val NOTICE = "notice"
        const val NOTICE_TAG = "notice-tag"
        /** A page that ends twice within this time would only end again. */
        private const val REOPEN_MS = 30_000L
    }
}

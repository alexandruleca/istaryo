package com.istaryo.satellite

import android.annotation.SuppressLint
import android.app.KeyguardManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.graphics.Color
import android.graphics.Rect
import android.graphics.Region
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.os.SystemClock
import android.service.voice.VoiceInteractionSession
import android.view.View
import android.view.WindowInsets
import android.view.WindowManager
import android.webkit.JsPromptResult
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import java.io.ByteArrayInputStream
import java.util.UUID
import org.json.JSONArray
import org.json.JSONObject

/** Echo over the app in use (ADR 0652), in the window Android gives its assistant: the app under it goes on, and can
 * be touched wherever Echo does not cover it. Its page comes out of the APK and holds no credential: without Ranyar's
 * PIN, Echo changes the lights and sets timers, and [EchoAnswers] is asked only while the PIN counts. */
internal class EchoSession(context: Context) : VoiceInteractionSession(context) {
    private val app = context.applicationContext as IstaryoApp
    private val main = Handler(Looper.getMainLooper())
    private val voice by lazy { Voice(context) }
    private val answers by lazy { EchoAnswers(context, app.echoTalk, ::deliver) }
    private val conversation by lazy {
        Conversation(OpenEars(context), voice.speaks(), ::order, { ms, run -> main.postDelayed(run, ms) },
            SystemClock::elapsedRealtime, ::stayOn, ::deliver, QUIET_MS)
    }
    private lateinit var frame: FrameLayout
    private lateinit var door: PinDoor
    private var web: WebView? = null
    private var place = EchoPlace.CARD
    // The page asked for a conversation under this token.
    private var token: String? = null
    // The question that waits for the PIN.
    private var kept: String? = null
    // The one it was entered for: answered also where the PIN is asked every time, so that no entry outlasts it.
    private var passed: String? = null
    // The page wanted to close while the person entered it.
    private var late = false
    // Nobody finds an answer, or a PIN that still counts, on a screen that was dark. Android may show its lock screen only later.
    private val dark = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) = hide()
    }
    // Where the page shows something, in the window's pixels: Beside leaves the rest to the app under it.
    private val covered = Region()

    /** Android calls it once, when the window has been made. */
    override fun onCreateContentView(): View {
        window.window?.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        // "Forgot PIN" and a first PIN need an activity to prove the person: Ranyar's own.
        door = PinDoor(context, elsewhere = { openRanyar(QuickAction.TALK) })
        frame = FrameLayout(context).apply {
            addView(door.lock)
            setOnApplyWindowInsetsListener { view, insets ->
                val area = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout())
                view.setPadding(area.left, area.top, area.right, area.bottom)
                WindowInsets.CONSUMED
            }
        }
        door.lock.hide()
        return frame
    }

    override fun onPrepareShow(args: Bundle?, showFlags: Int) {
        super.onPrepareShow(args, showFlags)
        setUiEnabled(fits(context))
    }

    override fun onShow(args: Bundle?, showFlags: Int) {
        super.onShow(args, showFlags)
        if (!fits(context)) return openRanyar(QuickAction.TALK)
        shown = this
        OrbService.follow(ranyarShows = true)
        if (web == null) load() else begin()
    }

    override fun onHide() {
        super.onHide()
        close()
    }

    override fun onLockscreenShown() = hide()

    /** Android may end a session that still shows. */
    override fun onDestroy() {
        close()
        super.onDestroy()
    }

    private fun close() {
        val view = web ?: return  // Ranyar opened instead, or it is closed already.
        web = null
        shown = null
        late = false
        context.unregisterReceiver(dark)
        token = null
        kept = null
        passed = null
        conversation.end(null)
        voice.close()
        answers.close()
        door.stop()
        door.lock.hide()
        frame.removeView(view)
        view.destroy()
        if (app.screen.visible) return
        // As when the person leaves Ranyar (ADR 0623). For Echo the PIN goes on counting (ADR 0659).
        app.pin.leave()
        OrbService.follow(ranyarShows = false)
        Satellite.background.execute { app.model.close() }
    }

    override fun onComputeInsets(outInsets: Insets) {
        super.onComputeInsets(outInsets)
        if (place != EchoPlace.BESIDE || door.asks) return
        outInsets.touchableInsets = Insets.TOUCHABLE_INSETS_REGION
        outInsets.touchableRegion.set(covered)
    }

    override fun onBackPressed() {
        if (door.asks) door.cancel() else super.onBackPressed()
    }

    /** Begins to talk, once the page is there and the question is: [ListenEchoService] may still be hearing it. */
    private fun begin() {
        val token = token ?: return
        if (door.asks) return
        val first = ListenEcho.asked.take()
        when {
            conversation.active -> if (first != null) conversation.ask(first.question, first.said)
            first != null || !ListenEchoService.expects -> conversation.start(token, first?.question, first?.said)
        }
    }

    /** What Echo does without the PIN (ADR 0647), and music while the PIN counts (ADR 0655). */
    private fun order(text: String, begins: () -> Boolean, then: (String?) -> Unit) {
        if (EchoTalk.over(text)) {
            app.echoTalk.clear()
            return then("All right, a new conversation.")
        }
        app.lights.hear(text, unlocked = mayAnswer(text), begins) { said ->
            val done = said ?: TimerOrder.of(text)?.set(context)
            if (done != null) passed = null
            then(done)
        }
    }

    /** Whether the PIN counts, or was just entered for this [question]. */
    private fun mayAnswer(question: String): Boolean {
        if (question != passed) passed = null
        return door.openForEcho || passed != null
    }

    private fun openRanyar(action: QuickAction) {
        kept?.let(ListenEcho.asked::keep)
        startAssistantActivity(QuickAction.intent(context, action))
        hide()
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun load() {
        place = EchoPlace.chosen(context)
        covered.setEmpty()
        frame.setBackgroundColor(if (place == EchoPlace.STAGE) STAGE else Color.TRANSPARENT)
        val scale = PageSize.real(context.resources.displayMetrics)
        val assets = DashboardAssets(context.assets)
        context.registerReceiver(dark, IntentFilter(Intent.ACTION_SCREEN_OFF))
        answers.open()
        web = WebView(context).apply {
            setBackgroundColor(Color.TRANSPARENT)
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            settings.javaScriptEnabled = true
            settings.useWideViewPort = true  // The page's viewport tag sets its scale (ADR 0617).
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = true
                // Nothing the page asks for leaves the APK.
                override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
                    val file = EchoFile.of(request.url.toString())
                    val data = file?.let { assets.read(it.path) } ?: return WebResourceResponse("text/plain", "utf-8", 404, "Not found", emptyMap(), null)
                    return WebResourceResponse(file.mime, "utf-8", 200, "OK", EchoFile.HEADERS, ByteArrayInputStream(file.sized(data, scale)))
                }
                // Unanswered, it ends the whole app, and a recording with it.
                override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
                    if (web === view) hide()
                    return true
                }
            }
            webChromeClient = object : WebChromeClient() {
                override fun onJsPrompt(view: WebView, url: String, message: String, value: String?, result: JsPromptResult): Boolean {
                    if (web !== view) result.cancel() else {
                        val answer = asked(message, value)
                        // Closing the window ends the page, which then waits for no answer.
                        if (answer != null) result.confirm(answer) else result.cancel()
                    }
                    return true
                }
            }
        }.also {
            frame.addView(it, 0, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT))
            it.loadUrl(EchoFile.PAGE)
        }
    }

    /** The page's prompts; null for one it does not know. */
    private fun asked(message: String, value: String?): String? {
        when (message) {
            "talk" -> return talk(value)
            "talk-say" -> JSONObject(value ?: return null).let {
                conversation.say(it.getInt("number"), it.getString("text"), it.getBoolean("last"))
            }
            "echo-ask" -> JSONObject(value ?: return null).let {
                val question = it.getString("question")
                if (!mayAnswer(question)) {
                    kept = question
                    return "locked"
                }
                passed = null
                answers.ask(it.getInt("number"), question)
            }
            "echo-stop" -> answers.stop()
            "echo-unlock" -> main.post(::unlock)
            "echo-area" -> cover(JSONArray(value ?: return null))
            "echo-type" -> main.post { openRanyar(QuickAction.ASK) }
            "echo-close" -> main.post { if (door.asks) late = true else hide() }
            else -> return null
        }
        return ""
    }

    private fun talk(action: String?): String {
        when (action) {
            "start" -> {
                if (RecorderService.holdsMicrophone) return JSONObject().put("error", "Stop the recording before you talk to Echo.").toString()
                token = UUID.randomUUID().toString()
                main.post(::begin)
                voice.prepare()
                return JSONObject().put("token", token).put("place", place.id).put("look", Look.chosen(context).id)
                    .put("last", app.echoTalk.last() ?: JSONObject.NULL).toString()
            }
            "tap" -> conversation.tap()
            "mute", "unmute" -> conversation.mute(action == "mute")
            "end" -> conversation.end(null)
        }
        return ""
    }

    /** The PIN over the window, then the question that waited for it. */
    private fun unlock() {
        if (!app.pin.isSet) return openRanyar(QuickAction.TALK)
        val muted = conversation.muted
        conversation.mute(true)
        web?.visibility = View.INVISIBLE
        val minutes = app.pin.minutes
        val why = if (minutes == 0) context.getString(R.string.echo_pin_once)
            else context.getString(R.string.echo_pin, TimerOrder(minutes * 60).spoken())
        door.ask(why, cancel = true) { right ->
            if (late && !right) return@ask hide()
            late = false
            door.lock.hide()
            web?.visibility = View.VISIBLE
            conversation.mute(muted)
            val question = kept
            if (right && question != null) {
                kept = null
                passed = question
                conversation.ask(question)
            }
        }
    }

    private fun cover(areas: JSONArray) {
        val view = web ?: return
        val corner = IntArray(2).also(view::getLocationInWindow)
        covered.setEmpty()
        for (i in 0 until areas.length()) areas.getJSONArray(i).let {
            covered.union(Rect(it.getInt(0), it.getInt(1), it.getInt(2), it.getInt(3)).apply { offset(corner[0], corner[1]) })
        }
        frame.requestLayout()  // Android asks for the insets again.
    }

    private fun stayOn(on: Boolean) {
        val flag = WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON
        window.window?.run { if (on) addFlags(flag) else clearFlags(flag) }
    }

    private fun deliver(script: String) {
        web?.evaluateJavascript(script, null)
    }

    companion object {
        /** Nobody speaks for this long: the window closes. */
        private const val QUIET_MS = 10_000L
        // As the page's own edge (satellite/echo/echo.css).
        private const val STAGE = 0xFC04090D.toInt()

        /** The window that shows now. */
        private var shown: EchoSession? = null

        /** Whether Echo can show over the app in use: the person looks at an unlocked screen that is not Ranyar's own. */
        fun fits(context: Context) = !(context.applicationContext as IstaryoApp).screen.visible && ListenEcho.microphone(context) &&
            context.getSystemService(PowerManager::class.java).isInteractive && !context.getSystemService(KeyguardManager::class.java).isKeyguardLocked

        /** The question came, or [ListenEchoService] waits for it no more. */
        fun go() { shown?.begin() }

        /** The person called Echo and wants nothing. */
        fun leave() { shown?.run { if (!conversation.active) hide() } }
    }
}

/** A file of the APK as the page of [EchoSession] asks for it. */
internal data class EchoFile(val path: String, val mime: String) {
    /** The page at the size of Ranyar's own (satellite_http.py's `sized`). */
    fun sized(data: ByteArray, scale: Double): ByteArray =
        if (path != INDEX) data else data.toString(Charsets.UTF_8).replaceFirst(VIEWPORT + "1", VIEWPORT + scale).toByteArray()

    companion object {
        // An address that no network has.
        private const val ORIGIN = "https://echo.invalid/"
        const val PAGE = ORIGIN + "satellite/echo/"
        private const val INDEX = "satellite/echo/index.html"
        private const val VIEWPORT = "name=\"viewport\" content=\"width=device-width, initial-scale="
        private val FILES = Regex("_next/static/[-a-zA-Z0-9._/]+|models/imprint-[a-z]+\\.glb")
        private val TYPES = mapOf("html" to "text/html", "js" to "text/javascript", "css" to "text/css", "woff2" to "font/woff2", "ttf" to "font/ttf",
            "json" to "application/json", "glb" to "model/gltf-binary", "wasm" to "application/wasm", "svg" to "image/svg+xml", "png" to "image/png")
        val HEADERS = mapOf("Cache-Control" to "no-store", "Referrer-Policy" to "no-referrer", "X-Content-Type-Options" to "nosniff",
            "Content-Security-Policy" to "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; font-src 'self'; " +
                "connect-src 'self' blob:; img-src 'self' data: blob:; base-uri 'none'; form-action 'none'")

        fun of(url: String): EchoFile? {
            if (url.substringBefore('#') == PAGE) return EchoFile(INDEX, "text/html")
            val path = url.removePrefix(ORIGIN).substringBefore('?')
            if (path == url || !FILES.matches(path) || ".." in path) return null
            return EchoFile(path, TYPES[path.substringAfterLast('.')] ?: "application/octet-stream")
        }
    }
}

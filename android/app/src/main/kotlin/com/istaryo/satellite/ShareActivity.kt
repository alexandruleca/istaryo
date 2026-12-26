package com.istaryo.satellite

import android.app.Activity
import android.content.Intent
import android.graphics.drawable.ColorDrawable
import android.os.Bundle
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowManager
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import org.json.JSONObject

/** The Share target for a URL or text (ACTION_SEND text/plain). Any app may
 * start it, so the person reads each share and taps Send before it is kept, also
 * where the last PIN still counts, beside an open Ranyar (ADR 0623). It then goes to the home
 * device's ingest, or waits on the phone until one is online (ADR 0512). */
class ShareActivity : Activity() {
    private lateinit var door: PinDoor
    // The share its PIN is asked for.
    private var asked: String? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        val text = Shared.text(intent.action, intent.type, intent.getCharSequenceExtra(Intent.EXTRA_TEXT))
            ?: return done("Share a link or some text with Istaryo.")
        door = PinDoor(this)
        ask(text)
    }

    private fun label(size: Float, text: CharSequence) = TextView(this).apply {
        setTextSize(TypedValue.COMPLEX_UNIT_SP, size)
        this.text = text
    }

    private fun button(text: Int, tap: () -> Unit) = Button(this, null, android.R.attr.buttonBarButtonStyle).apply {
        setText(text)
        setOnClickListener { tap() }
    }

    private fun page(vararg views: View) = setContentView(LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        val side = Math.round(24 * resources.displayMetrics.density)
        setPadding(side, side, side, side / 2)
        for (view in views) addView(view, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { bottomMargin = side / 2 })
    })

    private fun ask(text: String) {
        val send = button(R.string.share_send) { if (door.open) send(text) else enterPin(text) }
        // An app that opens this under a finger already on its way down, or lies over it, gets no tap out of it.
        send.filterTouchesWhenObscured = true
        send.isEnabled = false
        send.postDelayed({ send.isEnabled = true }, 700)
        page(label(20f, getString(R.string.share_confirm)), label(15f, Shared.preview(text)), LinearLayout(this).apply {
            gravity = Gravity.END
            addView(button(android.R.string.cancel, ::finish))
            addView(send)
        })
    }

    /** The lock screen over the whole window; the right PIN sends what the person just tapped Send for. */
    private fun enterPin(text: String) {
        asked = text
        window.setBackgroundDrawable(ColorDrawable(SystemBars.background(SystemBars.night(resources.configuration.uiMode))))
        window.setLayout(MATCH_PARENT, MATCH_PARENT)
        setContentView(door.lock)
        door.ask(getString(R.string.share_confirm), cancel = true) { passed ->
            door.leave()  // It was for this share: Ranyar opened while it is on its way asks for itself.
            if (passed) send(text) else finish()
        }
    }

    /** Leaving ends this activity, but it outlives the screen going off, which stops the question: ask again. */
    override fun onStart() {
        super.onStart()
        asked?.let(::enterPin)
    }

    override fun onStop() {
        if (::door.isInitialized) door.stop()
        super.onStop()
    }

    /** Off the shared executor: sync may need up to 20 s to reach the laptop. */
    private fun send(text: String) {
        asked = null
        page(label(15f, getString(R.string.share_sending)))
        val app = applicationContext
        Thread({
            val message = try {
                val result = JSONObject(Satellite.python(app).callAttr("share", text).toString())
                Shared.outcome(result.optString("state"), result.optString("device"), result.optString("error"))
            } catch (_: Exception) {
                "Could not keep this share. Open Ranyar and try again."
            }
            runOnUiThread { done(message) }
        }, "share").start()
    }

    private fun done(message: String) {
        Toast.makeText(applicationContext, message, Toast.LENGTH_LONG).show()
        finish()
    }
}

internal object Shared {
    const val LIMIT = 1_000_000

    /** The shared text, or null for anything but a non-empty ACTION_SEND text/plain. */
    fun text(action: String?, type: String?, text: CharSequence?): String? {
        if (action != Intent.ACTION_SEND || type?.startsWith("text/plain") != true) return null
        return text?.toString()?.trim()?.takeIf { it.isNotEmpty() && it.length <= LIMIT }
    }

    fun preview(text: String) = if (text.length > 160) text.take(159) + "…" else text

    fun outcome(state: String, device: String, error: String) = when (state) {
        "sent" -> "Saved to ${device.ifEmpty { "your laptop" }}."
        "waiting" -> "Kept on this phone. It goes to your laptop when one is online."
        "unconfirmed" -> "${device.ifEmpty { "Your laptop" }} did not confirm it. Check Ask › Shared in Ranyar."
        else -> error.ifEmpty { "Your laptop could not store this." }
    }
}

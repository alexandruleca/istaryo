package com.istaryo.satellite

import android.app.Activity
import android.content.Intent
import android.hardware.biometrics.BiometricManager.Authenticators
import android.hardware.biometrics.BiometricPrompt
import android.os.Bundle
import android.os.CancellationSignal
import android.view.WindowManager
import android.widget.TextView
import android.widget.Toast
import org.json.JSONObject

/** The Share target for a URL or text (ACTION_SEND text/plain). Any app may
 * start it, so each share needs the person's biometric or screen lock before
 * it is kept. It then goes to the home device's ingest, or waits on the phone
 * until one is online (ADR 0511). */
class ShareActivity : Activity() {
    private var signal: CancellationSignal? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        val text = Shared.text(intent.action, intent.type, intent.getCharSequenceExtra(Intent.EXTRA_TEXT))
            ?: return done("Share a link or some text with Istaryo.")
        val status = TextView(this).apply {
            setPadding(48, 48, 48, 48)
            setText(R.string.share_confirm)
        }
        setContentView(status)
        val attempt = CancellationSignal()
        signal = attempt
        BiometricPrompt.Builder(this)
            .setTitle("Send to Istaryo?")
            .setDescription(Shared.preview(text))
            .setAllowedAuthenticators(Authenticators.BIOMETRIC_STRONG or Authenticators.DEVICE_CREDENTIAL)
            .build().authenticate(attempt, mainExecutor, object : BiometricPrompt.AuthenticationCallback() {
                override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                    if (signal !== attempt) return
                    signal = null
                    status.setText(R.string.share_sending)
                    send(text)
                }
                override fun onAuthenticationError(code: Int, message: CharSequence) {
                    if (signal !== attempt) return
                    signal = null
                    done(message.toString())
                }
            })
    }

    override fun onStop() {
        signal?.cancel()
        signal = null
        super.onStop()
    }

    /** Off the shared executor: sync may need up to 20 s to reach the laptop. */
    private fun send(text: String) {
        val app = applicationContext
        Thread({
            val message = try {
                val result = JSONObject(Satellite.python(app).callAttr("share", text).toString())
                Shared.outcome(result.optString("state"), result.optString("device"), result.optString("error"))
            } catch (_: Exception) {
                "Could not keep this share. Open Istaryo and try again."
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
        "unconfirmed" -> "${device.ifEmpty { "Your laptop" }} did not confirm it. Check Ask › Shared in Istaryo."
        else -> error.ifEmpty { "Your laptop could not store this." }
    }
}

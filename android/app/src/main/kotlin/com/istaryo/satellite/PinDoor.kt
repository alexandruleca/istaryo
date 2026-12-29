package com.istaryo.satellite

import android.app.KeyguardManager
import android.hardware.biometrics.BiometricManager.Authenticators.DEVICE_CREDENTIAL
import android.content.Context
import android.hardware.biometrics.BiometricPrompt
import android.os.CancellationSignal
import android.widget.Toast

/** Asks for Ranyar's PIN on [lock], the lock screen the activity shows (ADR 0622). Android's own screen
 * lock proves the person only where a PIN is chosen without the old one; [elsewhere] does that where no activity shows.
 * [again] is **Try again**. */
internal class PinDoor(private val context: Context, private val elsewhere: (() -> Unit)? = null, private val again: () -> Unit = {}) : LockScreen.Taps {
    private class Asking(val flow: PinFlow, val reason: String?, val cancel: Boolean, val done: (Boolean) -> Unit)

    private val pin = (context.applicationContext as IstaryoApp).pin
    val lock = LockScreen(context, this)
    private var asking: Asking? = null
    private var signal: CancellationSignal? = null
    private val tick = Runnable(::show)

    /** Whether the last PIN still counts and nothing is being asked. */
    val open get() = asking == null && pin.open()

    /** The same for Echo over other apps, which the PIN covers longer. */
    val openForEcho get() = asking == null && pin.openForEcho()

    /** Whether the last PIN covers a message now, also as the person's own [words]. */
    fun covers(words: Boolean) = asking == null && pin.covers(words)

    val asks get() = asking != null

    /** How long ago the PIN that counts now was entered, in ms; null when none does. */
    val age get() = pin.age()

    /** The last PIN counts for nothing more. */
    fun leave() = pin.leave()

    /** Asks once and tells [done]; [reason] says what for, and [cancel] offers a way out. */
    fun ask(reason: String? = null, cancel: Boolean = false, change: Boolean = false, done: (Boolean) -> Unit) {
        stop()
        asking = Asking(PinFlow(pin, change), reason, cancel, done)
        show()
        lock.requestFocus()
    }

    /** Forgets what was asked: nothing entered or proved later can answer it. */
    fun stop() {
        asking = null
        signal?.cancel()
        signal = null
        lock.removeCallbacks(tick)
        lock.clear()
    }

    private fun finish(passed: Boolean) {
        val done = asking?.done ?: return
        stop()
        done(passed)
    }

    private fun show() {
        val ask = asking ?: return
        lock.removeCallbacks(tick)
        fun digits(text: String, bad: Boolean = false, keys: Boolean = true, forgot: Boolean = false) =
            lock.ask(listOfNotNull(ask.reason, text).joinToString("\n"), bad, keys, forgot, ask.cancel)
        fun text(id: Int, vararg with: Any) = context.getString(id, *with)
        when (ask.flow.step) {
            PinFlow.Step.PROVE -> lock.show(LockScreen.State.CHOOSE, ask.cancel)
            PinFlow.Step.ENTER -> {
                val wait = (pin.waiting() + 999) / 1000
                if (wait > 0) {
                    digits(text(R.string.wait_pin, "%d:%02d".format(wait / 60, wait % 60)), bad = true, keys = false, forgot = true)
                    lock.postDelayed(tick, 1000)
                } else if (ask.flow.note == PinFlow.Note.WRONG) digits(text(R.string.wrong_pin), bad = true, forgot = true)
                else digits(text(R.string.enter_pin), forgot = true)
            }
            PinFlow.Step.CHOOSE -> if (ask.flow.note == PinFlow.Note.DIFFERENT) digits(text(R.string.pins_differ), bad = true)
                else digits(text(R.string.choose_pin_rule, AppPin.SHORTEST))
            PinFlow.Step.REPEAT -> digits(text(R.string.repeat_pin))
            PinFlow.Step.DONE -> finish(true)
        }
    }

    override fun button() = if (asking == null) again() else prove()

    override fun digits(pin: String) {
        asking?.flow?.submit(pin)
        show()
    }

    override fun forgot() = prove()

    override fun cancel() {
        if (asking?.cancel == true) finish(false)
    }

    /** The device's screen lock, never a fingerprint or a face, before a PIN is chosen without the old one. */
    private fun prove() {
        val ask = asking ?: return
        if (elsewhere != null) return elsewhere.invoke()
        fun proved() {
            ask.flow.proved()
            show()
        }
        if (!context.getSystemService(KeyguardManager::class.java).isDeviceSecure) {
            // A first PIN on a device without a screen lock has nothing to be proved with.
            if (pin.isSet) notice(context.getString(R.string.no_screen_lock)) else proved()
            return
        }
        signal?.cancel()
        val attempt = CancellationSignal()
        signal = attempt
        BiometricPrompt.Builder(context)
            .setTitle(context.getString(R.string.prove_title))
            .setAllowedAuthenticators(DEVICE_CREDENTIAL)
            .build().authenticate(attempt, context.mainExecutor, object : BiometricPrompt.AuthenticationCallback() {
                override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                    if (signal !== attempt || asking !== ask) return
                    signal = null
                    proved()
                }
                override fun onAuthenticationError(code: Int, message: CharSequence) {
                    if (signal !== attempt) return
                    signal = null
                    notice(message.toString())
                }
            })
    }

    private fun notice(text: String) = Toast.makeText(context, text, Toast.LENGTH_LONG).show()
}

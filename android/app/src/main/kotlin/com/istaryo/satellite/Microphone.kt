package com.istaryo.satellite

import android.Manifest
import android.content.pm.PackageManager
import android.util.Log
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts.RequestPermission

/** The Activity's one request for the microphone, shared by Echo and meeting
 * recordings: when both wait on it, the person is asked once and both hear the
 * answer. Construct it while the Activity is created. */
internal class Microphone(private val activity: ComponentActivity) {
    private val waiting = Waiters<Boolean>()
    private var asking = false
    private val request = activity.registerForActivityResult(RequestPermission()) { granted ->
        asking = false
        waiting.answer(granted) { Log.w("Istaryo", "A page could not take the microphone answer (${it.javaClass.simpleName})") }
    }

    /** Call [then] with whether the app may record, asking the person only when it may not yet. */
    fun use(then: (Boolean) -> Unit) {
        if (activity.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED)
            return then(true)
        waiting += then
        if (!asking) {
            asking = true
            request.launch(Manifest.permission.RECORD_AUDIO)
        }
    }

    /** The Activity left the screen: the pages that asked are gone. */
    fun cancel() = waiting.clear()
}

/** The callbacks waiting on one answer. Each hears it once, even when another
 * throws: that one's error goes to [answer]'s failed and the rest still run. */
internal class Waiters<T> {
    private val waiting = mutableListOf<(T) -> Unit>()

    operator fun plusAssign(then: (T) -> Unit) {
        waiting += then
    }

    fun answer(value: T, failed: (Exception) -> Unit) {
        val answered = waiting.toList()
        waiting.clear()
        answered.forEach {
            try {
                it(value)
            } catch (error: Exception) {
                failed(error)
            }
        }
    }

    fun clear() = waiting.clear()
}

package com.istaryo.satellite

import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts.RequestPermission

/** The Activity's one request for the microphone, shared by Echo and meeting
 * recordings: when both wait on it, the person is asked once and both hear the
 * answer. Construct it while the Activity is created. */
internal class Microphone(private val activity: ComponentActivity) {
    private val waiting = mutableListOf<(Boolean) -> Unit>()
    private var asking = false
    private val request = activity.registerForActivityResult(RequestPermission()) { granted ->
        asking = false
        val answered = waiting.toList()
        waiting.clear()
        answered.forEach { it(granted) }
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

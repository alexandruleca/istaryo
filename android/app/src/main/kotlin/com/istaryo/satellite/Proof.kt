package com.istaryo.satellite

import android.content.Context
import android.content.pm.PackageManager
import android.hardware.biometrics.BiometricManager
import android.hardware.biometrics.BiometricManager.Authenticators
import org.json.JSONObject

/** Each thing Ranyar asks the person to prove (ADR 0615), and whether a recognized face still has to tap Confirm. */
internal enum class Proof(val confirm: Boolean) {
    /** Opening Ranyar: a recognized face opens it without a tap. */
    UNLOCK(confirm = false),
    /** Any app can start a share, so a face that happens to look on has to tap. */
    SHARE(confirm = true),
    /** An action on a laptop's agent can run commands there, so a face has to tap here too. */
    AGENT(confirm = true),
    /** Letting a face count again, which takes what counts without one. */
    FACE(confirm = true);

    /** What Android's prompt takes for it, by the person's choice about faces (ADR 0616). */
    fun authenticators(context: Context): Int {
        return Faces.accepted(this != FACE && Faces.on(context),
            context.packageManager.hasSystemFeature(PackageManager.FEATURE_FACE), Faces.fingerprint(context))
    }
}

/** Whether a face counts for everything Ranyar asks: on until the person turns it off (ADR 0616).
 * Kept in the app's own preferences, since the unlock needs it before Python starts. */
internal object Faces {
    private const val KEY = "face"
    private fun prefs(context: Context) = context.getSharedPreferences("unlock", Context.MODE_PRIVATE)

    fun on(context: Context) = prefs(context).getBoolean(KEY, true)

    fun set(context: Context, on: Boolean) = prefs(context).edit().putBoolean(KEY, on).apply()

    /** The screen lock always counts. BIOMETRIC_WEAK is every reader Android offers to apps, Class 2 and 3.
     * Android's prompt cannot leave out one kind of reader, so without faces only Class 3 counts,
     * and no reader at all where the face is the only one. */
    fun accepted(faces: Boolean, faceReader: Boolean, fingerprintReader: Boolean) = Authenticators.DEVICE_CREDENTIAL or when {
        faces -> Authenticators.BIOMETRIC_WEAK
        faceReader && !fingerprintReader -> 0
        else -> Authenticators.BIOMETRIC_STRONG
    }

    /** Android offers this device's face reader to apps. A maker's own face unlock, or one of Class 1, opens
     * only the device itself: Android then names no face reader, or no reader an app may use. */
    private fun offered(context: Context) = context.packageManager.hasSystemFeature(PackageManager.FEATURE_FACE) &&
        context.getSystemService(BiometricManager::class.java).canAuthenticate(Authenticators.BIOMETRIC_WEAK) !=
            BiometricManager.BIOMETRIC_ERROR_NO_HARDWARE

    fun fingerprint(context: Context) = context.packageManager.hasSystemFeature(PackageManager.FEATURE_FINGERPRINT)

    /** Whether a face opens Ranyar here, which the lock screen says. */
    fun usable(context: Context) = on(context) && offered(context)

    /** What the Devices page shows. */
    fun status(context: Context): String = JSONObject().put("offered", offered(context)).put("on", on(context)).toString()
}

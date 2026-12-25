package com.istaryo.satellite

import android.hardware.biometrics.BiometricManager.Authenticators

/** What Android's own prompt takes as the person, for each thing Ranyar asks (ADR 0615). The screen
 * lock always counts. Android offers apps a face reader only from Class 2 up, so a device whose face
 * unlock is Class 1 shows the screen lock alone, whatever is asked here. */
internal enum class Proof(biometric: Int, val confirm: Boolean) {
    /** Opening Ranyar: any fingerprint or face, and a recognized face opens it without a tap. */
    UNLOCK(Authenticators.BIOMETRIC_WEAK, confirm = false),
    /** Any app can start a share, so a face that happens to look on still has to tap Confirm. */
    SHARE(Authenticators.BIOMETRIC_WEAK, confirm = true),
    /** An action on a laptop's agent can run commands there: only a Class 3 biometric counts. */
    AGENT(Authenticators.BIOMETRIC_STRONG, confirm = true);

    val authenticators = biometric or Authenticators.DEVICE_CREDENTIAL
}

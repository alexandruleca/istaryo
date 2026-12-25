package com.istaryo.satellite

import android.hardware.biometrics.BiometricManager.Authenticators.BIOMETRIC_STRONG
import android.hardware.biometrics.BiometricManager.Authenticators.BIOMETRIC_WEAK
import android.hardware.biometrics.BiometricManager.Authenticators.DEVICE_CREDENTIAL
import java.io.File
import org.junit.Assert.*
import org.junit.Test

class ProofTest {
    @Test fun withFacesOnEveryReaderAndroidOffersCounts() {
        for (face in listOf(true, false)) for (fingerprint in listOf(true, false))
            assertEquals(BIOMETRIC_WEAK or DEVICE_CREDENTIAL, Faces.accepted(true, face, fingerprint))
    }

    @Test fun withFacesOffAFingerprintStillCountsAndAFaceAloneDoesNot() {
        assertEquals(BIOMETRIC_STRONG or DEVICE_CREDENTIAL, Faces.accepted(false, faceReader = true, fingerprintReader = true))
        assertEquals(BIOMETRIC_STRONG or DEVICE_CREDENTIAL, Faces.accepted(false, faceReader = false, fingerprintReader = true))
        assertEquals(DEVICE_CREDENTIAL, Faces.accepted(false, faceReader = true, fingerprintReader = false))
    }

    @Test fun aRecognizedFaceNeedsATapForAllButTheUnlock() {
        assertEquals(listOf(Proof.UNLOCK), Proof.entries.filterNot { it.confirm })
    }

    private val sources = File("src/main/kotlin").walk().filter { it.extension == "kt" }.associate { it.name to it.readText() }

    @Test fun everyPromptAsksForOneOfThese() {
        assertEquals(setOf("Proof.kt"), sources.filterValues { "Authenticators.BIOMETRIC" in it }.keys)
        for ((name, text) in sources.filterValues { "BiometricPrompt.Builder(" in it }) {
            assertTrue(name, ".setAllowedAuthenticators(proof.authenticators(this))" in text)
            assertTrue(name, ".setConfirmationRequired(proof.confirm)" in text)
        }
        val main = sources.getValue("MainActivity.kt")
        assertEquals(2, Regex("""authenticate\(Proof\.UNLOCK, "Unlock Ranyar"""").findAll(main).count())
        assertEquals(1, Regex("""authenticate\(Proof\.AGENT, title""").findAll(main).count())
    }

    @Test fun aFaceCountsAgainOnlyAfterProofWithoutOne() {
        val asks = sources.values.sumOf { Regex("""(?<!fun )\bset\(true\)|Faces\.set\([^)]*true""").findAll(it).count() }
        assertEquals(1, asks)
        assertTrue("""authenticate(Proof.FACE, "Use your face in Ranyar?", { set(true) })""" in sources.getValue("MainActivity.kt"))
        assertTrue("Faces.accepted(this != FACE && Faces.on(context)" in sources.getValue("Proof.kt"))
    }
}

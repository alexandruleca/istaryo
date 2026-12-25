package com.istaryo.satellite

import android.hardware.biometrics.BiometricManager.Authenticators.BIOMETRIC_STRONG
import android.hardware.biometrics.BiometricManager.Authenticators.BIOMETRIC_WEAK
import android.hardware.biometrics.BiometricManager.Authenticators.DEVICE_CREDENTIAL
import java.io.File
import org.junit.Assert.*
import org.junit.Test

class ProofTest {
    @Test fun aFaceOpensRanyarAndSendsAShareButOnlyAStrongBiometricActsOnAnAgent() {
        assertEquals(BIOMETRIC_WEAK or DEVICE_CREDENTIAL, Proof.UNLOCK.authenticators)
        assertEquals(BIOMETRIC_WEAK or DEVICE_CREDENTIAL, Proof.SHARE.authenticators)
        assertEquals(BIOMETRIC_STRONG or DEVICE_CREDENTIAL, Proof.AGENT.authenticators)
    }

    @Test fun aRecognizedFaceNeedsATapForAllButTheUnlock() {
        assertEquals(listOf(Proof.UNLOCK), Proof.entries.filterNot { it.confirm })
    }

    @Test fun everyPromptAsksForOneOfThese() {
        val sources = File("src/main/kotlin").walk().filter { it.extension == "kt" }.associate { it.name to it.readText() }
        assertEquals(setOf("Proof.kt"), sources.filterValues { "Authenticators.BIOMETRIC" in it }.keys)
        for ((name, text) in sources.filterValues { "BiometricPrompt.Builder(" in it }) {
            assertTrue(name, ".setAllowedAuthenticators(proof.authenticators)" in text)
            assertTrue(name, ".setConfirmationRequired(proof.confirm)" in text)
        }
        val main = sources.getValue("MainActivity.kt")
        assertEquals(3, Regex("""authenticate\(Proof\.UNLOCK, "Unlock Ranyar"""").findAll(main).count())
        assertEquals(1, Regex("""authenticate\(Proof\.AGENT, title""").findAll(main).count())
    }
}

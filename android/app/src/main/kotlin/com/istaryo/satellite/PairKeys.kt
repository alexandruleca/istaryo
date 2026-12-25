package com.istaryo.satellite

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.security.KeyStore
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.Mac
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** The non-exportable wrapping key is available to background sync too.
 * The record id binds each ciphertext to the pair which owns it. */
class PairKeys {
    private val key: SecretKey by lazy { keystoreKey("istaryo.pairs.v1") }

    fun wrap(id: String, secret: String) = PairEnvelope.seal(key, id, secret)
    fun unwrap(id: String, envelope: String) = PairEnvelope.open(key, id, envelope)
}

internal object PairEnvelope {
    fun seal(key: SecretKey, id: String, secret: String): String {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key)
        cipher.updateAAD(id.toByteArray())
        check(cipher.iv.size == 12)
        return Base64.getEncoder().encodeToString(cipher.iv + cipher.doFinal(secret.toByteArray()))
    }

    fun open(key: SecretKey, id: String, envelope: String): String {
        val bytes = Base64.getDecoder().decode(envelope)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, bytes, 0, 12))
        cipher.updateAAD(id.toByteArray())
        return cipher.doFinal(bytes, 12, bytes.size - 12).decodeToString()
    }
}

/** A non-exportable AES-256-GCM key in the Android Keystore, made on first use. */
internal fun keystoreKey(alias: String): SecretKey {
    val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
    return store.getKey(alias, null) as SecretKey? ?: run {
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(KeyGenParameterSpec.Builder(alias,
            KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .build())
        generator.generateKey()
    }
}

/** Signs [bytes] with a non-exportable HMAC-SHA256 key in the Android Keystore, made on first use. */
internal fun keystoreMac(alias: String, bytes: ByteArray): ByteArray {
    val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
    val key = store.getKey(alias, null) as SecretKey? ?: KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_HMAC_SHA256, "AndroidKeyStore")
        .apply { init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_SIGN).build()) }.generateKey()
    return Mac.getInstance("HmacSHA256").run {
        init(key)
        doFinal(bytes)
    }
}

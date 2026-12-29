package com.istaryo.satellite

import android.annotation.SuppressLint
import android.content.Context
import java.math.BigInteger
import java.security.KeyFactory
import java.security.KeyPairGenerator
import java.security.SecureRandom
import java.security.interfaces.ECPrivateKey
import java.security.interfaces.ECPublicKey
import java.security.spec.ECFieldFp
import java.security.spec.ECGenParameterSpec
import java.security.spec.ECParameterSpec
import java.security.spec.ECPoint
import java.security.spec.ECPublicKeySpec
import java.security.spec.PKCS8EncodedKeySpec
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.KeyAgreement
import javax.crypto.Mac
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec
import org.json.JSONObject

/** RFC 8291: a Web Push message is one RFC 8188 aes128gcm record sealed for
 * this phone's P-256 key and authentication secret (ADR 0513). The relay's
 * gateway, Google and a UnifiedPush distributor only ever carry it. */
internal object WebPushCrypto {
    class Keys(val private: ECPrivateKey, val public: ByteArray, val auth: ByteArray) {
        init { require(public.size == 65 && auth.size == 16) }
    }

    fun generate(random: SecureRandom = SecureRandom()): Keys {
        val generator = KeyPairGenerator.getInstance("EC")
        generator.initialize(ECGenParameterSpec("secp256r1"), random)
        val pair = generator.generateKeyPair()
        return Keys(pair.private as ECPrivateKey, encode(pair.public as ECPublicKey), ByteArray(16).also(random::nextBytes))
    }

    /** The receiving side of RFC 8291 section 3.4 and RFC 8188 section 2:
     * a single record, the last, so its padding ends with the delimiter 2. */
    fun decrypt(body: ByteArray, keys: Keys): ByteArray {
        require(body.size >= 21 + 65 + 17) { "Web Push message too short" }
        val salt = body.copyOfRange(0, 16)
        val recordSize = ((body[16].toLong() and 0xff) shl 24) or ((body[17].toLong() and 0xff) shl 16) or
            ((body[18].toLong() and 0xff) shl 8) or (body[19].toLong() and 0xff)
        require(body[20].toInt() and 0xff == 65) { "Web Push sender key missing" }
        val sender = body.copyOfRange(21, 86)
        val ciphertext = body.copyOfRange(86, body.size)
        require(recordSize >= 18 && ciphertext.size <= recordSize) { "Web Push message has several records" }
        val shared = KeyAgreement.getInstance("ECDH").run {
            init(keys.private)
            doPhase(point(sender, keys.private.params), true)
            generateSecret()
        }
        val ikm = hkdf(keys.auth, shared, "WebPush: info\u0000".toByteArray() + keys.public + sender, 32)
        val key = hkdf(salt, ikm, "Content-Encoding: aes128gcm\u0000".toByteArray(), 16)
        val nonce = hkdf(salt, ikm, "Content-Encoding: nonce\u0000".toByteArray(), 12)
        val padded = Cipher.getInstance("AES/GCM/NoPadding").run {
            init(Cipher.DECRYPT_MODE, SecretKeySpec(key, "AES"), GCMParameterSpec(128, nonce))
            doFinal(ciphertext)
        }
        val end = padded.indexOfLast { it != 0.toByte() }
        require(end >= 0 && padded[end] == 2.toByte()) { "Web Push message is not a final record" }
        return padded.copyOf(end)
    }

    fun encode(key: ECPublicKey): ByteArray =
        byteArrayOf(4) + unsigned(key.w.affineX) + unsigned(key.w.affineY)

    private fun unsigned(value: BigInteger): ByteArray {
        val bytes = value.toByteArray().dropWhile { it == 0.toByte() }.toByteArray()
        require(bytes.size <= 32)
        return ByteArray(32 - bytes.size) + bytes
    }

    /** A sender's ephemeral key, checked to lie on P-256 before it meets the phone's fixed key. */
    private fun point(encoded: ByteArray, params: ECParameterSpec): ECPublicKey {
        require(encoded.size == 65 && encoded[0] == 4.toByte()) { "Web Push sender key is not an uncompressed point" }
        val x = BigInteger(1, encoded.copyOfRange(1, 33))
        val y = BigInteger(1, encoded.copyOfRange(33, 65))
        val p = (params.curve.field as ECFieldFp).p
        require(x < p && y < p && y.pow(2).mod(p) == (x.pow(3) + params.curve.a * x + params.curve.b).mod(p)) {
            "Web Push sender key is not on P-256"
        }
        return KeyFactory.getInstance("EC").generatePublic(ECPublicKeySpec(ECPoint(x, y), params)) as ECPublicKey
    }

    /** HKDF-SHA-256 (RFC 5869) for outputs of at most one block. */
    internal fun hkdf(salt: ByteArray, ikm: ByteArray, info: ByteArray, size: Int): ByteArray {
        require(size <= 32)
        val prk = Mac.getInstance("HmacSHA256").run { init(SecretKeySpec(salt, "HmacSHA256")); doFinal(ikm) }
        return Mac.getInstance("HmacSHA256").run {
            init(SecretKeySpec(prk, "HmacSHA256"))
            doFinal(info + byteArrayOf(1))
        }.copyOf(size)
    }
}

/** What a paired device sent (imprint/tasks/push.py): the kind, a redacted
 * title and the id to open. Anything else is dropped rather than shown, so an
 * earlier Ranyar shows nothing for a kind it does not know. */
internal data class PushNotice(val kind: String, val title: String, val open: String, val event: String) {
    companion object {
        private val ID = Regex("[A-Za-z0-9._:-]{1,80}")
        /** A visitor commented on an Artifact through a Public link (ADR 0700). */
        private const val VISITOR = "visitor"
        private val KINDS = setOf("agent", "change", "question", "review", "comment", VISITOR)

        fun parse(plaintext: ByteArray): PushNotice? = try {
            val json = JSONObject(plaintext.decodeToString(throwOnInvalidSequence = true))
            val kind = json.getString("kind")
            val target = json.getString(when (kind) { "agent" -> "prompt"; "change" -> "event"; VISITOR -> "artifact"; else -> "task" })
            val title = json.getString("title").filter { it >= ' ' }.trim().take(200)
            val event = json.optString("event", target).ifEmpty { target }
            // What the page opens.
            val open = when (kind) { "agent" -> "agent:$target"; "change" -> ALL; VISITOR -> "artifact:$target"; else -> "task:$target" }
            if (kind !in KINDS || !ID.matches(target) || !ID.matches(event) || title.isEmpty()) null
            else PushNotice(kind, title, open, event)
        } catch (_: Exception) {
            null
        }

        /** A link from a notification is checked again before the page sees it. */
        fun validTarget(value: String?): String? =
            value?.takeIf { it == ALL || it == COMMENTED || Regex("(agent|task|artifact):[A-Za-z0-9._:-]{1,80}").matches(it) }

        /** The place of the one notification for the Artifact that [open] names, however many visitors comment on it. */
        fun commentsOn(open: String) = NoticeId(VISITORS, open.hashCode())

        /** What the short line opens where several wait: Needs you, or the Artifacts when visitors' Comments are all. */
        fun all(waiting: Set<NoticeId>) = if (waiting.all { it.tag == VISITORS }) COMMENTED else ALL

        const val ALL = "page:needs"
        const val COMMENTED = "page:artifacts"
        private const val VISITORS = "visitors"
    }

    /** Whether nothing more of it is told until the person looked. */
    val once get() = kind == VISITOR

    /** Its place among the device's notifications. */
    val at get() = if (once) commentsOn(open) else NoticeId(Push.NOTICE, event.hashCode())

    val heading: String
        get() = when (kind) {
            "agent", "change" -> title
            "question" -> "A Task asks you"
            "review" -> "Ready for your review"
            VISITOR -> "A visitor commented"
            else -> "A comment for you"
        }

    val text: String
        get() = when (kind) {
            "agent" -> "Open its session to answer"
            "change" -> "Open Needs you to look at it"
            else -> title
        }
}

/** This phone's Web Push key set, one for FCM and UnifiedPush alike. The
 * private key is wrapped by a non-exportable Keystore key, as pair secrets are:
 * Android 11's Keystore cannot run ECDH itself. */
@SuppressLint("UseKtx") // The app does not depend on core-ktx for its edit { } helper.
internal object PushKeys {
    private const val ALIAS = "istaryo.push.v1"
    private var cached: WebPushCrypto.Keys? = null

    @Synchronized
    fun get(context: Context): WebPushCrypto.Keys {
        cached?.let { return it }
        val prefs = context.getSharedPreferences("push", Context.MODE_PRIVATE)
        val wrapping = keystoreKey(ALIAS)
        val keys = prefs.getString("keys", null)?.let {
            runCatching { unpack(PairEnvelope.open(wrapping, ALIAS, it)) }.getOrNull()
        } ?: WebPushCrypto.generate().also {
            // The endpoint stays: it names the token, not the keys. Every subscription handed to
            // sync carries the keys as they are now, so the pairs learn a new set at the next exchange.
            prefs.edit().putString("keys", PairEnvelope.seal(wrapping, ALIAS, pack(it))).commit()
        }
        cached = keys
        return keys
    }

    fun decrypt(context: Context, body: ByteArray) = WebPushCrypto.decrypt(body, get(context))

    fun publicSet(context: Context): Pair<String, String> = get(context).let { b64url(it.public) to b64url(it.auth) }

    private fun pack(keys: WebPushCrypto.Keys) = JSONObject()
        .put("private", Base64.getEncoder().encodeToString(keys.private.encoded))
        .put("public", Base64.getEncoder().encodeToString(keys.public))
        .put("auth", Base64.getEncoder().encodeToString(keys.auth)).toString()

    private fun unpack(text: String): WebPushCrypto.Keys {
        val json = JSONObject(text)
        val private = KeyFactory.getInstance("EC")
            .generatePrivate(PKCS8EncodedKeySpec(Base64.getDecoder().decode(json.getString("private")))) as ECPrivateKey
        return WebPushCrypto.Keys(private, Base64.getDecoder().decode(json.getString("public")),
            Base64.getDecoder().decode(json.getString("auth")))
    }
}

internal fun b64url(data: ByteArray): String = Base64.getUrlEncoder().withoutPadding().encodeToString(data)

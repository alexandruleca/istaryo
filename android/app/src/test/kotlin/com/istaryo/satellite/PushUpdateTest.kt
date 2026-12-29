package com.istaryo.satellite

import java.math.BigInteger
import java.security.AlgorithmParameters
import java.security.KeyFactory
import java.security.interfaces.ECPrivateKey
import java.security.spec.ECGenParameterSpec
import java.security.spec.ECParameterSpec
import java.security.spec.ECPrivateKeySpec
import java.util.Base64
import javax.crypto.AEADBadTagException
import org.junit.Assert.*
import org.junit.Test

class PushTest {
    private fun decode(text: String) = Base64.getUrlDecoder().decode(text)

    // RFC 8291 section 5 and Appendix A, as tests/test_web_push.py uses them for the laptop's sender.
    private val receiver: WebPushCrypto.Keys by lazy {
        val params = AlgorithmParameters.getInstance("EC").apply { init(ECGenParameterSpec("secp256r1")) }
            .getParameterSpec(ECParameterSpec::class.java)
        val private = KeyFactory.getInstance("EC").generatePrivate(ECPrivateKeySpec(
            BigInteger(1, decode("q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94")), params)) as ECPrivateKey
        WebPushCrypto.Keys(private,
            decode("BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"),
            decode("BTBZMqHH6r4Tts7J_aSIgg"))
    }
    private val message = decode("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27ml" +
        "mlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPT" +
        "pK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")

    @Test fun decryptsTheRfc8291Example() {
        assertEquals("When I grow up, I want to be a watermelon", WebPushCrypto.decrypt(message, receiver).decodeToString())
    }

    @Test fun refusesATamperedMessageOrAnotherSecret() {
        val tampered = message.copyOf().also { it[it.size - 1] = (it.last().toInt() xor 1).toByte() }
        assertThrows(AEADBadTagException::class.java) { WebPushCrypto.decrypt(tampered, receiver) }
        val other = WebPushCrypto.Keys(receiver.private, receiver.public, ByteArray(16))
        assertThrows(AEADBadTagException::class.java) { WebPushCrypto.decrypt(message, other) }
        // A fresh key set cannot open what was sealed for this one.
        assertThrows(Exception::class.java) { WebPushCrypto.decrypt(message, WebPushCrypto.generate()) }
    }

    @Test fun refusesFramingAndSenderKeysOffTheCurve() {
        val offCurve = message.copyOf().also { it[85] = (it[85].toInt() xor 1).toByte() }
        assertThrows(IllegalArgumentException::class.java) { WebPushCrypto.decrypt(offCurve, receiver) }
        val smallRecords = message.copyOf().also { it[18] = 0; it[19] = 18 }
        assertThrows(IllegalArgumentException::class.java) { WebPushCrypto.decrypt(smallRecords, receiver) }
        val noKey = message.copyOf().also { it[20] = 0 }
        assertThrows(IllegalArgumentException::class.java) { WebPushCrypto.decrypt(noKey, receiver) }
        assertThrows(IllegalArgumentException::class.java) { WebPushCrypto.decrypt(message.copyOf(90), receiver) }
    }

    @Test fun generatedKeysAreUncompressedP256PointsWithAFreshSecret() {
        val keys = WebPushCrypto.generate()
        assertEquals(65, keys.public.size)
        assertEquals(4.toByte(), keys.public[0])
        assertFalse(keys.auth.contentEquals(WebPushCrypto.generate().auth))
    }

    @Test fun noticesOpenAnAgentsPromptOrATaskOrNeedsYouAndNothingElse() {
        val agent = PushNotice.parse("""{"kind":"agent","title":"Codex asks for your permission","prompt":"p-1","event":"p-1"}""".toByteArray())!!
        assertEquals("agent:p-1", agent.open)
        assertEquals("Codex asks for your permission", agent.heading)
        // A change an agent asks for in a connector: Needs you shows it, over the pair (ADR 0702).
        val change = PushNotice.parse("""{"kind":"change","title":"Codex asks to change something in a connector","event":"X-1"}""".toByteArray())!!
        assertEquals(PushNotice.ALL, change.open)
        assertEquals("X-1", change.event)
        assertEquals("Codex asks to change something in a connector", change.heading)
        assertEquals("Open Needs you to look at it", change.text)
        val review = PushNotice.parse("""{"kind":"review","title":"Ship\u0007 it","task":"T-abc12","uid":"u","event":"e1"}""".toByteArray())!!
        assertEquals("task:T-abc12", review.open)
        assertEquals("Ship it", review.text)
        assertEquals("e1", review.event)
        for (bad in listOf("""{"kind":"install","title":"x","task":"T-1"}""", """{"kind":"agent","title":"x","prompt":"../x y"}""",
                """{"kind":"comment","title":"","task":"T-1"}""", """{"kind":"question","title":"x"}""", """{"kind":"change","title":"x"}""", "not json"))
            assertNull(bad, PushNotice.parse(bad.toByteArray()))
        assertNull(PushNotice.parse(byteArrayOf(0xff.toByte(), 0xfe.toByte())))
        assertEquals("task:T-1", PushNotice.validTarget("task:T-1"))
        assertEquals("page:needs", PushNotice.validTarget(PushNotice.ALL))
        assertNull(PushNotice.validTarget("javascript:alert(1)"))
        assertNull(PushNotice.validTarget("agent:x'+y"))
    }

    /** The message is the one that tests/test_web_push.py holds the laptop to. */
    @Test fun aVisitorsCommentOpensItsArtifactAndSaysNothingOfTheVisitor() {
        val said = """{"kind":"visitor","title":"Pricing page","artifact":"A-7k2pq"}"""
        val notice = PushNotice.parse(said.toByteArray())!!
        assertEquals("A visitor commented", notice.heading)
        assertEquals("Pricing page", notice.text)
        // MainActivity takes what the notification carries only through this.
        assertEquals("artifact:A-7k2pq", PushNotice.validTarget(notice.open))
        // One place for each Artifact, whatever a message calls its event, and none of a Task's or an agent's.
        assertEquals(notice.at, PushNotice.parse(said.replace("}", ""","event":"C-one01"}""").toByteArray())!!.at)
        assertEquals(notice.at, PushNotice.commentsOn("artifact:A-7k2pq"))
        val task = PushNotice.parse("""{"kind":"comment","title":"x","task":"A-7k2pq"}""".toByteArray())!!
        assertEquals("task:A-7k2pq", task.open)
        assertNotEquals(notice.at.tag, task.at.tag)
        assertTrue(notice.once)
        assertFalse(task.once)
        for (bad in listOf("""{"kind":"visitor","title":"x","task":"T-1"}""", """{"kind":"visitor","title":"x","artifact":"A-1/../2"}""",
                """{"kind":"visitor","title":"","artifact":"A-7k2pq"}""", """{"kind":"visitor","title":"x","artifact":"A-7k2pq","event":"' + alert(1)"}""",
                """{"kind":"question","title":"x","artifact":"A-7k2pq"}"""))
            assertNull(bad, PushNotice.parse(bad.toByteArray()))
        assertNull(PushNotice.validTarget("artifact:"))
        assertNull(PushNotice.validTarget("artifact:A-1&dashboard=x"))
        assertNull(PushNotice.validTarget("note:N-1"))
    }

    @Test fun theShortLineOpensThePageThatListsWhatWaits() {
        val price = PushNotice.commentsOn("artifact:A-7k2pq")
        val road = PushNotice.commentsOn("artifact:A-r7k2m")
        assertEquals("page:artifacts", PushNotice.validTarget(PushNotice.all(setOf(price, road))))
        assertEquals("page:needs", PushNotice.validTarget(PushNotice.all(setOf(price, NoticeId(Push.NOTICE, 7)))))
        assertEquals("page:needs", PushNotice.all(setOf(NoticeId(Push.NOTICE, 7), NoticeId(Push.NOTICE, 8))))
    }
}

class UpdateTest {
    private val apk = "istaryo-ranyar-arm64.apk"

    private fun release(tag: String, prerelease: Boolean = false, apks: List<String> = listOf(apk)) = """
        {"tag_name":"$tag","prerelease":$prerelease,"draft":false,"assets":[
          ${apks.joinToString("") { """{"name":"$it","browser_download_url":"https://example.test/$tag/$it"},""" }}
          {"name":"SHA256SUMS","browser_download_url":"https://example.test/$tag/sums"}]}"""

    @Test fun versionCodesMatchTheReleaseScript() {
        assertEquals(8_100_003L, Releases.versionCode("v0.81.0-dev.3"))
        assertEquals(8_100_099L, Releases.versionCode("v0.81.0"))
        assertEquals(100_000_099L, Releases.versionCode("v1.0.0"))
        assertNull(Releases.versionCode("v0.81.0-dev.99"))
        assertNull(Releases.versionCode("v0.1000.0"))
        assertNull(Releases.versionCode("0.81.0"))
        assertNull(Releases.versionCode("v0.81.0-rc.1"))
    }

    @Test fun eachChannelPicksItsHighestReleaseWithAnApk() {
        assertEquals(apk, Releases.APK)
        val stable = Releases.pick(release("v0.81.0"), "stable")!!
        assertEquals("0.81.0", stable.name)
        assertEquals("https://example.test/v0.81.0/$apk", stable.apk)
        assertNull(Releases.pick(release("v0.82.0-dev.1", prerelease = true), "stable"))
        assertNull(Releases.pick(release("v0.81.0", apks = emptyList()), "stable"))
        val list = "[${release("v0.82.0-dev.2", true)},${release("v0.82.0-dev.3", true, apks = emptyList())},${release("v0.81.0")}]"
        val dev = Releases.pick(list, "dev")!!
        assertEquals("0.82.0-dev.2", dev.name)
        assertEquals(8_200_002L, dev.code)
        assertEquals("/releases/latest", Releases.query("stable"))
        assertEquals("/releases?per_page=30", Releases.query("dev"))
    }

    @Test fun onlyTheRanyarAssetIsTheApk() {
        for (other in listOf("istaryo-android-arm64.apk", "istaryo-ranyar-x86_64.apk", "istaryo-ranyar-arm64-test.apk"))
            assertNull(other, Releases.pick(release("v1.0.0", apks = listOf(other)), "stable"))
        val beside = Releases.pick(release("v1.0.0", apks = listOf("istaryo-ranyar-arm64-test.apk", apk)), "stable")!!
        assertEquals("https://example.test/v1.0.0/$apk", beside.apk)
    }

    @Test fun checksumsComeFromExactlyOneLine() {
        val hash = "a".repeat(64)
        assertEquals(hash, Releases.expectedSha256("$hash  $apk\n${"b".repeat(64)}  other", Releases.APK))
        assertEquals(hash, Releases.expectedSha256("${hash.uppercase()} *$apk", Releases.APK))
        assertNull(Releases.expectedSha256("$hash  $apk\n$hash  $apk", Releases.APK))
        assertNull(Releases.expectedSha256("$hash  $apk.old", Releases.APK))
        assertNull(Releases.expectedSha256("abc  $apk", Releases.APK))
        assertNull(Releases.expectedSha256("$hash  istaryo-android-arm64.apk", Releases.APK))
    }

    @Test fun onlyAMatchingNewerApkSignedLikeThisAppIsOffered() {
        val ours = listOf("release certificate".toByteArray())
        val installed = Releases.Apk("com.istaryo.satellite", 8_100_099, ours)
        val sha = "c".repeat(64)
        fun refusal(candidate: Releases.Apk?, actual: String = sha, listed: String = sha) =
            Releases.refusal(actual, listed, candidate, installed, 8_200_002)
        val good = Releases.Apk("com.istaryo.satellite", 8_200_002, listOf("release certificate".toByteArray()))
        assertNull(refusal(good))
        assertEquals("its SHA-256 does not match SHA256SUMS", refusal(good, actual = "d".repeat(64)))
        assertEquals("it is signed with another certificate",
            refusal(Releases.Apk("com.istaryo.satellite", 8_200_002, listOf("someone else".toByteArray()))))
        assertEquals("it is signed with another certificate", refusal(Releases.Apk("com.istaryo.satellite", 8_200_002, emptyList())))
        assertEquals("it is another app", refusal(Releases.Apk("com.example", 8_200_002, ours)))
        assertEquals("its version code is not its release's", refusal(Releases.Apk("com.istaryo.satellite", 8_200_003, ours)))
        assertEquals("Android cannot read it as an APK", refusal(null))
        assertEquals("it is not newer than this app",
            Releases.refusal(sha, sha, Releases.Apk("com.istaryo.satellite", 8_100_099, ours), installed, 8_100_099))
    }
}

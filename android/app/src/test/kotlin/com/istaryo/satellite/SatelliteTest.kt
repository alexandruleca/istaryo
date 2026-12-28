package com.istaryo.satellite

import android.app.NotificationManager.IMPORTANCE_HIGH
import android.app.NotificationManager.IMPORTANCE_NONE
import javax.crypto.AEADBadTagException
import javax.crypto.KeyGenerator
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class SatelliteTest {
    @Test fun deviceNamePrefersTheSettingAndIncludesTheManufacturerOnlyOnce() {
        assertEquals("Alex's tablet", deviceName(" Alex's tablet ", "Lenovo", "TB-J616F"))
        assertEquals("Lenovo TB-J616F", deviceName(null, "Lenovo", "TB-J616F"))
        assertEquals("Lenovo TB-J616F", deviceName("  ", "LENOVO", "Lenovo TB-J616F"))
    }

    @Test fun onlyAWebAddressWithAHostGoesToAndroidsBrowser() {
        for (url in listOf("https://example.org/guide?a=1#top", "http://192.0.2.20:8080/", "HTTPS://Example.org", "https://bücher.example/ä"))
            assertTrue(url, PageLoads.leaves(url))
        for (url in listOf(null, "", "https://", "https:///x", "http://?x", "intent://scan/#Intent;end", "file:///data/x", "content://x/y",
            "javascript:alert(1)", "tel:112", "mailto:ada@example.org", " https://example.org", "https://example.org/a b",
            "https://example.org/\n", "https://\\example.org", "https://example.org/" + "a".repeat(8192)))
            assertFalse("$url", PageLoads.leaves(url))
    }

    @Test fun thePageLoadsOnlyItsOriginAndThePinnedMermaidAndOnlyFramesMoveAmongArtifactFiles() {
        val origin = "http://127.0.0.1:41234/"
        val file = origin + "artifact/" + "0".repeat(64) + "/A-abcde/vabcdefghij/index.html"
        assertTrue(PageLoads.loads(origin + "satellite/index.html", origin))
        assertTrue(PageLoads.loads(file, origin))
        assertTrue(PageLoads.loads(PageLoads.MERMAID, origin))
        assertFalse(PageLoads.loads("https://cdn.jsdelivr.net/npm/mermaid@12.4.1/dist/mermaid.js", origin))
        assertFalse(PageLoads.loads("https://example.org/", origin))
        assertFalse(PageLoads.loads("http://127.0.0.1:41235/", origin))
        assertTrue(PageLoads.stops(file, origin, mainFrame = true))
        assertFalse(PageLoads.stops(file, origin, mainFrame = false))
        assertTrue(PageLoads.stops("https://example.org/", origin, mainFrame = false))
        // A frame never opens the page, whose prompts reach the app.
        assertTrue(PageLoads.stops(origin + "satellite/", origin, mainFrame = false))
        assertFalse(PageLoads.stops(file, origin.trimEnd('/'), mainFrame = false))
    }

    @Test fun onlyAWebAddressIsShared() {
        assertTrue(PageLoads.shares("https://example.org/limits?from=chat#top"))
        assertTrue(PageLoads.shares("HTTP://example.org"))
        for (other in listOf("", "https://", "intent://scan/#Intent;end", "file:///sdcard/a", "javascript:alert(1)",
                "https://example.org/ and more", "https://example.org/\nmore", " https://example.org/"))
            assertFalse(other, PageLoads.shares(other))
        assertFalse(PageLoads.shares("https://example.org/" + "a".repeat(8192)))
    }

    @Test fun onlyARecordingsAudioFromThePagesOriginIsSavedUnderTheNameTheDashboardGives() {
        val origin = "http://127.0.0.1:41234/"
        val audio = "recording-audio/" + "0".repeat(64) + "/" + "a".repeat(32)
        assertTrue(Downloads.saves(origin + audio + "?download=1", origin))
        assertTrue(Downloads.saves(origin + audio + "?download=1", origin.trimEnd('/')))
        assertFalse(Downloads.saves(origin + audio, origin))  // Listen's address: played, not saved
        assertFalse(Downloads.saves("http://127.0.0.1:41235/" + audio + "?download=1", origin))
        assertFalse(Downloads.saves(origin + "artifact/" + "0".repeat(64) + "/A-abcde/vabcdefghij/index.html", origin))
        assertFalse(Downloads.saves(origin + audio + "/../meta.json?download=1", origin))
        assertFalse(Downloads.saves("blob:" + origin + "x", origin))
        // As satellite_audio names "Standup: 09:58 café".
        val disposition = "attachment; filename=\"Standup- 09-58 caf_.webm\"; filename*=UTF-8''Standup-%2009-58%20caf%C3%A9.webm"
        assertEquals("Standup- 09-58 café.webm", Downloads.name(disposition, "x.webm"))
        assertEquals("Standup.webm", Downloads.name("attachment; filename=\"Standup.webm\"", "x.webm"))
        assertEquals("passwd", Downloads.name("attachment; filename*=UTF-8''..%2F..%2Fetc%2Fpasswd", "x.webm"))
        assertEquals("x.webm", Downloads.name("attachment; filename*=UTF-8''..", "x.webm"))
        assertEquals("x.webm", Downloads.name(null, "x.webm"))
    }

    @Test fun eachConfirmationAuthorizesOnlyOneAction() {
        val gate = Confirmation()
        val sent = mutableListOf<String>()
        val first = gate.request { sent.add("first") }!!
        assertNull(gate.request { sent.add("second") })
        assertTrue(sent.isEmpty())
        first()
        val second = gate.request { sent.add("second") }!!
        first()
        assertEquals(listOf("first"), sent)
        second()
        assertEquals(listOf("first", "second"), sent)
    }

    @Test fun backgroundOrCancelInvalidatesEvenAnIdenticalRetry() {
        val gate = Confirmation()
        var sent = 0
        val answer = { sent += 1 }
        val late = gate.request(answer)!!
        gate.cancel()
        val retry = gate.request(answer)!!
        late()
        assertEquals(0, sent)
        retry()
        assertEquals(1, sent)
    }

    @Test fun sealedSecretsAreRandomizedAndBoundToThePair() {
        val key = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
        val sealed = PairEnvelope.seal(key, "a", "secret")
        assertNotEquals(sealed, PairEnvelope.seal(key, "a", "secret"))
        assertEquals("secret", PairEnvelope.open(key, "a", sealed))
        assertThrows(AEADBadTagException::class.java) { PairEnvelope.open(key, "b", sealed) }
    }

    private fun state(next: Long?, vararg alerts: String) = JSONObject(
        """{"next": ${next ?: "null"}, "alerts": [${alerts.joinToString(",")}]}""")

    private fun alert(id: String, new: Boolean, snooze: Boolean = true, ring: Int = 1) =
        """{"id": "$id", "entry": "e-$id", "kind": "reminder", "title": "Call the bank", "text": "Due 10:00", "by": "Brokk",
           "snooze": $snooze, "ring": $ring, "new": $new}"""

    @Test fun theAlarmRingsAtTheNextWakeAndOnlyNewAlertsAreNotified() {
        val plan = AlarmPlan.of(state(1_900_000_600_000, alert("a", true), alert("b", false)), setOf("b"))
        assertEquals(1_900_000_600_000, plan.next)
        assertEquals(listOf("a"), plan.post.map { it.id })
        assertEquals("e-a", plan.post[0].entry)
        assertTrue(plan.post[0].snooze)
        assertEquals("Brokk", plan.post[0].by)
        assertEquals(emptySet<String>(), plan.cancel)
    }

    @Test fun anAlertDoneElsewhereTakesBackItsNotificationAndNoWakeCancelsTheAlarm() {
        val plan = AlarmPlan.of(state(null, alert("b", false, snooze = false)), setOf("a", "b"))
        assertNull(plan.next)
        assertEquals(setOf("a"), plan.cancel)
        assertTrue(plan.post.isEmpty())
    }

    @Test fun anAlertThatRingsAgainIsNotifiedAgainEvenWhileShowing() {
        val plan = AlarmPlan.of(state(null, alert("a", true)), setOf("a"))
        assertEquals(listOf("a"), plan.post.map { it.id })
        assertEquals(emptySet<String>(), plan.cancel)
    }

    @Test fun anAlertCountsAsShownOnlyAfterItsNotificationIsPosted() {
        val plan = AlarmPlan.of(state(null, alert("a", true, ring = 2), alert("b", true)), emptySet())
        val events = mutableListOf<String>()
        plan.postEach(true, IMPORTANCE_HIGH, notify = { events.add("post ${it.id}") }, shown = { events.add("shown $it") })
        assertEquals(listOf("post a", "post b", "shown {a=2, b=1}"), events)
    }

    @Test fun anAlertAndroidWouldDropStaysNewUntilNotificationsAreAllowed() {
        val plan = AlarmPlan.of(state(null, alert("a", true)), emptySet())
        val events = mutableListOf<String>()
        fun post(enabled: Boolean, importance: Int?) =
            plan.postEach(enabled, importance, notify = { events.add("post ${it.id}") }, shown = { events.add("shown $it") })
        post(enabled = false, importance = IMPORTANCE_HIGH)  // POST_NOTIFICATIONS denied or notifications off
        post(enabled = true, importance = IMPORTANCE_NONE)  // the Reminders channel blocked
        post(enabled = true, importance = null)  // no Reminders channel
        assertEquals(emptyList<String>(), events)
        post(enabled = true, importance = IMPORTANCE_HIGH)
        assertEquals(listOf("post a", "shown {a=1}"), events)
    }

    @Test fun anAlertWhosePostFailedStaysNewForTheNextRead() {
        val plan = AlarmPlan.of(state(null, alert("a", true), alert("b", true), alert("c", true)), emptySet())
        val shown = mutableListOf<Map<String, Long>>()
        assertThrows(SecurityException::class.java) {
            plan.postEach(true, IMPORTANCE_HIGH, notify = { if (it.id == "b") throw SecurityException("no notifications") },
                shown = { shown.add(it) })
        }
        assertEquals(listOf(mapOf("a" to 1L)), shown)
    }

    @Test fun eachMicrophoneWaiterHearsTheAnswerEvenWhenAnotherThrows() {
        val waiting = Waiters<Boolean>()
        val heard = mutableListOf<String>()
        val failed = mutableListOf<String>()
        waiting += { heard.add("echo $it") }
        waiting += { throw IllegalStateException("page gone") }
        waiting += { heard.add("recording $it") }
        waiting.answer(true) { failed.add(it.message.orEmpty()) }
        assertEquals(listOf("echo true", "recording true"), heard)
        assertEquals(listOf("page gone"), failed)
        // Each hears it once; the next request has its own waiters.
        waiting.answer(false) { failed.add(it.message.orEmpty()) }
        assertEquals(2, heard.size)
        assertEquals(1, failed.size)
    }

    @Test fun theRecorderWritesMonoOpusSmallEnoughForAnHourOnAPhone() {
        assertEquals(1, RecordingFormat.CHANNELS)
        assertEquals(48_000, RecordingFormat.SAMPLE_RATE)
        // About 14 MB an hour, well under audio.max_file_size_mb's default of 1 GiB.
        assertTrue(RecordingFormat.BIT_RATE / 8 * 3600 < 15_000_000)
    }
}

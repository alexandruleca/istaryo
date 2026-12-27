package com.istaryo.satellite

import androidx.activity.ComponentActivity
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class LightsTest {
    private val ceiling = Light("1", "Ceiling", "Kitchen", dims = true)
    private val counter = Light("2", "Counter", "Kitchen", dims = false)
    private val desk = Light("3", "Desk lamp", "Office", dims = true)
    private val bed = Light("4", "Lamp", "Bedroom", dims = true)
    private val guest = Light("5", "Lamp", "Guest room", dims = true)
    private val spots = Light("6", "Bedroom spots", "Bedroom", dims = true)
    private val porch = Light("7", "Porch light", null, dims = false)
    private val all = listOf(ceiling, counter, desk, bed, guest, spots, porch)

    private fun plan(text: String, lights: List<Light> = all) = LightOrder.of(text)?.plan(lights)

    private fun change(text: String, percent: Int?, vararg lights: Light) {
        val plan = plan(text)
        assertTrue("$text: $plan", plan is LightPlan.Change)
        assertEquals(text, lights.toList() to percent, (plan as LightPlan.Change).lights to plan.percent)
    }

    private fun says(text: String, said: String, lights: List<Light> = all) = assertEquals(text, LightPlan.Say(said), plan(text, lights))

    private fun asks(text: String, asked: String) = assertEquals(text, LightPlan.Ask(asked), plan(text))

    @Test fun aCommandTurnsOneLightOnOrOff() {
        change("Turn on the desk lamp", null, desk)
        change("turn the desk lamp off.", 0, desk)
        change("Listen Echo, please switch off the porch light", 0, porch)
        change("Could you turn on the porch light for me please", null, porch)
        change("Porch light off", 0, porch)
        change("turn on the light in the office", null, desk)
        change("turn on ceiling", null, ceiling)
    }

    @Test fun aRoomTurnsAllItsLights() {
        change("turn off the kitchen lights", 0, ceiling, counter)
        change("turn off the lights in the kitchen", 0, ceiling, counter)
        change("turn off all the lights in the kitchen", 0, ceiling, counter)
        change("turn on the kitchen", null, ceiling, counter)
        change("Bedroom lights on", null, bed, spots)
        change("turn off all the lights", 0, *all.toTypedArray())
    }

    @Test fun aLampInARoomIsThatLampAlone() {
        change("turn on the lamp in the bedroom", null, bed)
        change("turn on the guest room lamp", null, guest)
        change("dim the bedroom spots to 20%", 20, spots)
    }

    @Test fun aBrightnessIsAPercentageInDigitsOrWords() {
        for (text in listOf("dim the desk lamp to 40%", "set the desk lamp to 40 percent", "set desk lamp to 40", "turn the desk lamp down to forty per cent",
            "turn on the desk lamp at 40 percent", "Desk lamp 40%".let { "make the $it" })) change(text, 40, desk)
        change("set the desk lamp to fifty five percent", 55, desk)
        change("set the desk lamp to half", 50, desk)
        change("set the desk lamp to a hundred percent", 100, desk)
        change("dim the desk lamp to 0 percent", 0, desk)
        change("dim the desk lamp", LightOrder.DIMMED, desk)
        change("brighten the desk lamp", 100, desk)
        says("set the desk lamp to 140 percent", "Choose a brightness from 0 to 100 percent.")
    }

    @Test fun whatMatchesNoneOrSeveralChangesNothing() {
        says("turn off the attic light", "I found no light or room called attic.")
        asks("turn off the lamp", "I found Lamp in Bedroom and Lamp in Guest room. Say which one.")
        asks("turn off the lights", "Which lights? Say a room or a light, or say all the lights.")
        says("dim the porch light to 30 percent", "Porch light can only be turned on or off.")
        says("turn off the kitchen lights and turn on the desk lamp", "Ask for one light or room at a time.")
        says("turn off the kitchen lights", "Google Home shared no lights with Ranyar.", emptyList())
    }

    @Test fun whatIsNotACommandAboutALightGoesToChat() {
        for (text in listOf("how do I turn off the kitchen lights from Home Assistant", "what did we decide about the lights",
            "turn on the TV", "turn on light mode in the editor", "set the volume to 40 percent", "turn off", "lights", "", "?",
            "switch to the other branch", "make a note that the porch light is off", "remind me to turn off the lights at nine",
            "the kitchen lights are on")) assertNull(text, plan(text))
    }

    @Test fun echoSaysWhatHappenedAndWhatDidNot() {
        fun said(text: String, vararg failed: Light) = (plan(text) as LightPlan.Change).said(failed.toList())
        assertEquals("Desk lamp is off.", said("turn off the desk lamp"))
        assertEquals("Desk lamp is at 40 percent.", said("set the desk lamp to 40 percent"))
        assertEquals("Kitchen lights are on.", said("turn on the kitchen lights"))
        assertEquals("Ceiling is on. Counter did not answer.", said("turn on the kitchen lights", counter))
        assertEquals("Ceiling and Counter did not answer.", said("turn on the kitchen lights", ceiling, counter))
        assertEquals("Ceiling is at 40 percent. Counter cannot be dimmed.", said("dim the kitchen lights to 40 percent"))
        assertEquals("All the lights are off.", said("turn off all the lights"))
    }

    private class Home(var lights: Result<List<Light>>, var consent: Result<Boolean> = Result.success(true)) : HomeLights {
        var lists = 0
        var heaters = emptyList<Heater>()
        val changes = mutableListOf<Pair<List<Light>, Int?>>()
        val warmths = mutableListOf<Warmth>()
        var speakers = emptyList<Speaker>()
        val requests = mutableListOf<Pair<List<Speaker>, String>>()
        val levels = mutableListOf<Pair<Speaker, Int>>()
        var taken = true
        override fun ask(activity: ComponentActivity, then: (Result<Boolean>) -> Unit) = then(consent)
        override fun list(then: (Result<List<Light>>) -> Unit) {
            lists++
            then(lights)
        }
        override fun set(lights: List<Light>, percent: Int?, then: (List<Light>) -> Unit) {
            changes += lights to percent
            then(emptyList())
        }
        override fun rooms(then: (Result<List<String>>) -> Unit) = then(lights.map { listOf("Kitchen", "Living room") })
        override fun heaters(then: (Result<List<Heater>>) -> Unit) = then(lights.map { heaters })
        override fun heat(changes: List<Warmth>, then: (List<Heater>) -> Unit) {
            warmths += changes
            then(emptyList())
        }
        override fun speakers(then: (Result<List<Speaker>>) -> Unit) = then(lights.map { speakers })
        override fun ask(speakers: List<Speaker>, request: SpeakerRequest, then: (Boolean) -> Unit) {
            requests += speakers to request.sentence
            then(taken)
        }
        override fun volume(levels: List<Pair<Speaker, Int>>, then: (List<Speaker>) -> Unit) {
            this.levels += levels
            then(emptyList())
        }
    }

    private class Kept(override var on: Boolean = false) : Lights.Kept

    private fun heard(lights: Lights, text: String, unlocked: Boolean = false): String? {
        val answers = mutableListOf<String?>()
        lights.hear(text, unlocked) { answers += it }
        assertEquals("$text is answered once", 1, answers.size)
        return answers.single()
    }

    @Test fun nothingReachesGoogleUntilThePersonConnectsOrForOtherWords() {
        val home = Home(Result.success(all))
        val kept = Kept()
        val lights = Lights(home, kept)
        assertNull(heard(lights, "turn off the desk lamp"))
        assertEquals(0, home.lists)
        kept.on = true
        assertNull(heard(lights, "what is on my board"))
        assertEquals(0, home.lists)
        assertEquals("Desk lamp is off.", heard(lights, "turn off the desk lamp"))
        assertEquals(listOf(listOf(desk) to 0), home.changes)
    }

    @Test fun aCommandThatWentOnMeanwhileChangesNothing() {
        val home = Home(Result.success(all))
        val lights = Lights(home, Kept(on = true))
        lights.hear("turn off the desk lamp", begins = { false }) { throw AssertionError("nothing is said about it") }
        assertTrue(home.changes.isEmpty())
        // What changes nothing does not ask.
        lights.hear("what is on my board", begins = { throw AssertionError() }) { assertNull(it) }
    }

    @Test fun aCommandWithoutAValueIsAskedAbout() {
        val home = Home(Result.success(all))
        var clock = 0L
        val lights = Lights(home, Kept(on = true)) { clock }
        fun after(command: String, reply: String): String? {
            heard(lights, command)
            return heard(lights, reply)
        }
        assertEquals("Desk lamp: on, off, or what percentage?", heard(lights, "set the desk lamp"))
        assertTrue(lights.asks)
        assertTrue("nothing has changed", home.changes.isEmpty())
        assertEquals("Desk lamp is at 40 percent.", heard(lights, "40 percent"))
        assertFalse(lights.asks)
        assertEquals("Kitchen lights: on, off, or what percentage?", heard(lights, "Set the kitchen"))
        assertEquals("Porch light: on or off?", heard(lights, "change the porch light"))
        for ((reply, said) in listOf("off" to "off", "turn it off please" to "off", "on" to "on", "to forty" to "at 40 percent", "make it 40%" to "at 40 percent", "half" to "at 50 percent"))
            assertEquals(reply, "Desk lamp is $said.", after("set the desk lamp", reply))
        // Another command, a question, and too late.
        assertEquals("Porch light is on.", after("set the desk lamp", "turn on the porch light"))
        assertNull(after("set the desk lamp", "what is on my board"))
        assertNull(heard(lights, "40 percent"))
        assertEquals("All right.", after("set the desk lamp", "never mind"))
        heard(lights, "set the desk lamp")
        clock += Lights.ANSWER_MS
        assertNull(heard(lights, "off"))
    }

    @Test fun whichOneIsAnsweredWithItsNameAlone() {
        val home = Home(Result.success(all))
        val lights = Lights(home, Kept(on = true)) { 0 }
        heard(lights, "turn off the lamp")
        assertEquals("Lamp is off.", heard(lights, "the bedroom one"))
        assertEquals(listOf(bed) to 0, home.changes.last())
        heard(lights, "dim the lights to 20 percent")
        assertEquals("Desk lamp is at 20 percent.", heard(lights, "the office"))
        heard(lights, "turn off the lamp")
        assertNull("another sentence goes to Chat", heard(lights, "what is on my board"))
        assertEquals(2, home.changes.size)
    }

    @Test fun onlyTheNameOfALightOrARoomIsAskedAbout() {
        val lights = Lights(Home(Result.success(all)), Kept(on = true)) { 0 }
        for (text in listOf("set the study", "set a reminder", "change the plan", "put milk on the list", "turn the page", "switch to the other branch"))
            assertNull(text, heard(lights, text))
        assertFalse(lights.asks)
    }

    @Test fun withoutAnAnswerFromGoogleOnlyWordsAboutLightsSaySo() {
        val home = Home(Result.failure(java.io.IOException("no network")))
        val lights = Lights(home, Kept(on = true))
        assertEquals("Google Home did not answer. Check the network, then try again.", heard(lights, "turn off the kitchen lights"))
        assertNull(heard(lights, "turn on the TV"))
        assertTrue(home.changes.isEmpty())
    }

    @Test fun aRoomIsItsLightsAndWithDegreesItsHeating() {
        val home = Home(Result.success(all)).apply { heaters = listOf(Heater("h", "Thermostat", "Kitchen", Heater.Mode.HEATS, 2000), Heater("g", "Thermostat", "Attic", Heater.Mode.HEATS, 2000)) }
        val lights = Lights(home, Kept(on = true)) { 0 }
        assertEquals("Ceiling is at 21 percent. Counter cannot be dimmed.", heard(lights, "set the kitchen to 21"))
        assertEquals("Kitchen thermostat is set to 21 degrees.", heard(lights, "set the kitchen to 21 degrees"))
        assertEquals("Kitchen lights: on, off, or what percentage?", heard(lights, "set the kitchen"))
        assertEquals("Kitchen thermostat is set to 22 degrees.", heard(lights, "22 degrees"))
        assertEquals("a room without lights", "Attic thermostat: what temperature?", heard(lights, "set the attic"))
        assertEquals("Attic thermostat is set to 18.5 degrees.", heard(lights, "18.5"))
        assertEquals(listOf(2100, 2200, 1850), home.warmths.map { it.to })
        assertEquals(1, home.changes.size)
    }

    @Test fun theHeatingAsksForWhatIsMissing() {
        val home = Home(Result.success(all)).apply { heaters = listOf(Heater("h", "Thermostat", "Kitchen", Heater.Mode.HEATS, 2000), Heater("g", "Thermostat", "Attic", Heater.Mode.HEATS, 2000)) }
        val lights = Lights(home, Kept(on = true)) { 0 }
        assertEquals("Which room? Say its name, or say all of them.", heard(lights, "set the heating"))
        assertEquals("Attic thermostat: what temperature?", heard(lights, "the attic"))
        assertTrue("nothing has changed", home.warmths.isEmpty())
        assertEquals("Attic thermostat is set to 24 degrees.", heard(lights, "twenty four degrees"))
        assertEquals("Which room? Say its name, or say all of them.", heard(lights, "turn the heating down"))
        assertEquals("Kitchen thermostat and Attic thermostat are set to 19 degrees.", heard(lights, "all of them"))
        heard(lights, "set the heating to 24")
        assertEquals("All right.", heard(lights, "never mind"))
        heard(lights, "set the heating to 24")
        assertNull("another question", heard(lights, "what is on my board"))
        home.lights = Result.failure(java.io.IOException("no network"))
        assertEquals("Google Home did not answer. Check the network, then try again.", heard(lights, "set the heating to 24"))
        assertNull(heard(lights, "what is the temperature in Paris"))
        assertEquals(3, home.warmths.size)
    }

    @Test fun aSpeakerIsAskedOnlyInTheUnlockedApp() {
        val kitchen = Speaker("k", "Speaker", "Kitchen", 40)
        val office = Speaker("o", "Office speaker", "Office", 50)
        val home = Home(Result.success(all)).apply { speakers = listOf(kitchen, office) }
        val lights = Lights(home, Kept(on = true)) { 0 }
        for (text in listOf("play christmas songs on the kitchen speaker", "stop the music in the kitchen", "set the kitchen speaker to 40 percent"))
            assertNull("$text waits for the PIN", heard(lights, text))
        assertEquals("I passed \"play christmas songs\" on to Kitchen speaker, but I cannot see whether it plays.", heard(lights, "Play Christmas songs on kitchen speaker", unlocked = true))
        assertEquals("Which speaker? I found Kitchen speaker and Office speaker.", heard(lights, "play some jazz", unlocked = true))
        assertNull("the answer waits for the PIN too", heard(lights, "the office"))
        heard(lights, "play some jazz", unlocked = true)
        assertEquals("I passed \"play some jazz\" on to Office speaker, but I cannot see whether it plays.", heard(lights, "the office one", unlocked = true))
        heard(lights, "turn the volume down", unlocked = true)
        assertEquals("I set Kitchen speaker to 30 percent. I set Office speaker to 40 percent.", heard(lights, "all of them", unlocked = true))
        assertEquals("I passed \"pause the music\" on to Kitchen speaker, but I cannot see whether it worked.", heard(lights, "pause the music in the kitchen", unlocked = true))
        home.taken = false
        assertEquals("That failed. Google Home did not confirm that Kitchen speaker got \"stop the music\".", heard(lights, "stop the music in the kitchen", unlocked = true))
        assertEquals(listOf("play christmas songs", "play some jazz", "pause the music", "stop the music"), home.requests.map { it.second })
        assertEquals("Desk lamp is off.", heard(lights, "turn off the desk lamp", unlocked = true))
        assertNull(heard(lights, "play a word game", unlocked = true))
    }

    @Test fun theCardShowsTheLightsUntilTheyAreTurnedOff() {
        val lights = Lights(Home(Result.success(all)).apply { heaters = listOf(Heater("h", "Thermostat", null, Heater.Mode.HEATS, 2000)) }, Kept(on = true))
        val card = JSONObject(lights.card("read").let { lights.card(null) })
        assertTrue(card.getBoolean("on"))
        assertEquals(listOf("Bedroom spots", "Lamp", "Lamp", "Ceiling", "Counter", "Desk lamp", "Porch light", "Thermostat"),
            card.getJSONArray("lights").let { rows -> List(rows.length()) { rows.getJSONObject(it).getString("name") } })
        val off = JSONObject(lights.card("off"))
        assertFalse(off.getBoolean("on"))
        assertEquals(0, off.getJSONArray("lights").length())
        assertFalse(JSONObject(Lights(null, Kept(on = true)).card("read")).getBoolean("available"))
    }
}

package com.istaryo.satellite

import com.istaryo.satellite.Heater.Mode
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class HeatingTest {
    private val bedroom = Heater("1", "Thermostat", "Bedroom", Mode.HEATS, target = 2000, now = 1950)
    private val left = Heater("2", "Left radiator", "Living room", Mode.HEATS, target = 2100, now = 2080)
    private val right = Heater("3", "Right radiator", "Living room", Mode.HEATS, target = 2100)
    private val bathroom = Heater("4", "Bathroom", "Bathroom", Mode.OFF, target = null, now = 1700)
    private val cooler = Heater("5", "Office climate", "Office", Mode.COOLS, target = 2400, now = 2550)
    private val all = listOf(bedroom, left, right, bathroom, cooler)
    private val one = listOf(bedroom)

    private fun plan(text: String, heaters: List<Heater> = all) = HeatOrder.of(text)?.plan(heaters)

    private fun sets(text: String, vararg changes: Warmth, heaters: List<Heater> = all) {
        val plan = plan(text, heaters)
        assertTrue("$text: $plan", plan is LightPlan.Heat)
        assertEquals(text, changes.map { Triple(it.heater, it.to, it.on) }, (plan as LightPlan.Heat).changes.map { Triple(it.heater, it.to, it.on) })
    }

    private fun says(text: String, said: String, heaters: List<Heater> = all) = assertEquals(text, LightPlan.Say(said), plan(text, heaters))

    private fun asks(text: String, asked: String) = assertEquals(text, LightPlan.Ask(asked), plan(text))

    @Test fun theOnlyThermostatIsMeant() {
        for (text in listOf("Set the heating to 24 degrees", "set heating to 24", "Listen Echo, set the heating to 24°", "set the heating to 24°C", "set heating to 24 C",
            "set the temperature to twenty four degrees", "could you please turn the heating up to 24", "make it 24 degrees", "put the thermostat at 24 degrees Celsius",
            "set the heat to 24 now please", "heating to 24", "turn the heating on at 24 degrees", "raise the temperature to 24"))
            sets(text, Warmth(bedroom, 2400), heaters = one)
        sets("set heating to 5", Warmth(bedroom, 500), heaters = one)
        for (text in listOf("set the heating to 21.5", "set the heating to 21 and a half", "set the heating to twenty one and a half degrees", "set the heating to 21,5 degrees",
            "set the heating to twenty one point five", "set the heating to 21½°")) sets(text, Warmth(bedroom, 2150), heaters = one)
    }

    @Test fun aNameOrARoomChoosesTheThermostat() {
        for (text in listOf("set the bedroom to 21 degrees", "make the bedroom 21 degrees", "set the heating in the bedroom to 21", "set the bedroom thermostat to 21",
            "heat the bedroom to 21", "bedroom heating to 21")) sets(text, Warmth(bedroom, 2100))
        sets("set the living room to 22 degrees", Warmth(left, 2200), Warmth(right, 2200))
        sets("set the left radiator to 22", Warmth(left, 2200))
        sets("set all the radiators to 18 degrees", Warmth(bedroom, 1800), Warmth(left, 1800), Warmth(right, 1800), Warmth(bathroom, 1800, on = true))
    }

    @Test fun upAndDownAreOneDegreeUnlessSaid() {
        sets("turn the heating up", Warmth(bedroom, 2100), heaters = one)
        sets("turn down the heating a bit", Warmth(bedroom, 1900), heaters = one)
        sets("turn the bedroom heating down by two degrees", Warmth(bedroom, 1800))
        sets("lower the temperature in the bedroom by 1.5 degrees", Warmth(bedroom, 1850))
        sets("raise the heating by a degree", Warmth(bedroom, 2100), heaters = one)
        says("turn the heating up in the bedroom", "Bedroom thermostat is set to 30 degrees and takes 5 to 30 degrees, so I have not changed it.", listOf(bedroom.copy(target = 3000)))
        says("turn up the bathroom heating", "Bathroom is off. Say a temperature to turn it on.")
        says("turn the heating up", "Bedroom thermostat does not say what it is set to. Say a temperature.", listOf(bedroom.copy(target = null)))
    }

    @Test fun onAndOffWhereTheThermostatCan() {
        sets("turn the heating off", Warmth(bedroom, on = false), heaters = one)
        sets("turn the heating off in the bedroom", Warmth(bedroom, on = false))
        sets("turn off the heating in the living room", Warmth(left, on = false), Warmth(right, on = false))
        sets("bathroom heating on", Warmth(bathroom, on = true))
        sets("set the bathroom to 21 degrees", Warmth(bathroom, 2100, on = true))
        says("turn off the bathroom heating", "Bathroom is already off.")
        says("turn on the bedroom heating", "Bedroom thermostat is already on, set to 20 degrees.")
        says("turn off the heating", "Bedroom thermostat cannot be turned on or off from here, so I have not changed it.", listOf(bedroom.copy(switches = false)))
    }

    @Test fun whatIsOutOfRangeOrCoolsStaysAsItIs() {
        for (text in listOf("set the heating to 40 degrees", "set the heating to 4", "set the heating to minus 5 degrees", "set the heating to -5", "set the bedroom to 200 degrees",
            "turn the heating up to 31")) says(text, "Choose a temperature from 5 to 30 degrees.")
        says("set the office to 24 degrees", "Office climate is set to cooling, at 24 degrees, so I have not changed it.")
        says("turn off the office heating", "Office climate is set to cooling, at 24 degrees, so I have not changed it.")
        says("set the heating to 5", "Bedroom thermostat is set to 20 degrees and takes 7 to 28 degrees, so I have not changed it.", listOf(bedroom.copy(least = 700, most = 2800)))
        says("set the heating to 21", "Bedroom thermostat is not set to heating, so I have not changed it.", listOf(bedroom.copy(mode = Mode.OTHER)))
    }

    @Test fun fahrenheitCountsWhenItIsSaidOrShown() {
        sets("set the heating to 68 degrees Fahrenheit", Warmth(bedroom, 2000), heaters = one)
        sets("set the heating to 72°F", Warmth(bedroom, 2222), heaters = one)
        val shown = bedroom.copy(fahrenheit = true)
        sets("set the heating to 68", Warmth(shown, 2000), heaters = listOf(shown))
        sets("set the heating to 20 celsius", Warmth(shown, 2000), heaters = listOf(shown))
        sets("turn the heating up", Warmth(shown, 2056), heaters = listOf(shown))
        says("set the heating to 24", "Choose a temperature from 41 to 86 degrees Fahrenheit.", listOf(shown))
        assertEquals("Bedroom thermostat is set to 72 degrees Fahrenheit.", (plan("set the heating to 72 fahrenheit", one) as LightPlan.Heat).said(emptyList()))
    }

    @Test fun whatMatchesNoneOrSeveralChangesNothing() {
        asks("set the heating to 24", "Which room? Say its name, or say all of them.")
        asks("turn the heating off", "Which room? Say its name, or say all of them.")
        assertEquals(LightPlan.Ask("I found Big window heater and Small window heater. Say which one."),
            plan("set the window heater to 20", listOf(left.copy(name = "Big window heater"), left.copy(name = "Small window heater"))))
        says("set the attic heating to 20", "I found no thermostat or room called attic.")
        says("set the fridge temperature to 5 degrees", "I found no thermostat or room called fridge.", one)
        says("set the heating to 21", "Google Home shared no thermostat with Ranyar.", emptyList())
    }

    @Test fun aQuestionReadsTheThermostat() {
        for (text in listOf("What is the temperature in the bedroom?", "what's the bedroom temperature", "tell me the temperature in the bedroom", "how warm is it in the bedroom",
            "what is the heating in the bedroom set to")) says(text, "Bedroom thermostat measures 19.5 degrees and is set to 20 degrees.")
        says("what is the temperature", "Bedroom thermostat measures 19.5 degrees and is set to 20 degrees.", one)
        says("how cold is the bathroom", "Bathroom measures 17 degrees and is off.")
        says("what is the temperature in the office", "Office climate measures 25.5 degrees and cools to 24 degrees.")
        asks("what is the temperature", "Which room? Say its name, or say all of them.")
    }

    @Test fun aRoomsTemperatureIsReadHoweverItIsAsked() {
        for (text in listOf("What's the temperature like in the bedroom?", "what temperature is it in the bedroom", "what temperature is the bedroom", "what temperature do we have in the bedroom",
            "could you tell me what the temperature is in the bedroom", "do you know what the temperature is in the bedroom", "tell me what the temperature in the bedroom is",
            "what is the temperature in the bedroom right now", "what is the temperature right now in the bedroom", "what's the current temperature in my bedroom", "give me the temperature in the bedroom",
            "check the bedroom temperature", "how's the temperature in the bedroom", "what's the temp in the bedroom", "what is the bedroom's temperature", "how many degrees are there in the bedroom",
            "how many degrees is it in the bedroom", "how warm is it in the bedroom right now", "tell me how warm it is in the bedroom", "is it cold in the bedroom", "is the bedroom warm",
            "what does the bedroom thermostat say", "temperature in the bedroom", "the temperature in the bedroom", "bedroom temperature", "Listen Echo, what's the bedroom temperature please"))
            says(text, "Bedroom thermostat measures 19.5 degrees and is set to 20 degrees.")
        for (text in listOf("what does the thermostat say", "what's the temperature inside", "what is the temperature in here", "is it warm in here", "what is the temperature in the house"))
            says(text, "Bedroom thermostat measures 19.5 degrees and is set to 20 degrees.", one)
        for (text in listOf("what is the temperature in the bedroom and in the bathroom", "how warm is it in the bedroom and the bathroom"))
            says(text, "Bedroom thermostat measures 19.5 degrees and is set to 20 degrees. Bathroom measures 17 degrees and is off.")
        assertNull("one of the two is no room", plan("what is the temperature in the bedroom and in Paris"))
    }

    @Test fun aSensorIsReadAndNeverTold() {
        val sensor = Heater("6", "Temperature sensor", "Study", Mode.MEASURES, target = null, now = 2230)
        says("what is the temperature in the study", "Study temperature sensor measures 22.3 degrees.", one + sensor)
        says("what is the temperature in the study", "Study temperature sensor does not say how warm it is.", listOf(sensor.copy(now = null)))
        sets("set the heating to 24", Warmth(bedroom, 2400), heaters = one + sensor)
        says("set the study heating to 24", "I found no thermostat or room called study.", one + sensor)
    }

    @Test fun aRoomWhereNothingMeasuresIsSaidToBeOne() {
        val rooms = listOf("Kitchen", "Living room")
        val none = LightPlan.Say("I know no thermostat or temperature sensor in the Kitchen, so I cannot say how warm it is.")
        for (text in listOf("what is the temperature in the kitchen", "how warm is the kitchen", "what is the kitchen's temperature"))
            assertEquals(text, none, HeatOrder.of(text)?.missing(rooms))
        for (text in listOf("what is the temperature in Paris", "how cold is it outside", "how hot is the sun", "what is the temperature")) assertNull(text, HeatOrder.of(text)?.missing(rooms))
    }

    @Test fun whatIsNotAboutTheHeatingGoesElsewhere() {
        for (text in listOf("what is the temperature in Paris", "what is the temperature outside", "what is the best temperature for sleeping", "how hot is the sun", "how cold is it outside",
            "what is the temperature today", "temperature in Paris", "is it warm outside", "is it cold", "is the coffee hot", "what is the temperature of the sun", "how many degrees are in a circle",
            "set the oven to 200 degrees", "set the bedroom to 21", "make a note that the heating is at 21 degrees", "the heating is at 21 degrees", "I set the heating to 21 degrees",
            "turn the heating off at 10", "turn the heating on at 7", "set the heating to 21 at 7 pm", "turn on the heat lamp", "turn off the desk lamp", "set the volume to 40",
            "wake me at 7", "what did we decide about the heating", "remind me to turn off the heating", "turn", "set", "", "24")) assertNull(text, plan(text, one))
        for (text in listOf("set it", "set the heating schedule", "set a reminder", "set the heating to 21 at 7", "change the plan")) assertNull(text, HeatOrder.begun(text)?.plan(one))
        assertEquals(LightPlan.Ask("Bedroom thermostat: what temperature?"), HeatOrder.begun("change the thermostat")?.plan(one))
    }

    @Test fun echoSaysWhatHappenedAndWhatDidNot() {
        fun said(text: String, vararg failed: Heater, heaters: List<Heater> = all) = (plan(text, heaters) as LightPlan.Heat).said(failed.toList())
        assertEquals("Bedroom thermostat is off.", said("turn the heating off", heaters = one))
        assertEquals("Left radiator and Right radiator are set to 22.5 degrees.", said("set the living room to 22.5 degrees"))
        assertEquals("Left radiator is set to 22 degrees. Right radiator did not answer.", said("set the living room to 22 degrees", right))
        assertEquals("Bedroom thermostat, Left radiator and Right radiator are set to 18 degrees. Bathroom is on and set to 18 degrees. " +
            "Office climate is set to cooling, at 24 degrees, so I have not changed it.", said("set all the heating to 18 degrees"))
        assertEquals("Bedroom thermostat did not answer.", said("set the heating to 22", bedroom, heaters = one))
    }

    @Test fun aWholeCommandIsAnsweredAtOnce() {
        assertEquals(Pause.SHORT, Pause.after("set the heating to 24 degrees"))
        assertEquals(Pause.LONG, Pause.after("set the heating"))
        assertEquals("the room may follow", Pause.ORDINARY, Pause.after("what is the temperature"))
    }
}

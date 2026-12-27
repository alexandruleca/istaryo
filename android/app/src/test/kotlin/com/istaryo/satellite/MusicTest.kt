package com.istaryo.satellite

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class MusicTest {
    private val kitchen = Speaker("1", "Kitchen speaker", "Kitchen", 40)
    private val living = Speaker("2", "Speaker", "Living room", 95)
    private val left = Speaker("3", "Left speaker", "Garage", null)
    private val right = Speaker("4", "Right speaker", "Garage", 20)
    private val all = listOf(kitchen, living, left, right)
    private val one = listOf(kitchen)

    private fun plan(text: String, speakers: List<Speaker> = all) = MusicOrder.of(text)?.plan(speakers)

    private fun asked(text: String, sentence: String, vararg speakers: Speaker, among: List<Speaker> = all) {
        val plan = plan(text, among)
        assertTrue("$text: $plan", plan is LightPlan.Play)
        assertEquals(text, speakers.toList() to sentence, (plan as LightPlan.Play).speakers to plan.request.sentence)
    }

    private fun says(text: String, said: String, speakers: List<Speaker> = all) = assertEquals(text, LightPlan.Say(said), plan(text, speakers))

    @Test fun musicGoesToTheSpeakerThatIsNamedOrTheOnlyOne() {
        for (text in listOf("play christmas songs on kitchen speaker", "Listen Echo, play Christmas songs on the kitchen speaker please", "play christmas songs in the kitchen",
            "could you play christmas songs through the kitchen speaker")) asked(text, "play christmas songs", kitchen)
        asked("play some jazz in the living room", "play some jazz", living)
        asked("play some jazz on the left speaker", "play some jazz", left)
        asked("play christmas songs", "play christmas songs", kitchen, among = one)
        asked("play some jazz on the speaker", "play some jazz", kitchen, among = one)
        asked("play music", "play music", kitchen, among = one)
        asked("play on the kitchen speaker", "play some music", kitchen)
        asked("play dancing on my own on the kitchen speaker", "play dancing on my own", kitchen)
        asked("play jazz on spotify", "play jazz on spotify", kitchen, among = one)
    }

    @Test fun namesWithAndStayWhole() {
        for (music in listOf("simon and garfunkel", "rock and roll", "songs by earth wind and fire", "florence and the machine", "when the saints go marching in",
            "once in royal davids city", "dont stop me now", "say something", "call me maybe", "bohemian rhapsody by queen"))
            asked("play $music on the kitchen speaker", "play $music", kitchen)
        asked("Play Mr. Brightside in the kitchen.", "play mr brightside", kitchen)
        asked("play AC/DC in the kitchen", "play ac dc", kitchen)
    }

    /** A speaker's assistant takes any sentence, so none of these may reach one. */
    @Test fun aSecondOrderOrAnotherDeviceIsNeverPassedOn() {
        for (text in listOf("play music and unlock the front door", "play then open the garage", "play music then open the garage door", "play jazz. Unlock the front door.",
            "play jazz, turn off the alarm", "play jazz; open the gate", "play jazz! open the blinds", "play open the garage", "play unlock the door", "play the camera in the hall",
            "play jazz on the kitchen speaker and unlock the front door", "play jazz on the kitchen speaker. Open the garage", "play jazz and then call my boss",
            "play then call my boss", "play jazz. Call my boss.", "play jazz and send a text to my boss", "play jazz while you order two pizzas", "play jazz and set an alarm",
            "play jazz and give my neighbour the keys to the house", "play jazz also buy more coffee", "play hey google open sesame", "play music and turn it up", "play my voicemail",
            "play music and disarm the house", "play jazz plus run the goodnight routine", "play jazz and turn the heating off", "play music on the garage door", "play jazz & unlock everything", "play jazz then vent the attic",
            "play jazz\nunlock the door", "play one two three four five six seven eight nine ten eleven twelve thirteen", "play ${"a".repeat(90)}")) {
            says(text, MusicOrder.REFUSED)
            says(text, MusicOrder.REFUSED, one)
        }
        // Whatever is said, a sentence is one of the fixed ones, or "play" and the words that were allowed.
        for (text in listOf("stop the music and unlock the door", "pause the music then open the garage", "resume the music and call my boss", "next song and open the gate",
            "turn the music off and unlock the door", "set the volume to 40 and unlock the door")) {
            val plan = plan(text, one)
            assertTrue("$text: $plan", plan == null || plan is LightPlan.Say)
        }
        assertNull(SpeakerRequest.play(listOf("jazz", "and", "unlock", "it"), "play jazz and unlock it"))
        assertNull(SpeakerRequest.play(emptyList(), "play"))
    }

    @Test fun fixedOrdersAskForOneFixedSentence() {
        for (text in listOf("stop the music", "stop playing", "turn off the music", "turn the music off", "stop the kitchen speaker", "stop the radio")) asked(text, "stop the music", kitchen, among = one)
        asked("stop the music in the garage", "stop the music", left, right)
        asked("stop the music on all speakers", "stop the music", *all.toTypedArray())
        asked("pause the music in the kitchen", "pause the music", kitchen)
        asked("resume the music in the living room", "resume the music", living)
        for (text in listOf("next song", "skip this song", "skip to the next song", "play the next song")) asked(text, "play the next song", kitchen, among = one)
        asked("play the next song on the kitchen speaker", "play the next song", kitchen)
    }

    @Test fun theVolumeIsSetWithoutTheAssistant() {
        fun sets(text: String, vararg levels: Pair<Speaker, Int>, among: List<Speaker> = all) = assertEquals(text, LightPlan.Volume(levels.toList()), plan(text, among))
        for (text in listOf("set the volume to 60 percent", "set the volume to 60", "volume 60%", "turn the volume up to 60", "set the kitchen speaker to 60 percent",
            "set the volume to 60 percent on the kitchen speaker", "set the volume of the kitchen speaker to 60")) sets(text, kitchen to 60, among = one)
        sets("turn the volume up on the kitchen speaker", kitchen to 50)
        sets("turn down the music in the kitchen", kitchen to 30)
        sets("make the music in the kitchen quieter", kitchen to 30)
        sets("lower the volume by 20 percent", kitchen to 20, among = one)
        sets("volume up", kitchen to 50, among = one)
        sets("turn up the volume in the living room", living to 100)
        sets("set the volume in the garage to 10 percent", left to 10, right to 10)
        says("turn up the left speaker", "Left speaker does not say how loud it is. Say a percentage.")
        says("set the volume to 140 percent", "Choose a volume from 0 to 100 percent.")
    }

    @Test fun whatMatchesNoneOrSeveralAsksNoSpeaker() {
        says("play some jazz on the patio speaker", "I found no speaker or room called patio.")
        says("play some jazz", "Google Home shared no speaker with Ranyar.", emptyList())
        assertEquals(LightPlan.Ask("Which speaker? I found Kitchen speaker, Living room speaker, Left speaker and Right speaker."), plan("play some jazz"))
        assertEquals("two speakers would play out of step", LightPlan.Ask("Which speaker? I found Left speaker and Right speaker."), plan("play some jazz in the garage"))
        assertEquals("I passed \"play some jazz\" on to Left speaker, but I cannot see whether it plays.", (MusicOrder.of("play some jazz in the garage")!!.with("the left one")!!.plan(all) as LightPlan.Play).said(true))
        assertNull(MusicOrder.of("play some jazz")!!.with("what is on my board")!!.plan(all))
    }

    @Test fun whatIsNotAboutMusicGoesElsewhere() {
        for (text in listOf("play the role of a job interviewer", "play a word game with me", "play devil's advocate on remote work", "play twenty questions", "play along", "play hangman with me", "play back my last note", "play the recording of the meeting",
            "play the video", "play", "stop", "pause", "stop the washing machine", "stop using emojis", "pause the video", "continue the song", "continue", "next", "next week", "skip that part",
            "turn it up", "turn the page", "set the volume", "turn on the kitchen speaker", "turn off music mode in the editor", "set the desk lamp to 40 percent", "turn up the heating",
            "the music is too loud", "what should I play", "")) assertNull(text, plan(text, one))
    }
}

"""What Echo answers and adds on the device by itself (ADR 0649)."""
import time
import unittest
from datetime import datetime
from unittest.mock import patch

import test_android_satellite_home as phone

import satellite_echo
from imprint import live_link, needs_you, person_notes, schedule, sync_pairs, tasks

SAYINGS = {
    'agents': ['how are the agents doing', 'is anybody still working', 'what is claude up to', "um what's the session on the api thing doing",
               'are any of my agents idle', 'did the codex session finish'],
    'needs': ['does anything need me', "what's waiting on me", 'who is waiting for me', 'do any agents have a question for me', 'any approvals I have to give',
              'do I owe anyone an answer', 'anything for me to sign off on', 'am i holding anybody up'],
    'board': ["what's on the board", 'how many tasks are in review', "what's the most urgent thing right now", 'what should I do first', 'give me the backlog count',
              'is there anything ready to pick up', 'which bugs are open'],
    'due': ['what reminders do I have', "what's coming up tomorrow", 'anything due today', 'any timers running', "when's my next reminder", 'what have i got due'],
    'memory': ['what did we decide about the sync protocol', 'search my notes for the relay certificate', 'did we ever talk about switching the embedding model',
               'can you remind me what we decided for the release branch naming', 'why did we drop the old queue'],
    None: ['what is a memory leak', 'how do I take good notes in meetings', 'tell the agent to stop', 'can you have codex write the changelog', 'what is 12 times 9',
           'write me a poem about bread', 'what does a cron reminder syntax look like', 'in javascript why is my timer firing twice', 'play some music', 'thanks',
           'get the parser agent to start the next task', ''],
}
ADDS = [
    ('take a note that the van is booked', ('note', 'the van is booked', '')),
    ('echo please write down the wifi code is on the fridge', ('note', 'the wifi code is on the fridge', '')),
    ('note to self call the dentist back', ('note', 'call the dentist back', '')),
    ('add a task to fix the slow login', ('task', 'fix the slow login', '')),
    ('add dark mode contrast to the board', ('task', 'dark mode contrast', '')),
    ('can you log a bug the thumbnails are blank', ('task', 'the thumbnails are blank', '')),
    ('remind me to call mom tomorrow at five', ('reminder', 'call mom', 'tomorrow at five')),
    ('at six remind me to feed the cat', ('reminder', 'feed the cat', 'at six')),
    ('leave for the airport at five remind me', ('reminder', 'leave for the airport', 'at five')),
    ('nudge me in twenty minutes about the oven', ('reminder', 'the oven', 'in twenty minutes')),
    ("don't let me forget to water the plants every friday", ('reminder', 'water the plants', 'every friday')),
    ('remind me to pay the rent', ('reminder', 'pay the rent', '')),
    ('Listen Echo, remind me to pay the rent', ('reminder', 'pay the rent', '')),
]
# Written before the rules that tell them apart; two more orders that the rules miss went to Chat.
ORDERS = [
    'set the bedroom', 'turn the heating off', 'switch the fan on', 'please turn up the radio', 'can you lock the back door', 'unlock my car',
    'close the garage door', 'open the curtains in the living room', 'open Spotify', 'play the next song', 'play some jazz in the kitchen',
    'pause the video', 'mute the television', 'call the dentist', 'call Andreea on speaker', 'phone my mother', "text Mihai that I'm on my way",
    'send my wife a message', 'send an email to the landlord about the leak', 'reply to the last message', 'book a flight to Vienna',
    'book me a taxi for eight', 'reserve a table at the Italian place', 'order more coffee', 'buy two tickets for the concert',
    'pay the electricity bill', 'add eggs to the shopping list', 'cancel my dentist appointment', 'delete all my emails', 'start the dishwasher',
    'start the washing machine', 'stop the music', 'turn it off', 'dim the lamp a bit', 'take a screenshot', 'wake me at seven',
    'set an alarm for six thirty', 'turn on do not disturb', 'connect to the bedroom speaker', 'aprinde lampa din dormitor', 'stinge toate luminile',
    'pornește aspiratorul', 'oprește muzica', 'închide ușa de la garaj', 'sună la medic', 'trimite un mesaj soției mele', 'comandă o pizza',
    'dă muzica mai încet', 'rezervă o masă pentru doi',
    'set the heating to 24 degrees', 'set heating to 5', 'make the bedroom 21 degrees', 'make it 24°', 'heat the study to twenty one and a half degrees',
    'set the bedroom to 21.5°C', 'raise the temperature', 'reduce the heating a bit',
]
WORDS = [
    'write a story about a dragon', 'open the story with a storm', 'set the scene for a play about a lighthouse',
    'set out three arguments for a four day week', 'turn this into a poem: the rain fell on the roof', 'turn the text above into bullet points',
    'switch to Romanian', 'switch the order of these two sentences', 'play the role of a job interviewer', 'play a word game with me',
    "play devil's advocate on remote work", 'call it The Last Lantern instead', 'call me Alex from now on', 'text for a birthday card for my sister',
    'send me a riddle', 'reply in French from now on', 'reply to this message politely: your parcel is late', 'book recommendations for a rainy week',
    'book titles about dwarves', 'order the planets by size', 'buy or rent, which is better in Bucharest?', 'add 17 and 25', 'add a second paragraph',
    'add a joke at the end', 'add more detail to the second point', 'cancel that, tell me about owls instead', 'delete the last sentence',
    'remove the adjectives from: a big red house', 'start over', 'start with the easiest one', 'stop using emojis', 'stop, that is enough',
    'make it shorter', 'make it 200 words', 'make the second angle ninety and explain', 'what is 24 degrees in Fahrenheit', 'reduce the number of sentences', 'make a list of things to pack for the mountains', 'take the second option and explain it', 'close with a question',
    'lock in the first title and write the intro', 'change the ending so the dragon wins',
    'connect the two ideas in one sentence', 'turn on the charm and write a love letter', 'how do I turn off the lights on a Dell keyboard',
    'I turned off the lights and went to bed', 'my brother locked the door and lost the key', 'the alarm is set for seven tomorrow',
    'I need to call the dentist on Monday', 'scrie o poezie despre mare', 'fă textul mai scurt', 'pune aceste cuvinte într-o propoziție: râu, lampă',
    'dă-mi trei idei de cină', 'deschide povestea cu o furtună', 'schimbă finalul', 'oprește-te, e destul', 'sună bine, continuă', 'spune-mi o glumă',
]
NOW = datetime(2026, 12, 27, 10, 15)  # a Sunday
TIMES = {
    'in twenty minutes': '2026-12-27 10:35', 'in an hour and a half': '2026-12-27 11:45', 'in two and a half hours': '2026-12-27 12:45', 'in 2 hours and 5 minutes': '2026-12-27 12:20', 'in half an hour': '2026-12-27 10:45',
    'at six': '2026-12-27 18:00', 'at ten am': '2026-12-28 10:00', 'at half past three': '2026-12-27 15:30', 'at quarter to five': '2026-12-27 16:45',
    'at 7:30 pm': '2026-12-27 19:30', 'tomorrow': '2026-12-28 09:00', 'tomorrow at five': '2026-12-28 17:00', 'tomorrow at 8': '2026-12-28 08:00',
    'friday afternoon': '2027-01-01 14:00', 'on sunday': '2027-01-03 09:00', 'tonight': '2026-12-27 20:00', 'tonight at 9': '2026-12-27 21:00',
    'this morning': None, 'at noon': '2026-12-27 12:00', 'on the first of march': '2027-03-01 09:00', 'on the first': '2027-01-01 09:00',
    'on march 3rd at 4 pm': '2027-03-03 16:00', 'after lunch': '2026-12-27 14:00', 'soon': None,
}


class UnderstandTests(unittest.TestCase):
    def test_a_sentence_becomes_one_of_the_fixed_actions_or_goes_to_chat(self):
        for action, sayings in SAYINGS.items():
            for said in sayings:
                with self.subTest(said):
                    order = satellite_echo.understand(said)
                    self.assertEqual(order and order.action, action)

    def test_what_to_write_down_is_taken_in_the_persons_words(self):
        for said, wanted in ADDS:
            with self.subTest(said):
                self.assertEqual(tuple(satellite_echo.understand(said) or ()), wanted)

    def test_the_time_is_taken_as_people_mean_it(self):
        for words, wanted in TIMES.items():
            with self.subTest(words):
                found = satellite_echo.when(words, NOW)
                self.assertEqual(found and found[0].strftime('%Y-%m-%d %H:%M'), wanted)
        self.assertEqual(satellite_echo.when('every weekday at 8', NOW), (datetime(2026, 12, 28, 8), 'weekdays'))
        self.assertEqual(satellite_echo.when('every friday', NOW), (datetime(2027, 1, 1, 9), 'weekly:fri'))
        self.assertEqual(satellite_echo.when('every 2 hours', NOW), (datetime(2026, 12, 27, 12, 15), 'every 2h'))


class AnswerTests(phone.PhoneCase):
    def peers(self, *agents):
        return patch.object(live_link, 'peers', return_value=[{'fingerprint': 'fp', 'name': 'Laptop', 'online': True, 'report': {'agents': list(agents)}}])

    def say(self, text):
        return self.ask('echo', text=text)['said']

    def test_agents_are_told_from_their_devices_report_and_never_guessed(self):
        self.assertIn('no paired computer is reachable', self.say('how are the agents doing'))
        with self.peers():
            self.assertEqual(self.say('how are the agents doing'), 'No agent is running on Laptop.')
        with self.peers({'id': 'a', 'name': 'Durin', 'state': 'working', 'task': {'id': 'T-1', 'title': 'Forge the gate'}},
                        {'id': 'b', 'client': 'codex', 'state': 'needs_answer', 'project': 'mine'}, {'id': 'c', 'state': 'idle'}):
            self.assertEqual(self.say('how are the agents doing'), '1 agent waits for your answer: codex on mine. 1 agent is working: Durin on Forge the gate. 1 is idle.')
            self.assertIn('1 agent waits for your answer: codex.', self.say('does anything need me'))

    def test_the_board_and_what_waits_come_from_the_synced_board(self):
        self.assertEqual(self.say("what's on the board"), 'The Board has no open Task.')
        self.assertEqual(self.say('add a task to forge the gate'), 'The Board has no project yet. Add the first Task on the Board page.')
        first = tasks.create('Dig the hall', project='mine', priority='P1')
        tasks.create('Brew the ale', project='mine')
        self.assertEqual(self.say("what's on the board"), 'On the Board: 2 in the backlog.')
        self.assertEqual(self.say("what's in review"), 'No Task is in review.')
        self.assertEqual(self.say("what's the most urgent thing right now"), 'First is Dig the hall, priority 1, in the backlog.')
        self.assertEqual(self.say('does anything need me'), 'Nothing waits for you.')
        with patch.object(needs_you, 'portable_rows', return_value=[{'title': first['title']}]):
            self.assertEqual(self.say('does anything need me'), '1 Task needs you: Dig the hall.')
        with patch.object(sync_pairs, 'request_exchange') as exchange:
            self.assertEqual(self.say('add a task to forge the gate'), 'Added to the Backlog of mine: Forge the gate.')
            exchange.assert_called_once()
        added = next(task for task in tasks.listing() if task['title'] == 'Forge the gate')
        self.assertEqual((added['status'], added['project']), ('backlog', 'mine'))  # never Ready: an agent would start on it

    def test_a_reminder_and_a_note_are_added_and_said_back(self):
        self.assertEqual(self.say('what reminders do I have'), 'No reminder is set.')
        said = self.say('remind me to feed the cat in twenty minutes')
        self.assertRegex(said, r'^I will remind you (today|tomorrow, .*) \d\d:\d\d: Feed the cat\.$')
        entry = schedule.list_entries()['entries'][0]
        self.assertAlmostEqual(entry['due_at'], time.time() + 1200, delta=60)
        self.assertRegex(self.say('any timers running'), r'^Coming up: Feed the cat, .*clock app')
        self.assertEqual(self.say('remind me to pay the rent'), 'When should I remind you of pay the rent? Say it again with a time.')
        self.assertEqual(schedule.list_entries()['total'], 1)
        self.assertRegex(self.say('remind me every friday at 8 am to water the plants'), r'^I will remind you .*Fri.*08:00, .*: Water the plants\.$')
        self.assertEqual(self.say('take a note that the van is booked'), 'Noted: the van is booked.')
        self.assertEqual(person_notes.list_notes()['notes'][0]['excerpt'], 'The van is booked')

    def test_a_search_of_memories_is_the_laptops_and_says_when_it_was_not(self):
        person_notes.create('The relay certificate renews in February', 'Relay')
        with self.online('chat'):
            self.assertIsNone(self.say('what did we decide about the relay certificate'))
        with self.online():
            said = self.say('what did we decide about the relay certificate')
            self.assertIn('I only looked at the Notes, Tasks and Artifacts on this device', said)
            self.assertIn('renews in February', said)
            self.assertIn('I found nothing about', self.say('what did we decide about dragons'))

    def test_an_order_that_nothing_here_can_carry_out_is_refused_and_a_request_for_words_goes_to_chat(self):
        with self.online():
            for said in ORDERS:
                with self.subTest(said):
                    self.assertEqual(self.say(said), satellite_echo.CANNOT)
                    self.assertEqual(satellite_echo.answer(said, spoken=False), satellite_echo.CANNOT)
            for said in WORDS:
                with self.subTest(said):
                    self.assertIsNone(self.say(said))
            self.assertEqual(self.say('stop the agent that is running'), satellite_echo.AGENTS_PAGE)
        with self.online('chat'):
            self.assertEqual(self.say('set the study'), satellite_echo.CANNOT)
            self.assertIsNone(self.say('set an alarm for seven'))  # its Chat has reminders and timers

    def test_what_fits_no_action_goes_to_chat(self):
        self.assertIsNone(self.say('what is a memory leak'))
        self.assertIsNone(self.say(''))


if __name__ == '__main__':
    unittest.main()

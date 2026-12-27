"""What Echo answers and does on this device by itself (ADR 0649).

A sentence becomes one of a fixed list of actions or none, by fixed rules in
plain code. An action reads what the device has synced, or adds one Note,
reminder or Task that the person can delete again. Nothing here acts on an
agent, and what fits no rule goes to Chat as before, except an order that
nothing here can carry out: Echo says so (ADR 0651).
"""
from __future__ import annotations

import contextlib
import re
import time
from datetime import date, datetime, timedelta
from typing import NamedTuple

from imprint import live_link, needs_you, person_notes, schedule, sync_pairs, tasks

WORKSPACE = 'default'
SAID = 3  # names read aloud before "and 4 more"
TITLE = 120


class Order(NamedTuple):
    action: str      # agents, needs, board, due, memory, note, reminder or task
    text: str = ''   # what to write down, to be reminded of or to look for
    when: str = ''


# ── From a sentence to an action ─────────────────────────────

_POLITE = re.compile(r"^(?:(?:hey|hi|ok|okay|listen[\s,]+echo|so|um|uh|well|right|alright|and|oh|yeah|please|quick(?:ly)?|echo|now|actually|"
                     r"would you mind|(?:can|could|would|will) you(?: please| just| quickly)?|i(?:'d| would) like (?:you )?to|i (?:want|need) you to|"
                     r"do me a favou?r(?: and)?|go ahead and|just|let's|lets)[\s,]+)+", re.I)
_TAIL = re.compile(r"(?:[\s,]+(?:please|thanks|thank you|will you|would you|okay|ok))+[\s.!?]*$", re.I)

# General questions that share words with the actions: "what is a memory leak", "how do I write a good ticket".
_GENERAL = re.compile(r"^(?:how (?:do|does|can|could|would|should|to)\b(?! (?:the|my|our) )|what (?:does|do) (?:a|an|the) \w+ (?:mean|look|do)|what (?:is|are|does|makes)\b"
                      r"(?! (?:my|our|the|on|in|due|next|coming|left|waiting|ready|scheduled|everyone|every)\b)(?!.* (?:up to|doing|working on)$)|explain|describe|define|write (?:me )?(?:an?|the) (?!note)|tell (?:the|my) |(?:get|have|ask|make|let) (?:the |my )?(?:\w+ )?(?:agent|session|bot|claude|codex|cursor|grok|opencode)\b)|\bwhy (?:do|does|is|are)\b", re.I)
_AGENT = r"(?:agents?|sessions?|bots?|claude(?: code)?|codex|cursor|grok|opencode)"
_ME = r"(?:me|my (?:input|answer|approval|attention|okay|ok|reply|decision|sign ?off|review|permission|go ahead))"
_READ = {
    'needs': [
        rf"\b(?:needs?|needing|wait(?:s|ing)? (?:for|on)|blocked (?:on|by)|stuck (?:on|until|till|without)|pending on|wants?|ask(?:s|ed|ing)?(?: for)?|held up by)\b(?: \w+){{0,3}}? (?:{_ME}|i)\b",
        r"\bfrom me\b", r"\bquestions? for me\b", r"\banything for me to\b", r"\bi holding (?:any|some)(?:one|body)\b", r"\bowe\b.*\b(?:answer|reply|decision|response)\b",
        r"\bi (?:(?:still )?(?:need|have|got|owe)|haven't|havent)\b(?: \w+){0,3}? (?:approved?|answer(?:ed)?|sign(?:ed)? off|unblock|decided?|respond(?:ed)?|reply|replied)\b",
        r"\b(?:any|open|pending|outstanding|waiting|unanswered|what|there)(?: (?:open|pending|unanswered|a|new))? (?:approvals?|questions?|permissions?(?: requests?)?|sign ?-?offs?)\b(?! about| on how)",
    ],
    'agents': [
        rf"\b(?:how(?:'s|'re)?|what(?:'s|'re)?|who(?:'s)?|which|are|is|any|anyone|status|show|list|check|did|has|have|tell me)\b(?: \w+){{0,5}}? {_AGENT}\b",
        rf"\b{_AGENT}\b(?: \w+){{0,3}}? (?:doing|working|running|idle|busy|up to|status|finished|done|stuck|going)\b",
        r"\b(?:who(?:'s| is)|(?:any|every)(?:one|body)(?: \w+){0,2}?) (?:working|running|busy|idle|coding|done|finished|doing)\b",
    ],
    'due': [
        r"\b(?:what(?:'s)?|which|any|show|list|read|tell|do i have|is there|how many|when(?:'s)?|are|got)\b.*\b(?:reminders?|timers?|alarms?|deadlines?)\b",
        r"\b(?:what(?:'s| is| do i have)?|anything|something)\b.*\b(?:due|coming up|scheduled|planned|upcoming)\b",
        r"\b(?:what(?:'s| is)|anything) on (?:for )?(?:today|tonight|tomorrow|this)\b",
        r"\bis (?:the|my) (?:\w+ )?timer\b", r"\bdid i set (?:any|some)thing\b", r"\b(?:have i got|do i have) (?:any|some)thing (?:for |on )?(?:today|tonight|tomorrow|this)\b", r"\bhow (?:long|much time)\b.*\b(?:timer|left)\b", r"\bmy (?:schedule|agenda|reminders)\b",
    ],
    'board': [
        r"\b(?:on|in|at|check|show|open|from|read|how(?:'s| is)) (?:me )?(?:the|my|our) (?:task )?(?:board|backlog)\b", r"\b(?:board|backlog) (?:look|status|doing|count|size|summary)\b", r"\bin (?:progress|review)\b", r"\bthe (?:ready|urgent) ones?\b", r"\bhow (?:full|big|long) is the backlog\b",
        r"\b(?:what|which|how many|any|show|list|read|tell|top|next|give)\b.*\b(?:tasks?|tickets?|cards?|bugs?|to-?dos?)\b",
        r"\b(?:what(?:'s| is| are| got)?|how (?:much|many)|anything|show me what(?:'s| is))\b.*\b(?:in (?:progress|review|the backlog|backlog)|ready(?: to| for|$)|to done|got done)\b",
        r"\b(?:most (?:urgent|important|pressing)|(?:top|highest) priority)\b", r"\bwhat should i (?:do|work on|pick up|start|tackle) (?:first|next|now)\b",
    ],
}
_READ = {action: [re.compile(rule, re.I) for rule in rules] for action, rules in _READ.items()}

_TO_BOARD = r"(?: (?:to|on|in|onto|for) (?:the|my|our) (?:board|backlog|list|to-?do list))"
_LINK = r"(?: (?:that|which) says| saying| called| named| titled| for me| for| to| about| that| on| of)?"
_STARTS = {
    'reminder': r"(?:(?:set|add|create|make|give me|put|i need)(?: me)?(?: up)?(?: an?| another)?(?: new| quick)? (?:reminder|nudge)(?: for me)?|(?:remind(?:ing)?|nudge|ping|alert|buzz) me(?: again)?|reminder|"
                r"(?:don't|do not|dont) let me forget|make sure i (?:don't|dont|do not) forget)",
    'note': r"(?:(?:take|make|add|write|create|save|start|leave|jot down|log|put)(?: me)?(?: down)?(?: an?| this| another| one)?(?: new| quick| short)? note|note (?:down|to self)|note|"
            r"(?:write|jot|put)(?: this| that| it)? down|jot|new note|(?:add|put|save)(?: this)? (?:to|in|into) my notes|remember this(?: for later)?)(?: down)?" + _LINK,
    'task': rf"(?:(?:(?:add|create|make|open|put|throw|stick|file|log|start|track|raise|i need|we need)(?: me)?(?: in| up)?(?: an?| another| one| this)?|new)(?: new| quick)?(?: high priority| low priority| urgent)? "
            rf"(?:task|bug|ticket|to-?do|to do|card|issue)(?: item| report)?{_TO_BOARD}?|(?:add|put|stick){_TO_BOARD}|(?:task|bug|ticket|to-?do|to do)(?=[ ,:]+(?!list)))" + _LINK,
    'memory': r"(?:(?:search|look|check|go|dig)(?: up| in| into| through| back)*(?: for)? (?:in )?(?:my |our |the |your )?(?:\w+ )?(?:memory|memories|notes|history|decisions|conversations|chats|imprint)|"
              r"(?:what|which)(?:'s| is| was| were| did| do| have)?(?: \w+){0,2}? (?:we|i) (?:know|decide|say|said|agree|conclude|settle|choose|pick|end up|write|do about|talk|discuss)\w*|"
              r"what was (?:decided|agreed|the decision|our decision|the reason)|"
              r"why did (?:we|i)|when did (?:we|i)|where did (?:we|i)|did (?:we|i) (?:ever|already)|have (?:we|i) (?:ever|already|written|talked|decided)|what have (?:we|i)(?! got| to)\b|remember when (?:we|i)|"
              r"(?:is there )?anything (?:in|from) (?:my|our) (?:\w+ )?(?:notes|memory|memories|decisions|conversations)|"
              r"(?:look up|find|pull up|dig up|bring up)(?: me)? (?:what|that|the|when|where|why|how|our|my)\b(?=.*\b(?:we|i|decision|decided|note|notes|conversation|last|discussed)\b))",
}
_STARTS = {action: re.compile(rf"^{rule}\b[\s,:]*", re.I) for action, rule in _STARTS.items()}
_ON_BOARD = re.compile(rf"^(?:add|put|stick|throw|get)\s+(.{{3,}}?){_TO_BOARD}$", re.I)
_LOG_IT = re.compile(r"^(.{3,}?)[\s,]+(?:log|file|track|add|put|open)(?: \w+)? (?:it |that |this )?(?:as |in as )?an? (?:bug|task|ticket|issue|to-?do)$", re.I)
_REMIND = re.compile(r"\b(?:remind|nudge|ping|alert|buzz) me\b|\b(?:i need|give me) an? (?:reminder|nudge)\b|\b(?:tell me|make me|make sure i)\b", re.I)
_ASKS = re.compile(r"^(?:what|when|which|who|how|is|are|do|does|did|any|can|have)\b", re.I)

_NUMBER = (r"(?:\d+|an?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|forty[- ]five|"
           r"fifty|sixty|ninety|half an|a couple of|a few)")
_MONTH = "january|february|march|april|may|june|july|august|september|october|november|december"
_DATE = rf"(?:on )?(?:the )?(?:\d{{1,2}}(?:st|nd|rd|th)?|first|second|third|fifteenth|twentieth|last)(?: day)? of (?:{_MONTH})|(?:on )?(?:{_MONTH}) \d{{1,2}}(?:st|nd|rd|th)?|on the (?:\d{{1,2}}(?:st|nd|rd|th)|first|second|third|fifteenth|twentieth)"
_DAY = r"(?:today|tonight|tomorrow|(?:on |this |next |coming |every )*(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|next week|every (?:day|weekday|morning|afternoon|evening|night|hour)|every (?:\d+|two|three|four|five|ten|fifteen|twenty|thirty) (?:minutes|hours))"
_CLOCK = r"(?:(?:at|by|around|before) )?(?:\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?|o'?clock)|(?:at|by|around|before) (?:\d{1,2}(?:[: ]\d{2})?|noon|midnight|" \
         r"(?:half past |quarter past |quarter to )?(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)(?: (?:thirty|fifteen|forty[- ]five|o'?clock))?)(?:\s*(?:a\.?m\.?|p\.?m\.?))?|noon|midnight)"
_PART = r"(?:(?:in the |this |tomorrow )?(?:morning|afternoon|evening)|at night|(?:after|at|before) (?:lunch|dinner|breakfast))"
_WHEN = re.compile(rf"\b(?:in {_NUMBER}(?: and a half)? (?:seconds?|minutes?|mins?|hours?|days?|weeks?)(?: and a half)?(?: and {_NUMBER} (?:minutes?|hours?))?(?: from now)?"
                   rf"|(?:{_DATE}|{_DAY}|{_CLOCK}|{_PART})(?:[ ,]+(?:{_DATE}|{_DAY}|{_CLOCK}|{_PART}))*)", re.I)


def _reminder(text: str) -> Order:
    """What of and when, wherever the time stands in the sentence."""
    whens = list(_WHEN.finditer(text))
    when = max(whens, key=lambda m: len(m.group())) if whens else None
    what = (text[:when.start()] + ' ' + text[when.end():]) if when else text
    what = re.sub(r"^(?:(?:to|that|about|of|for|and|i have to|i need to)\s+)+|(?:\s+(?:to|and|that|about))+$", '', ' '.join(what.split()).strip(' ,'), flags=re.I)
    return Order('reminder', what, when.group() if when else '')


def understand(said: str) -> Order | None:
    """The action a sentence asks for, or None when no rule is sure of it."""
    text = _TAIL.sub('', _POLITE.sub('', said.strip()).rstrip(' .!?'))
    # "Remind me what we decided" asks for a memory, not for an alarm.
    if asked := re.match(r"(?:remind|tell) me (?=(?:what|why|when|where|how|who|which)\b)", text, re.I):
        text = text[asked.end():]
    if start := _STARTS['reminder'].match(text):
        return _reminder(text[start.end():])
    # "At six remind me to feed the cat". Only the plain words do without a time.
    if (ask := _REMIND.search(text)) and not _ASKS.match(text) and (_WHEN.search(text) or ask.group().lower().startswith('remind')):
        return _reminder(text[:ask.start()] + ' ' + text[ask.end():])
    if _GENERAL.search(text):
        return None
    if done := _LOG_IT.match(text) or _ON_BOARD.match(text):
        return Order('task', done.group(1))
    for action in ('note', 'task'):
        if start := _STARTS[action].match(text):
            return Order(action, re.sub(r'\s+for me$', '', text[start.end():].strip(' ,.:')))
    if _STARTS['memory'].match(text):
        return Order('memory', text)
    if _beyond(text):  # "stop the agent that is running" does not ask how it is doing
        return None
    for action, rules in _READ.items():
        if any(rule.search(text) for rule in rules):
            return Order(action, text)
    return None


# ── What nothing here can do ─────────────────────────────────

# Asked to "set the study" or "call my sister", the model on this device answered "I have set the study" to 14 of 20 such
# orders, whatever its instructions said, and a prompt that made it refuse made it forget what the person had told it. So
# these rules know a short order about something outside a chat, and what a request for words looks like. The lights,
# the heating and the speakers of a connected home never come this far: the app itself hears them first (Lights.kt).
_THING = (r"(?:lights?|lamps?|bulbs?|heat(?:ing|er)?|thermostat|temperature|air ?con(?:ditioning|ditioner)?|fans?|radio|tv|telly|television|speakers?|volume|music|songs?|playlist|album|video|film|movie|podcast|"
          r"doors?|gate|garage|locks?|windows?|blinds?|curtains?|shutters?|car|oven|kettle|coffee machine|dishwasher|washing machine|washer|dryer|vacuum(?: cleaner)?|robot|sprinklers?|camera|"
          r"alarms?|do not disturb|wi-?fi|bluetooth|hotspot|flashlight|torch|phone|tablet|laptop|computer|screen|"
          r"calendar|shopping list|inbox|appointments?|meetings?|"
          r"agents?|sessions?|taxi|cab|flights?|tickets?|tables?|bills?|bedroom|kitchen|study|office|living room|bathroom|hall(?:way)?)")
_WHICH = r"(?:(?:the|my|all|an?|this|that|every|last|next|some|to|our) )*(?:[\w']+ ){0,2}?"
_TEMPERATURE = (r"(?:minus )?(?:\d+(?:[.,]\d+)?|(?:twenty|thirty)(?:[ -]\w+)?|\w+teen|ten|five|six|seven|eight|nine)(?: and a half)?"
                r"\s*(?:°|degrees?\b)(?: ?c| ?f| celsius| fahrenheit)?")
_WORLD = [re.compile(rule, re.I) for rule in (
    # "Turn the heating off", "dim the lamp a bit", "turn it off"
    rf"(?:turn|switch)(?: \w+){{0,4}}? (?:on|off|up|down)(?! the charm)\b(?!.*:)",
    rf"(?:set|dim|adjust|raise|lower|lock|unlock|close|open|start|stop|pause|resume|mute|unmute|run|connect(?: to)?|disconnect|delete|remove|clear|cancel|empty|charge|restart|reboot)"
    rf" {_WHICH}{_THING}\b(?! (?:scene|story|about))",
    # "Make the bedroom 21 degrees", "reduce the temperature"
    rf"(?:set|make|heat|warm|cool|keep) (?:it|(?:the |my )?[\w']+(?: [\w']+)?)(?: to| at)? {_TEMPERATURE}$",
    r"(?:increase|reduce|decrease) (?:the |my )?(?:\w+ )??(?:heat(?:ing)?|temperature|thermostat|volume)\b(?! of)",
    rf"(?:delete|remove|open|archive) {_WHICH}(?:e-?mails?|messages?|texts?|photos?|pictures?|files?|apps?)\b(?! (?:above|below|about))",
    r"open (?:spotify|youtube|netflix|whatsapp|chrome|gmail|maps|google \w+|settings)",
    r"play (?!the (?:role|part)|a (?:word |guessing )?(?:game|role)|devil|along|dumb|20|twenty|with)\S",
    # A call, a message, an order, a booking
    r"(?:call|phone|ring|dial) (?!me\b|it\b|this\b|that\b|them\b|him .* instead)(?:my |the )?[\w']+(?: [\w']+)?(?: (?:on|at|back|now)\b.*)?$",
    r"(?:text|message|e-?mail) (?!for\b|about\b|of\b|to\b)(?:my |the )?\w+ (?:that|to|about|and|saying)\b",
    rf"(?:send|forward)(?! me\b)(?: (?:my|the|an?|this|that))?(?: \w+){{0,3}}? (?:e-?mail|message|text|photo|picture|file|report)\b|(?:send|forward|email|mail) .+ to (?:my|the) \w+$",
    r"(?:reply|respond) to (?:the|my) (?:last|latest|new) (?:message|e-?mail|text)$",
    r"(?:book|reserve)(?: me)? (?:an?|the|two|three|some|my)\b",
    r"(?:order|buy)(?: me)? (?:an?|some|more|two|three|four|new)\b", r"pay (?:the|my|for)\b",
    r"add .+ (?:to|on|in) (?:the|my|our) (?:\w+ )?(?:list|calendar|cart|basket|diary)$",
    r"wake me\b", r"take an? (?:screenshot|photo|picture|selfie)$",
    # Romanian
    r"(?:aprinde|stinge|porne[șs]te|[îi]ncuie|descuie|comand[ăa]|rezerv[ăa]|cump[ăa]r[ăa]|pl[ăa]te[șs]te|seteaz[ăa]|regleaz[ăa])\s+\S",
    r"(?:opre[șs]te|[îi]nchide|deschide)\s+(?!cu\b|poveste|fraz|text|capitol)\S",
    r"sun[ăa](?:-[oli]+| la| pe)\b", r"trimite(?:-i|-le)?\b(?!-mi)(?=.*\b(?:mesaj|e-?mail|sms|poz[ăa]|fi[șs]ier))",
    r"pune (?:ni[șs]te |un |o )?(?:muzic|alarm|c[âa]ntec|melodi|film)", r"d[ăa] (?:drumul|muzica|c[ăa]ldura|volumul|sunetul)\b", r"f[ăa]-mi o rezervare\b",
)]
_LONGEST = 14  # words: a longer sentence tells something
_LAPTOP = re.compile(r"\b(?:alarms?|wake me)\b", re.I)  # its Chat sets reminders and timers
_AGENTS = re.compile(rf"\b{_AGENT}\b", re.I)
CANNOT = 'I cannot do that, so nothing has changed. By voice I switch the lights, set the heating and ask a speaker for music in a connected Google Home, set timers, and add Notes, reminders and Tasks.'
AGENTS_PAGE = 'I do not start, answer or stop agents. You do that on the Agents page.'


def _beyond(said: str) -> bool:
    """Whether a sentence orders something that no part of Istaryo can do here."""
    text = _TAIL.sub('', _POLITE.sub('', said.strip()).rstrip(' .!'))
    return not re.search(r'[?:\n]', text) and len(text.split()) <= _LONGEST and any(rule.match(text) for rule in _WORLD)


# ── When a reminder rings ────────────────────────────────────

_NUMBERS = {word: n for n, word in enumerate('zero one two three four five six seven eight nine ten eleven twelve'.split())}
_NUMBERS |= {'a': 1, 'an': 1, 'fifteen': 15, 'twenty': 20, 'thirty': 30, 'forty': 40, 'forty-five': 45, 'forty five': 45, 'fifty': 50,
             'sixty': 60, 'ninety': 90, 'a couple of': 2, 'a few': 3, 'half an': .5}
_UNITS = {'second': 1, 'minute': 60, 'min': 60, 'hour': 3600, 'day': 86400, 'week': 604800}
_WEEKDAYS = 'monday tuesday wednesday thursday friday saturday sunday'.split()
_PARTS = {'morning': 9, 'afternoon': 14, 'evening': 19, 'tonight': 20, 'night': 20, 'before breakfast': 7, 'after breakfast': 9, 'before lunch': 11,
          'after lunch': 14, 'at lunch': 12, 'before dinner': 18, 'after dinner': 20, 'at dinner': 19, 'at breakfast': 8}
_ORDINALS = {'first': 1, 'second': 2, 'third': 3, 'fifteenth': 15, 'twentieth': 20}


def _count(word: str) -> float:
    return float(word) if word.isdigit() else _NUMBERS[word]


def _hour(words: str) -> tuple[int, int, bool] | None:
    """(hour, minute, whether the half of the day is known) of a time said aloud."""
    if re.search(r'\bnoon\b', words):
        return 12, 0, True
    if 'midnight' in words:
        return 0, 0, True
    spoken = '|'.join(list(_NUMBERS)[1:13])
    found = re.search(rf"\b(?:(half past|quarter past|quarter to) )?(\d{{1,2}}|{spoken})(?:[: ](\d{{2}}|thirty|fifteen|forty[- ]five))?(?:\s*(a|p)\.?m\b)?", words)
    if not found:
        return None
    relative, hour, minute, half = found.groups()
    hour, minute = int(_count(hour)), int(_count(minute)) if minute else 0
    if relative:
        hour, minute = {'half past': (hour, 30), 'quarter past': (hour, 15), 'quarter to': ((hour - 1) % 24, 45)}[relative]
    if hour > 23 or minute > 59:
        return None
    if half:
        hour = hour % 12 + (12 if half == 'p' else 0)
    return hour, minute, bool(half) or hour > 12 or hour == 0


def when(words: str, now: datetime) -> tuple[datetime, str | None] | None:
    """The time and the repeat that ``words`` name, or None. What is left open is taken as people mean it: "at six"
    is the next six o'clock of the waking day, and "tomorrow" is nine in the morning."""
    words = words.lower().strip()
    if words.startswith('in ') and re.search(r'\d|second|minute|min\b|mins|hour|day|week', words) and 'the ' not in words:
        number = '|'.join(sorted(map(re.escape, _NUMBERS), key=len, reverse=True))
        seconds = sum(_count(n) * _UNITS[unit] for n, unit in
                      re.findall(rf"(\d+|{number})(?: and a half)? (second|minute|min|hour|day|week)s?", words))
        if half := re.search(r'and a half (minute|hour|day|week)|(minute|hour|day|week) and a half', words):
            seconds += _UNITS[half.group(1) or half.group(2)] / 2
        return (now + timedelta(seconds=seconds), None) if seconds else None
    part = next((name for name in _PARTS if re.search(rf'\b{name}\b', words)), None)
    weekday = next((i for i, name in enumerate(_WEEKDAYS) if name in words), None)
    repeats = None
    if often := re.search(rf"every (?:({'|'.join(_NUMBERS)}|\d+) )?(minute|hour)s?", words):
        count = int(_count(often.group(1) or 'one'))
        return now + timedelta(seconds=count * _UNITS[often.group(2)]), f'every {count}{often.group(2)[0]}'
    if 'every ' in words:
        repeats = 'weekdays' if 'weekday' in words else 'weekly:' + _WEEKDAYS[weekday][:3] if weekday is not None else 'daily'
    day: date | None = None
    if named := re.search(rf"(?:(\d{{1,2}})(?:st|nd|rd|th)?|(first|second|third|fifteenth|twentieth))(?: day)? of ({_MONTH})|({_MONTH}) (\d{{1,2}})", words):
        number, word, month, other, after = named.groups()
        month = _MONTH.split('|').index(month or other) + 1
        try:
            day = date(now.year, month, int(number or after or _ORDINALS[word]))
            day = day if day >= now.date() else day.replace(year=now.year + 1)
        except ValueError:
            return None
        words = words.replace(named.group(), '')
    elif named := re.search(r"on the (?:(\d{1,2})(?:st|nd|rd|th)|(first|second|third|fifteenth|twentieth))", words):
        number = int(named.group(1) or _ORDINALS[named.group(2)])
        day = next((d for d in (now.date() + timedelta(days=n) for n in range(1, 63)) if d.day == number), None)
        words = words.replace(named.group(), '')
    elif 'tomorrow' in words:
        day = now.date() + timedelta(days=1)
    elif weekday is not None:
        day = now.date() + timedelta(days=(weekday - now.weekday()) % 7 or 7)
    elif 'next week' in words:
        day = now.date() + timedelta(days=7)
    elif 'today' in words or 'tonight' in words or 'this ' in words:
        day = now.date()
    clock = _hour(words)
    if clock is None and part is None and day is None and repeats is None:
        return None
    hour, minute, sure = clock or (_PARTS.get(part, 9), 0, True)
    if not sure and part:
        hour, sure = hour % 12 + (0 if part == 'morning' else 12), True
    if not sure and (repeats or (day and day > now.date())):
        hour, sure = hour + 12 if hour < 7 else hour, True
    start = datetime.combine(day or now.date(), datetime.min.time())
    options = [start.replace(hour=h, minute=minute) for h in ([hour] if sure else [hour, (hour + 12) % 24]) if sure or h >= 7]
    ahead = [option for option in options if option > now]
    if not ahead and day is None:
        ahead = [option + timedelta(days=1) for option in options]
    return (min(ahead), repeats) if ahead else None


# ── What Echo says ───────────────────────────────────────────

def _names(names: list[str]) -> str:
    more = len(names) - SAID
    shown = names[:SAID] + ([f'{more} more'] if more > 0 else [])
    return shown[0] if len(shown) == 1 else ', '.join(shown[:-1]) + ' and ' + shown[-1]


def _many(count: int, one: str, several: str = '') -> str:
    return f'{count} {one if count == 1 else several or one + "s"}'


def _short(text: str) -> str:
    text = ' '.join(str(text or '').split())
    return text if len(text) <= TITLE else text[:TITLE].rsplit(' ', 1)[0] + '…'


def _agents() -> str:
    import satellite_home
    satellite_home.meet(reports=True)
    peers = [peer for peer in live_link.peers() if not peer.get('satellite')]
    online = [peer for peer in peers if peer.get('online') and isinstance(peer.get('report'), dict)]
    if not online:
        return 'I cannot tell: no paired computer is reachable, and agents run there.'
    agents = [agent for peer in online for agent in peer['report'].get('agents') or [] if isinstance(agent, dict)]
    if not agents:
        return f'No agent is running on {_names([peer["name"] for peer in online])}.'

    def called(agent):
        task = agent.get('task') if isinstance(agent.get('task'), dict) else {}
        about = task.get('title') or agent.get('title') or agent.get('project')
        name = agent.get('name') or agent.get('client') or 'One'
        return f'{name} on {_short(about)}' if about else str(name)
    waiting = [called(a) for a in agents if a.get('state') == 'needs_answer']
    working = [called(a) for a in agents if a.get('state') == 'working']
    said = []
    if waiting:
        said.append(f'{_many(len(waiting), "agent waits", "agents wait")} for your answer: {_names(waiting)}.')
    if working:
        said.append(f'{_many(len(working), "agent is", "agents are")} working: {_names(working)}.')
    if rest := len(agents) - len(waiting) - len(working):
        said.append(f'{_many(rest, "is", "are")} idle.' if said else f'{_many(rest, "agent is", "agents are")} idle, and none is working.')
    return ' '.join(said)


def _needs() -> str:
    import satellite_home
    satellite_home.meet(reports=True)
    rows = [row for row in needs_you.portable_rows(WORKSPACE)]
    prompts = [agent.get('name') or agent.get('client') or 'an agent' for peer in live_link.peers()
               if peer.get('online') and isinstance(peer.get('report'), dict)
               for agent in peer['report'].get('agents') or [] if isinstance(agent, dict) and agent.get('state') == 'needs_answer']
    said = []
    if prompts:
        said.append(f'{_many(len(prompts), "agent waits", "agents wait")} for your answer: {_names(prompts)}.')
    if rows:
        said.append(f'{_many(len(rows), "Task needs", "Tasks need")} you: {_names([_short(row["title"]) for row in rows])}.')
    return ' '.join(said) or 'Nothing waits for you.'


_COLUMNS = (('in_progress', r'in progress|doing|being worked', 'in progress'), ('review', r'review', 'in review'),
            ('ready', r'ready|pick up|start|next|first', 'ready'), ('backlog', r'backlog', 'in the backlog'), ('done', r'\bdone\b|finished', 'done'))


def _board(text: str) -> str:
    listed = [task for task in tasks.listing(workspace=WORKSPACE) if task.get('kind') != 'feature' and not task.get('archived')]
    listed.sort(key=lambda task: (task.get('priority') or 'P9', -(task.get('updated_at') or 0)))
    by = {status: [task for task in listed if task['status'] == status] for status, _, _ in _COLUMNS}
    if re.search(r'urgent|important|pressing|priority|what should i', text, re.I):
        first = [task for status in ('ready', 'in_progress', 'review', 'backlog') for task in by[status]]
        first.sort(key=lambda task: task.get('priority') or 'P9')
        return f'First is {_short(first[0]["title"])}, priority {first[0].get("priority")[1:]}, {dict((s, w) for s, _, w in _COLUMNS)[first[0]["status"]]}.' \
            if first else 'The Board has no open Task.'
    for status, words, name in _COLUMNS:
        if re.search(words, text, re.I):
            if not by[status]:
                return f'No Task is {name}.'
            return f'{_many(len(by[status]), "Task is", "Tasks are")} {name}: {_names([_short(task["title"]) for task in by[status]])}.'
    counts = [f'{len(by[status])} {name}' for status, _, name in _COLUMNS[:4] if by[status]]
    if not counts:
        return 'The Board has no open Task.'
    busy = by['in_progress']
    return f'On the Board: {_names(counts) if len(counts) <= SAID else ", ".join(counts[:-1]) + " and " + counts[-1]}.' + (
        f' In progress: {_names([_short(task["title"]) for task in busy])}.' if busy else '')


def _due(text: str) -> str:
    entries = schedule.list_entries('upcoming', 25)['entries']
    rang = schedule.alerts()
    said = []
    if rang:
        said.append(f'{_many(len(rang), "reminder")} already rang and {"waits" if len(rang) == 1 else "wait"}: {_names([_short(a["title"]) for a in rang])}.')
    today = datetime.fromtimestamp(time.time()).date()
    last = today + timedelta(days=1) if 'tomorrow' in text.lower() else today if re.search(r'today|tonight|this (?:morning|afternoon|evening)', text, re.I) else None
    if last:
        first = last if 'tomorrow' in text.lower() else today
        entries = [entry for entry in entries if first <= datetime.fromtimestamp(entry['due_at']).date() <= last]
    if entries:
        said.append('Coming up: ' + _names([f'{_short(entry["title"])}, {schedule.describe(entry["due_at"], entry.get("timezone"))}' for entry in entries]) + '.')
    if not said:
        said.append(f'No reminder is set{" for tomorrow" if last and last != today else " for today" if last else ""}.')
    if 'timer' in text.lower():
        said.append('A timer you set by voice is in the clock app, which I cannot see.')
    return ' '.join(said)


_FILLER = set('what which who when where why how did do does have has had was were is are be been the a an of on in at to for from about with and or '
              'we i my our you me it that this there any anything ever already last time say said decide decided settle settled agree agreed talk talked '
              'discuss discussed know write wrote written choose chose pick picked end up look find search pull dig bring check through past old notes note '
              'memory memories history decisions decision conversations conversation chats remember reason behind again tell show get if whether conclude '
              'concluded'.split())


def _memory(text: str) -> str:
    """Only what this device holds: a reachable laptop's Chat answers with the memories themselves."""
    import satellite_home
    words = [word for word in re.findall(r"[\w.-]+", text.casefold()) if word not in _FILLER and len(word) > 2]
    found: list[dict] = []
    for term in dict.fromkeys([' '.join(words), *sorted(words, key=len, reverse=True)[:3]] if words else []):
        found += [item for item in satellite_home.local_search(term) if (item['kind'], item['id']) not in {(f['kind'], f['id']) for f in found}]
        if len(found) >= SAID:
            break
    only = 'No laptop is reachable, so I only looked at the Notes, Tasks and Artifacts on this device.'
    if not found:
        return f'{only} I found nothing about {" ".join(words) or "that"}.'
    first = found[0]
    return f'{only} The closest is the {first["kind"]} {_short(first["title"])}{": " + _short(first["excerpt"]) if first["excerpt"] else "."}' + (
        f' Also {_names([_short(item["title"]) for item in found[1:]])}.' if len(found) > 1 else '')


def _add_reminder(order: Order) -> str:
    if not order.text:
        return 'What should I remind you of? Say it again with the time.'
    now = datetime.fromtimestamp(time.time())
    found = when(order.when, now) if order.when else None
    if not found:
        return f'When should I remind you of {_short(order.text)}? Say it again with a time.'
    entry = schedule.create('reminder', title=_capital(order.text)[:200], at=found[0].isoformat(timespec='seconds'), recurrence=found[1],
                            created_by='dashboard')
    how = schedule.recurrence_text(entry['recurrence']) if entry.get('recurrence') else ''
    return f'I will remind you {schedule.describe(entry["due_at"], entry.get("timezone"))}{", " + how if how else ""}: {_short(entry["title"])}.'


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _add_note(text: str) -> str:
    if not text:
        return 'What should the note say? Say it again with the text.'
    person_notes.create(_capital(text))
    return f'Noted: {_short(text)}.'


def _add_task(text: str) -> str:
    if not text:
        return 'What is the Task called? Say it again with its title.'
    known = [task for task in tasks.listing(workspace=WORKSPACE) if task.get('project')]
    if not known:
        return 'The Board has no project yet. Add the first Task on the Board page.'
    project = max(known, key=lambda task: task.get('updated_at') or 0)['project']
    task = tasks.create(_capital(text)[:200], project=project)
    return f'Added to the Backlog of {project}: {_short(task["title"])}.'


def _laptop() -> bool:
    """Whether a laptop's Chat can be asked."""
    import satellite_home
    satellite_home.meet()
    return bool(satellite_home.home('chat'))


def orders(said: str) -> bool:
    """Whether a sentence asks for something to be done. A server that only writes answers would say that it did it
    (ADR 0670); a laptop's Chat has the tools to do it, or says that it cannot."""
    order = understand(said)
    return order is not None and order.action in ('reminder', 'note', 'task') or bool(_LAPTOP.search(said)) or _beyond(said)


def answer(said: str, spoken: bool = True) -> str | None:
    """What Echo says to a sentence it can deal with here, or None for Chat. Typed words only ever read:
    "write down three ideas for dinner" in Chat asks the model, not the Notes."""
    order = understand(said)
    if order is None:
        if not _beyond(said) or spoken and _LAPTOP.search(said) and _laptop():
            return None
        return AGENTS_PAGE if _AGENTS.search(said) else CANNOT
    if order.action in ('reminder', 'note', 'task'):
        if not spoken:
            return None
        add = {'reminder': lambda: _add_reminder(order), 'note': lambda: _add_note(order.text), 'task': lambda: _add_task(order.text)}[order.action]
        try:
            done = add()
        except ValueError as error:  # a time already past, or a title too long
            return f'That did not work. {error}'
        with contextlib.suppress(Exception):  # it is kept: the next exchange takes it along
            sync_pairs.request_exchange()
        return done
    if order.action == 'memory':
        # A reachable laptop searches the memories themselves, and its Chat says what it found.
        return None if _laptop() or not spoken else _memory(order.text)
    return {'agents': _agents, 'needs': _needs, 'board': lambda: _board(order.text), 'due': lambda: _due(order.text)}[order.action]()

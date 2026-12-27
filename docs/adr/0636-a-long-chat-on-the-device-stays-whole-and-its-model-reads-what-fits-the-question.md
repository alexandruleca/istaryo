---
title: ADR 0636 — A long chat on the device stays whole, and its model reads what fits the question
description: Past 64k tokens the model on a phone or tablet reads the newer messages word for word, its own notes on the older ones, and the older pieces that fit the question by meaning or by exact words; the chat itself loses nothing.
---

- Status: Accepted
- Date: 2026-12-27
- Scope: chats kept on a phone or tablet and answered by its own model
- Related: [ADR 0634](0634-ranyar-answers-chat-with-a-model-on-the-device-run-by-a-program-of-its-own.md) (the model on the device, whose invalidation condition on long chats this answers), [ADR 0541](0541-a-satellites-chats-are-its-home-devices-chat-sessions-and-on-the-phone-only-when-no-laptop-can-keep-them.md) (where a chat is kept), [threat model](../threat-model.md#a-satellite-device)

## Context

The model on the device can hold 262,144 tokens, but beyond 64k the AI chip no longer keeps the text's memory: reading takes three times as long for each token and writing four times ([ADR 0634](0634-ranyar-answers-chat-with-a-model-on-the-device-run-by-a-program-of-its-own.md)).
A chat that grew past that made every answer slow, and one past the largest window that fits the free memory could not go on.
The device also kept only a chat's last 400 messages, and no text of the files attached to it.

The owner asked that nothing of a chat is lost, and that the model searches its older parts by meaning (T-xtxs3).

What such a small model does with old text was measured first, on a chat of 300,000 characters made of real conversations with 40 facts told along the way:

- **How the old text looks matters.** Written like a conversation, it made the model go on with it ("Noted."), and it gave back 19 of 40 facts. The same text as a list of quotes gave 37.
- **Forbidding misfires.** Told "you cannot open their Notes", it answered 14 of the 40 plainly told facts with "I cannot access…", and later its own refusals hid the fact.
- **Randomness costs facts.** Given only the right sentence, it gave back 31 at the engine's usual temperature of 0.8 and 37 at 0.2.
- **A short question must be searched for by itself.** With the message before it in front, the search found 22 of 40 facts, and by itself as well 38.
- **It cannot sum up a full window.** Asked for notes on 60,000 tokens at once, it said it had no access to past conversations, or wrote one line forty times.
- **Text put into the message gets answered.** With quotes around it, "Our new cat is called Pixel" brought back an old web page. The search scores cannot tell such a message from a question about the past, so the form had to.

## Decision

- **The device keeps the whole chat:** every message, and the redacted text of the text files that came with it.
- **Up to 64k tokens the model reads all of it,** or up to the largest window that fits the free memory where that is smaller.
- **Past that, the model reads four things:** the newer messages word for word, its own notes on the older ones, the older pieces that fit the question, and the question.
  The newer part begins at a question of the person's and takes three eighths of the window at first, so many turns fit before it moves.
- **Pieces are found by meaning and by exact words.**
  Each message and file is cut at sentence ends into pieces of up to 280 characters, and each piece gets a vector from a second small model on the device.
  A question brings up to 6 of the nearest pieces and 2 that share its rarer words, each with what stands around it, up to a sixteenth of the window.
  A piece counts as near from a cosine of 0.78 on, and only within 0.08 of the best one.
  A short question is searched for by itself, and once more with the message before it, for "and when was that?"; the second search adds 2 pieces at most.
- **The model gets those pieces as the result of a search it seems to have made itself:** after the message comes a call of a tool named `search_older_messages`, then its reply with the pieces as a list.
  The model was trained to read such text in that form, and to leave out what does not matter.
  The reply ends with the message once more, so that it is the last thing the model reads.
  It is offered no tools, so it cannot call one.
- **Its instructions say what to do and forbid nothing.** They call the chat its memory of the person, and ask it to repeat briefly what it is told.
- **It answers with little randomness** (temperature 0.2).
- **The search model is Granite Embedding 97M multilingual r2** in 8 bits, 115 MB, pinned by its SHA-256 and downloaded with the other.
  It runs on the processor beside the engine, takes one tenth of its memory, and stops after a minute unused.
- **Vectors and notes are made between questions.**
  When a chat fills three quarters of the window, the model reads the shortened chat right after its answer, ahead of the next question.
  Once nobody has asked anything for 45 seconds, it writes the notes.
  A question stops this work at once, what is done stays, and none of it ever starts the engine.
- **The notes are lines written a slice at a time.**
  A slice is 5,000 characters: what the person said, up to 700 characters of each message, and how each answer began.
  For each slice the model writes at most 8 lines that begin with "The person", which the app begins for it, and it is stopped at the first line that repeats.
  All lines together take up to 2,000 tokens; after that the oldest go, and the search still finds what they were about.
- **The page says so:** the reply names what it read, such as "it read the newer messages, its own notes on the older messages and the 6 older parts that fit your question best".
- **A long file is read whole on the turn it is attached,** in a larger window if it needs one, and later through its pieces.
- **Delete chat** removes the messages, the files' text, the pieces, the vectors and the notes.

## Rejected alternatives

- **Growing the window to 262,144 tokens.** It reads for eleven minutes and writes 2.5 tokens a second.
- **A summary alone.** It loses what nobody thought important when it was written: of the 40 facts, 17 were in the notes.
- **Exact words alone.** They found 14 of 40 facts asked about in other words.
- **Other search models.** Granite 107M found 32 and a multilingual e5-small 19; Granite 311M found 38, but takes four times as long and three times the space.
- **Longer pieces.** With 1,000 characters each, 8 facts or fewer were found: one sentence disappears in the vector of ten.
- **The laptop's search.** It is there for memories, and this chat exists because no laptop is reachable.

## Consequences

- The download grows from 1.2 to 1.3 GB, and a device that has the first file fetches only the second.
- What a question brings back can be wrong or incomplete, and the notes are a small model's; the person can still scroll to every message.
- The longer a chat, the more space its vectors take: about 2 KB for each piece, 4 MB for 100,000 words.
- A question about a whole old file, such as "summarise it", needs the file attached again.
- Chats that a laptop or a provider answers are not shortened this way; they still get the last 200 messages.

## Invalidation conditions

- If the AI chip can keep the memory of more than 64k tokens, then the window grows before a chat is shortened.
- If a larger model on the device can call a search itself, then it asks for the pieces instead of getting them with each question.
- If people miss facts that are in their chats, then the number of pieces and their length are measured again with their kind of questions.

## Validation

- `test_android_satellite_local.py` covers what stays, what is cut, the pieces and their search, the notes with their limits, a question that stops the work between two others, files, and deletion; Playwright covers the page's words.
- With the shipped code and the tablet's own engines (Snapdragon 8 Gen 3), on a chat of 668 messages and 300,000 characters whose older part holds 40 facts, asked for in other words than they were told:

  | What the model reads | Facts it gave back |
  |---|---|
  | The newer messages alone, run on a desktop's processor | 4 of 40 |
  | With the older pieces and the notes, run on a desktop's processor | 40 of 40 |
  | With the older pieces, before there are notes | 37 of 40 |
  | The same without the message repeated at the end | 35 of 40 |
  | Three other wordings of the instructions | 32 to 34 of 40 |

  One run each, so two or three facts more or less mean little.
- Times on that tablet: 1,554 vectors in 12.8 s, once; the shortened chat read in 6.7 to 7.4 s when it opens; then the first word 0.6 to 0.7 s after a question, search included.
  At least 3.2 GB of memory stayed free.
- Of ten ordinary messages in that chat, such as "Make it shorter please" or "Our new cat is called Pixel", eight got a fitting answer.
  "I parked on level 3, spot 42" and a sentence in Romanian about a moved meeting did not, and they did not without a search either.
- After half an hour of questions without a pause the tablet's case reached 52 °C, and Android reported severe heat.
  Not measured: the time the notes take on the tablet, longer chats than this one, other devices, and chats of real people.

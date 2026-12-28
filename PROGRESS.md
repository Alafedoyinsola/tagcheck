# Progress log

## Day 1: Dec 25 (IST) / Dec 24 evening (WAT)
- Read the docs for the new TTS model, Saaras, Sarvam Prism and Sarvam Translate.
- Turned the docs' claims into test cases (emotion tags, sound tags, unsupported tags, whisper fade, dates, 11 languages).
- Built the round trip: TTS -> Saaras (verbatim, word timestamps) -> CER/WER + Prism judgement + audio measures vs untagged twins.
- HTML report with a verdict per claim and every clip.
- Dry-run mode (synthetic audio) so the pipeline is tested without credits.
- First full run: 148 clips, 0 API errors, about 9,500 characters sent.
  - Holds: tags not spoken (0 of 93 clips), sound tags placed (24 of 24), whisper fades in a long request (2 of 2 languages), "3/11" heard as "three by eleven" so write dates in words, all 22 language clips near word-perfect.
  - Mixed: emotion tags moved delivery the expected way in 31 of 48 takes; whisper changed clearly in only 1 of 6 with the voices we used; 4 of 5 unsupported tags were read aloud or flagged (`<excited>` silently became happy, with a warning).
- Fixed our own scoring bugs found in the first run: Hindi vowel signs split words; emotions now judged on the opening words; reliability ranking marked inconclusive.
- Published the day 1 report with all 148 clips (MP3) on GitHub Pages: https://alafedoyinsola.github.io/tagcheck/

## Day 2: Dec 25 (IST)
- Whisper voice sweep: the docs' 7 "soft and whisper-like" voices, one short sentence each in English and Hindi, 3 takes, vs the same voice untagged (56 clips).
  - Whisper worked in 35 of 42 one-sentence takes, against 1 of 6 for our three-sentence lines: the earlier weak result was the fade the docs warn about, not the voices.
  - Strength varies about 3x: voiced share fell by 0.47 for roopa_hi_narration and by 0.14 for simran_hi_latenight.
- Report: new "Which voices actually whisper?" ranking and verdict; republished at https://alafedoyinsola.github.io/tagcheck/
- Script checker (`harness/lint.py`): turns the findings into warnings before a request is sent. It flags unknown/closed tags, SSML, `(stage directions)`, slash dates, emotion over several sentences, and more than 500 characters, and each warning cites its TagCheck evidence. It checks clean against the lines that worked on day 1 and flags every line that failed.
- The same checker runs in the browser on the live report (`harness/web/lint.js`). A test runs both versions on the same scripts and checks they give identical output.
- Listen-and-judge mode on the report: a Yes/No under every clip, stored in the browser, with a tally of how often a listener agrees with the automatic checks and a JSON download.
- `tests/test_tagcheck.py`: 12 offline tests, including the Hindi word-splitting regression.
- Fixer (`harness/fix.py`, and in the browser): rewrites a script so the checker has nothing left to flag, and splits it into one-sentence requests per emotion tag. A test checks that every request it outputs passes the checker cleanly, and that the Python and browser versions agree. It also recommends a soft voice for whispers, based on the sweep.
- Round trip for your own script (`harness/try_script.py`): fix, speak, have Saaras listen, check with Prism, and compare each emotion request with an untagged twin. Spoken numbers ("third November") count as a match.
- Live before/after on one messy script (demo.html):
  - As written, the model said "whispering", "three by eleven" and "Chuckle by" aloud: 0 of 1 passed.
  - Fixed: no tags were read aloud, 1 of 3 passed.
  - Fixed with roopa_hi_narration: both whispers landed, 2 of 3 passed. The happy line came out flat with that voice.
- Premium redesign of the live pages, with one shared stylesheet (`harness/web/style.css`), a light and a dark theme, and mobile layouts:
  - Headline numbers are computed from the results: 0/93 tags read aloud, 24/24 sound tags on cue, 35/42 one-sentence whispers, 11 languages.
  - Verdicts appear as cards.
  - The Studio has sample scripts, a 500-character meter, and Problems/Fixed tabs that update as you type.
  - "Hear the difference" puts the strongest tagged vs untagged pairs side by side.
  - Voice ranking bars, plus every clip table folded into a collapsible section.
  - The demo page shows the before/after steps (0/1 → 1/3 → 2/3), and the script reports use the same design.
- Findings report for Sarvam's TTS team (`findings.html`, `FINDINGS.md`): 7 issues by severity, each with the request, what was heard, the clip and a suggested fix.
- Sarvam 105B as director (`harness/direct.py`): it reads free-form stage directions in any language and picks the emotion and sound tags.
  - First version wrote the script back and sometimes dropped a sentence. Now it only labels numbered lines, so it can't change a word.
  - 171 of 210 cues right (81%, 10 takes each) on 10 scripts it was not tuned on; the rule fixer gets 1 of 21. After seeing the first unseen-script scores (47 of 63) we fixed our own code (speaker names mid-line, a second look that could undo good labels) and one typo in our answer key; the prompt stayed the same.
  - In audio on one scene: rules only, every direction read aloud (0 of 1). Directed, none read aloud (2 of 4).
- Fixed a blind spot this exposed: `try_script.py` had passed a clip that read "(leaning in, voice dropping)" aloud, because it only knew one-word directions.
- Document AI reader (`harness/read_doc.py`): takes a script from a PDF, a photo or a Word file, and drops page numbers and headers. 6 of 6 made-up test files came back exactly. A photographed note went from page to checked audio with 6 of 6 lines passing.
- Two fixes that came out of it: Indian-language speaker names (`मीरा:`) are no longer spoken, and a direction like (hushed) now holds for the rest of its line.
- Rescoring the director gave 46 to 53 of 63 across 3-take runs, so one run was not enough. The unseen scripts now get 10 takes each, and that is the number we publish.
- **Found that our own emotion check was weak, and replaced it.** While planning automatic retakes, we ran untagged lines through the check as a control. For happy, angry and sad they passed 42% of the time (60 of 144 on new lines), because one tagged take was compared with one untagged take and the voice varies a lot between takes.
  - New check (`harness/noise.py`): several untagged takes per line, changes measured in units of normal variation, cutoffs set for about 5% false alarms. 205 more untagged clips recorded for the main run.
  - A first set of cutoffs let 5 of 40 untagged takes through on short lines, so short lines were added to the calibration. Then we scored it on ten new lines: 3 of 80 untagged takes pass; whisper and shout pass 32 of 32; angry 7, happy 4 and sad 1 of 16.
  - Corrected numbers: one-sentence whispers 41 of 42 (was 35), emotion takes 16 of 48 (was 31), demo steps 0/1, 0/3, 2/3 (was 0/1, 1/3, 2/3), directed scene 1 of 4 (was 2), photographed note 4 of 6 (was 6). The day 1 and day 2 entries above keep the old numbers.
  - Retakes (`--retakes`) work but did not raise any demo score, so they are off by default.
- **Tested on a real handwritten page** (`tests/pages/handwritten.jpg`, one page by one writer, trimmed, a printed logo covered). Document AI read every spoken word correctly and one speaker name wrong (MAYA as MATA). 4 of 5 lines passed. It exposed two faults in TagCheck, both fixed:
  - "laughs" had no brackets on the page, so the voice said it, and TagCheck passed the line. A direction without brackets is now flagged with a suggested fix.
  - Scored again after the fix: 161 of 210 cues (77%), against 171 before. To see if the fix was the cause, we ran old and new code interleaved, 100 runs each: 167 of 210 for both. It is run-to-run variation, so we publish the shipped code's own run and the range (161 to 171).
  - Once, Sarvam 105B left every label blank, and the script passed with all its directions gone. One-word directions now follow fixed rules, a direction that gets no tag is reported, and lines without a full stop are no longer run together.

## Dec 26-27 (IST)
- Demo video (1:50): https://youtu.be/YgT6_usXYkA. Captures of the real pages with the real clips; the voiceover is Sarvam's latest TTS model. The finished soundtrack was transcribed back with Saaras to check every line.
- [Try it in 2 minutes](TRY.md): a short guide for anyone who wants to test TagCheck. The browser route needs nothing, and the checker and fixer run with plain Python, no packages and no key. We followed it on a fresh clone (Windows only): 3 of 3 lines passed on its example, 4 of 5 on the handwritten page, the same as the published run.
- **Say your script** (`harness/dictate.py`): Sarvam Dictate writes down a script you say out loud, spoken directions included. The first instructions got 34 of 51 lines right, and Dictate invented a direction in all three recordings of one script, so TagCheck now drops any direction that was not heard. After tuning: 50 of 51 on those scripts, and 42 of 51 on 8 new ones in 5 languages, which is the number we publish.
- **Second opinion** (`harness/panel.py`): six models on Sarvam's Token Factory API directed the same unseen scripts. Sarvam 105B got 50 of 63 directions, the five open-weight models 60 to 62. Three of them now vote (60 of 63), and TagCheck lists the lines where they disagree. When all three agreed, they were right 41 of 41 times.
- **Dub check** (`harness/dub.py`): tagged lines go through Sarvam's Dubbing API and are checked again. The first result, 40 of 40 kept, looked too good. The dub copies loudness, but only 8 of 20 whispers were still breathy, so whispers now get their own check.
- Fixed our own fixer: a sound tag alone at the end of an emotion (`<happy> We won! [chuckle]`) became a request with no words in it. The sound now stays with the sentence before it, in Python and in the browser.
- The live page now opens with the problem: one script as written and after TagCheck, one press each, with the words that should not have been spoken marked. Below it, a card for each of the 9 Sarvam products with its result, taken from the result files. The demo video, a menu on phones and a preview image for shared links were missing before.
- The demo page starts with a menu of 7 demos. Each has one player for the whole script, and the line-by-line tables open on a click, so the page is a third shorter with every clip still there. Tables stack on phones.
- A person listened to the dubbed whispers on the demo page and still heard whispers, although our breathiness measure passed only 8 of 20. The page and README now say so.
- **Dictate warnings:** Dictate can put part of a line in brackets, and those words would then never be spoken. TagCheck said nothing; now it warns. It also points out a name you gave that never turned up.
- **Dictate with noise** (`harness/dictate_noise_eval.py`): the 8 unseen scripts again, with noise made by code. 42 of 51 lines right without noise, 35 and 36 with a fan, 39 and 38 with a TV in the next room. AI voices only; no real person or room is scored.
- **Stranger test:** a friend used TagCheck alone on a phone, with nothing explained. They typed their own whisper line and got "Ready to send", but nothing said the box cannot play it. It now says so and links to the clips. The recording also showed two voice scores running off the phone screen; fixed.

## Dec 28 (IST)
- **Automatic checks** (`action.yml`, `harness/ci.py`): one step in a GitHub repo checks every voice script on each push and marks the line that would go wrong. TagCheck's own tests now run on every push too, on Linux and Windows.
- Fixed the findings report: `FINDINGS.md` had lost its tables, so two findings read as if the numbers were missing. They are back.
- **Voice agent check** (`harness/agent.py`): Sarvam Voice Agents plays simulated callers against a practice cake shop agent, and TagCheck checks every line it said. 16 calls, two versions: 0 of 98 lines had a mark a voice may read out, so our extra advice in version 2 made no measurable difference.
  - Reading the calls showed what we had missed: all 16 opened with an old greeting, because its saved English translation was never refreshed. TagCheck now checks the greeting too.
  - In both version 1 complaint calls the agent offered a full refund nobody had allowed. TagCheck can't catch that; the README says so.
- **Cowork skill** (`harness/cowork.py`): the checker's rules as a skill for Sarvam Cowork. Six briefs, two runs each way: 9 of 12 scripts ready with it, 5 of 12 without; 3 of 48 lines flagged against 12 of 58. Cowork did not choose the skill by itself, so it has to be named. Writing only, no audio.

## Dec 29 (IST)
- The live page now shows all 11 Sarvam products: Voice Agents and Cowork have a card each, with their numbers read from the saved calls and replies.

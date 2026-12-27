# TagCheck

[![tests](https://github.com/Alafedoyinsola/tagcheck/actions/workflows/tests.yml/badge.svg)](https://github.com/Alafedoyinsola/tagcheck/actions/workflows/tests.yml)

**Do the docs' promises about Sarvam's latest TTS model hold up? TagCheck tests each one, in 11 languages, and shows you the evidence.**

Built for the Sarvam AI Year-End Hackathon, Beta Testers track.

**[Try it in 2 minutes](TRY.md)**: check your own script in the browser, no API key needed.

**Demo video (1:50): https://youtu.be/YgT6_usXYkA** (voiceover by Sarvam's latest TTS model)

**Live report with every clip: https://alafedoyinsola.github.io/tagcheck/** (409 clips, verdict per claim, all voices AI-generated)

Sarvam's latest TTS model performs a script: you add emotion tags such as `<whisper>` or `<happy>` and sound tags such as `[LAUGH]`. Its docs make specific claims, for example "tags are not spoken", "whisper fades in long requests" and "happy, angry and shout are the most reliable". TagCheck turns each claim into test cases, runs them through a round trip and writes one report with a verdict per claim, the numbers behind it, and every clip so you can listen.

## For Sarvam's TTS team

[**Beta findings**](https://alafedoyinsola.github.io/tagcheck/findings.html) ([Markdown](FINDINGS.md)): 8 issues, ranked by severity, each with a suggested fix and the evidence: the exact request, what Saaras heard, the API's `warnings` and a clip, or the scores where it takes many clips to see. The top one: SSML, closing sound tags and unknown sound tags are spoken aloud with an empty `warnings` list. The newest: happy, angry and sad often sound no different from an untagged line.

## How it works

```
text with tags ──► Sarvam TTS (Bulbul) ──► audio
                                          │
          Saaras speech to text (verbatim, word timestamps) ◄┘
                                          │
     words: CER / WER vs what we sent     │   audio: loudness, pitch, pace, voicing
     Sarvam Prism: same meaning? tag read aloud? how wrong?   vs several untagged takes
                                          ▼
                     report.html: verdict per claim + clips
```

| Sarvam product | What it does here |
| --- | --- |
| Bulbul (latest TTS model) | Makes every clip |
| Saaras | Hears every clip back, with word timings |
| Sarvam Prism | Judges each transcript: same meaning (probability), how far off (score), tag read aloud (probability) |
| Sarvam 105B | Reads free-form stage directions in a script and picks the emotion and sound tags |
| Document AI | Reads the script from a PDF, a photo or a Word file |
| Dictate | Writes down a script you say out loud, with the directions in brackets |
| Token Factory | Two open-weight models (GLM-5.3 Flash, DeepSeek V4.1 Flash) give a second opinion on the directions and vote with Sarvam 105B |
| Content Studio (Dubbing API) | Dubs whispered and shouted lines into another language, so TagCheck can test whether the delivery survives |
| Voice Agents (Tests API) | Plays simulated callers against your phone agent, so TagCheck can check every line it said |
| Cowork | Runs TagCheck's rules as a skill, so scripts are written cleaner before TagCheck checks them |
| Sarvam Translate | Writes the test lines for the 9 languages we can't write ourselves |

**Indian languages (11):** English (en-IN), Hindi (hi-IN), Bengali (bn-IN), Gujarati (gu-IN), Kannada (kn-IN), Malayalam (ml-IN), Marathi (mr-IN), Odia (od-IN), Punjabi (pa-IN), Tamil (ta-IN) and Telugu (te-IN). Each one is spoken by the TTS model, neutral and with `<happy>`, and heard back by Saaras. The emotion, fade and date tests run in English and Hindi, and the fixer writes dates in English or Hindi month names.

## Would a line with no tag pass, too?

The voice never says a line the same way twice. Our first emotion check compared a tagged take with **one** untagged take. When we ran untagged lines through it as a control, they passed 42% of the time for happy, angry and sad. So we threw that check out.

Now a tagged take has to stand out from several untagged takes by more than the voice varies on its own (`harness/noise.py`), with cutoffs set so that about 5% of untagged takes would pass. Scored on ten new lines, two voices each, four takes per voice:

| Tag | Tagged takes that pass | Untagged takes that pass | Untagged, old check |
| --- | --- | --- | --- |
| `<whisper>` | 16 of 16 | 2 of 16 | 0 of 48 |
| `<shout>` | 16 of 16 | 0 of 16 | 3 of 48 |
| `<angry>` | 7 of 16 | 1 of 16 | 14 of 48 |
| `<happy>` | 4 of 16 | 0 of 16 | 22 of 48 |
| `<sad>` | 1 of 16 | 0 of 16 | 24 of 48 |

Whisper and shout are unmistakable. The others often sound no different to our measures (loudness, pitch, pace, breathiness), though a person may still hear the emotion. This lowered several of our own demo scores, and we published the lower ones. [Every score](docs/noise_eval.json); reproduce it with `python harness/noise_eval.py`.

## What it tests

| Claim from the docs | How TagCheck tests it |
| --- | --- |
| Tags are not spoken | Looks for tag words in the transcript (word match + Prism, any script) |
| An emotion tag sets the performance | Tagged line vs six untagged takes: loudness, pitch, pace, voiced share |
| Happy, angry and shout are the most reliable | 3 takes per tag, success rate per tag |
| A sound tag is heard where it is placed | Word timestamps: is there a new, audible gap at the tag? |
| Unsupported tags are read as words | `[YAWN]`, `[/LAUGH]`, SSML, `(whispering)`, `<excited>` |
| Whisper fades after its sentence | One long whisper request vs one request per sentence |
| The soft, whisper-like voices whisper best | Each of the 7 voices, one sentence with and without `<whisper>`, English and Hindi, 3 takes, ranked |
| Write "3 November", not "3/11" | Both forms, English and Hindi |
| Works in 11 languages | A neutral and a happy line in each |

The audio checks are simple heuristics, not an emotion classifier. The report says so, and every row has the clip so a person can check.

## Check a script before you spend credits

The findings become a checker. It flags unknown or closed tags, SSML, stage directions like `(whispering)`, dates like `3/11`, an emotion stretched over several sentences, and the 500-character limit. Each warning cites the TagCheck result behind it. No key needed.

```bash
python harness/lint.py "<whisper> Shh. Don't wake the baby. We leave on 3/11 [LAUGH][/LAUGH]"
python harness/lint.py -f script.txt --json   # exit code 1 on errors, for CI
```

**In your own repo**, one step checks every script on each push and marks the exact line that would go wrong. One line in a file is one request; no key and no packages needed. Copy [`examples/check-scripts.yml`](examples/check-scripts.yml):

```yaml
- uses: Alafedoyinsola/tagcheck@main
  with:
    files: scripts/*.txt
```

### Fix it, then prove the fix

`fix.py` rewrites the script so the checker has nothing left to flag. It maps stage directions and unknown tags to the nearest supported tag (`(whispering)` → `<whisper>`, `<excited>` → `<happy>`, `[CHUCKLE]` → `[LAUGH]`), removes SSML and closing tags, writes dates in words, and splits the result into requests: one sentence per request after an emotion tag, the format that passed 41 of 42 whisper takes. When a whisper is involved, it also says which voice to use, based on the voice sweep.

`try_script.py` then round-trips **your** script. It speaks every request, has Saaras listen back, checks with Prism that no tag was read aloud, and compares each emotion request with four untagged takes of the same words. `--retakes 3` records a failed line again, up to three more times, with a stricter bar so that extra tries can't win by luck. It did not raise the score of any of our demo scripts, so it is off by default:

```bash
python harness/fix.py "<excited>We won! (whispering) Don't tell anyone. Party on 3/11 [chuckle][/LAUGH]."
python harness/try_script.py "<excited>We won! ..." --voice roopa_hi_narration
```

[One messy script, before and after](https://alafedoyinsola.github.io/tagcheck/demo.html):

| | Requests passing | Heard |
| --- | --- | --- |
| As written | 0 of 1 | "...the final, **whispering**, do not tell anyone yet. The party is on **three by eleven**. **Chuckle by**." |
| Fixed by TagCheck | 0 of 3 | No tag read aloud, but no emotion stood out with the default voice |
| Fixed, soft voice | 2 of 3 | Both whispers landed; the happy line came out flat with the narration voice |

### Let Sarvam 105B read the stage directions

Rules can turn `(whispering)` into `<whisper>`. They can't read `(leaning in, voice dropping)`, `*slams the table*` or a direction in Tamil, so the model says those words aloud. `direct.py` gives the script to Sarvam 105B:

```bash
python harness/direct.py -f script.txt                     # see the tags it picks
python harness/try_script.py -f script.txt --direct        # pick, speak, listen back, check
python harness/direct_eval.py                              # score it on 20 scripts
```

- **It can't change your words.** Code cuts the script into numbered lines and the model only labels them (emotion, sound). Our first version let the model write the script back, and it sometimes dropped a sentence.
- **Every label is checked.** Unknown tags or a missing line are rejected and asked for again; if nothing passes, you get the rule fixer's version and are told so.
- **Plain directions don't depend on the model.** `(whispering)` or `*laughs*` follow fixed rules; Sarvam 105B handles the free-form ones. A direction that ends up with no tag is reported, never dropped quietly.
- **Scored on scripts it was not tuned on:** 161 of 210 cues right (77%) over 10 scripts in 5 languages, 10 takes each. The rule fixer alone gets 1 of 21. It is weakest on hushed directions in Marathi and Hinglish (3 of 20). Answers vary: four full runs gave 161 to 171 of 210. Read the tags before you spend credits. [Every answer](docs/direct_eval.json).
- **Heard in the audio:** on [one scene](https://alafedoyinsola.github.io/tagcheck/demo.html#director), rules only had every direction read aloud (0 of 1 passed). Directed, none were, and 1 of 4 lines passed: the whisper landed, the other emotions did not stand out with that voice.

### Get a second opinion

```bash
python harness/panel.py "(softly) Someone is coming. (clears throat) Good evening."
python harness/try_script.py -f script.txt --panel         # three models vote, then speak and check
python harness/director_eval.py                            # compare six models, about 8 minutes
```

We ran the same prompt and checks on six models through Sarvam's API, on 10 scripts none of them was tuned on (3 takes each, 63 directions):

| Model | Directions right |
| --- | --- |
| Sarvam 105B | 50 of 63 |
| GLM-5.3 | 62 of 63 |
| GLM-5.3 Flash | 62 of 63 |
| Gemma 4 31B | 62 of 63 |
| Qwen 3.8 27B | 60 of 63 |
| DeepSeek V4.1 Flash | 61 of 63 |
| **Panel: 105B, GLM-5.3 Flash and DeepSeek vote** | **60 of 63** |

The panel does not beat the best single model. What it adds is a warning: when all three agreed on a line's emotion they were right 41 of 41 times, and it lists the lines where they disagree (10 here, 8 of them right after the vote). Its two extra models were picked by price and tuning score, not by this table. Sarvam 105B usually understood the direction ("soft voice") but did not always choose whisper; other reasoning settings gave it 17 to 19 of 21. It is a small test with one prompt, not a ranking of the models. [Every answer](docs/director_eval.json).

### Say your script out loud

```bash
python harness/dictate.py memo.m4a                                        # just write it down
python harness/try_script.py -f tests/spoken/party.mp3 --names Meera      # write it down, direct, speak, check
```

Record up to 30 seconds and say the directions as you go: "Whispering. The cake is in the kitchen. Now shouting. Happy birthday, Meera!" Dictate drops the ums, keeps your corrections and puts each direction in brackets. TagCheck then compares the script with what was heard: a direction nobody said is dropped, and any other added word is listed. It also warns when a bracket does not look like a direction, because Dictate sometimes puts part of a line in brackets and those words would never be spoken (in English; in other languages it only catches questions). `--names` spells names your way, and a name that never turns up is pointed out.

On 8 new scripts in 5 languages, each read by 3 AI voices, 42 of 51 lines came back with exact words and the right direction. Most misses were a direction left as a spoken sentence ("Getting nervous."), so read the script before you spend credits. We then added noise made by code to the same recordings. Sent again clean, 42 of 51 lines were right; with a fan, 35 and 36; with a TV in the next room, 39 and 38 (noise 10 and 5 dB below the voice). Counting is strict: "ten" for "10" is a miss. We have not scored a real room or a real person's voice. [Every result](docs/dictate_eval.json), [with noise](docs/dictate_noise_eval.json); [listen](https://alafedoyinsola.github.io/tagcheck/demo.html#spoken).

### Check that a whisper survives a dub

```bash
python harness/dub.py "<whisper> The key is under the blue flowerpot." --to hi ta
```

TagCheck speaks the line with and without its tag, sends all takes through Sarvam's Dubbing API in one recording, cuts the dub at the same times and runs the usual delivery check on it. Saaras and Prism then compare the words. It prints the estimated cost first (Rs 40 per minute of audio for each language) and keeps finished dubs, so a rerun is free.

On 12 lines and 40 dubbed takes (English to Hindi and Tamil, Hindi to English, two AI voices):

| In the dub | Takes |
| --- | --- |
| Shouts still louder or higher than the untagged line | 20 of 20 |
| Whispers still quieter | 20 of 20 |
| Whispers that still measure as breathy | **8 of 20** |
| Untagged lines that passed by chance | 2 of 60 |

So the dub copies how loud a line is, but by our measure most whispers lose their breathiness. One person then played the dubbed whispers on the demo page and still heard whispers, so that measure looks too strict for dubs: trust your ears over it. We added the breathiness check after the first results looked too good; a second measure of voicing agreed with it. Prism was unsure about the words of 5 takes, and some of those may be Saaras mishearing the dub. This is a small test, so listen before you trust it. [Every take](docs/dub_eval.json); [listen](https://alafedoyinsola.github.io/tagcheck/demo.html#dub).

### Check what your voice agent says

```bash
python harness/agent.py --calls docs/agent_calls.json --greeting "Hello, this is Meera's Bakes. How can I help you today?"   # our 16 calls, no key
python harness/agent.py --version 1 --version 2 --greeting "..." --speak                                                    # your own agent
```

A voice agent writes its own lines, so nobody reads them before a caller hears them. Sarvam Voice Agents plays simulated callers against a saved version of your agent. TagCheck then checks every line the agent said for things a voice may read out, such as "(laughs)", "\*\*Total\*\*" or "30/12", and checks that each call opens with the greeting you wrote. It prints the cost first (Rs 2 a call) and keeps finished calls, so a rerun is free.

We tried it on a practice cake shop agent: 4 situations, 2 calls each, two versions (after one trial call that is not counted). Version 2 had four extra lines of advice about writing for the ear.

| | Version 1 | Version 2, with our advice |
| --- | --- | --- |
| Agent lines with a mark a voice may read out | 0 of 49 | 0 of 49 |
| Calls that opened with the wrong greeting | **8 of 8** | **8 of 8** |
| Calls that passed Sarvam's own test | 8 of 8 | 7 of 8 |

- **Our advice made no measurable difference.** The agent already wrote clean lines without it.
- **Every call opened with the wrong greeting**, "Hi, I am Shubh calling from Sarvam". We had changed the greeting but not refreshed its saved English translation, and the calls used that one. The editor shows a small warning; the automated tests still passed 15 of 16 calls. We found this by reading the calls, then added the greeting check.
- **What it can't catch:** promises the agent makes up. In both version 1 complaint calls it offered a full refund that its instructions never mention. Read your calls too.

This is one agent and 16 short calls, all in English. We don't know whether the platform cleans the text before we get it. [Every call](docs/agent_calls.json); the instructions are in `tests/agent/`.

### Give the rules to Sarvam Cowork

```
python harness/cowork.py check "cowork/replies/*.md"   # check the four saved replies, no key
python harness/cowork.py skill                      # rebuild cowork/SKILL.md after a rule changes
```

The checker finds problems after a script is written. [`cowork/SKILL.md`](cowork/SKILL.md) is a skill for Sarvam Cowork that gives it the same rules, with the reasons, before it writes. It is built from the checker's own code, so the two can't drift apart. In Cowork, open Skills > New Skill > Upload, choose the file, then start a chat with `/tagcheck-voice-script`.

We gave Cowork the same six short briefs four times. A script is ready when the checker flags nothing and every tag the brief needs is there.

| | Scripts ready | Lines flagged |
|---|---|---|
| Without the skill, 2 runs | 5 of 12 | 12 of 58 |
| With the skill, 2 runs | 9 of 12 | 3 of 48 |

- Every flagged line had the same problem: more than one sentence under one emotion tag, which can fade after the first. Cowork used no wrong tags in any run, with or without the skill.
- All three misses with the skill were short shouts, such as "Run! Run out of the house now!"
- Cowork did not pick the skill by itself the one time we left it to choose, so start the chat with its name. That run is counted as "without".
- This is a small test of the writing only. We did not turn these scripts into audio.

### Start from a PDF or a photo

```bash
python harness/read_doc.py page.jpg --lang hi --kind handwritten      # just read it
python harness/try_script.py -f scene.pdf --direct                    # read, pick tags, speak, check
```

Document AI reads the page. `read_doc.py` then leaves out page numbers and running headers (and lists them), turns screenplay name lines and two-column tables into `NAME: line`, and joins lines the page width broke. All 6 test files came back exactly as written: a screenplay PDF, a table, a tilted note in a handwriting-style font, and Hindi, Tamil and Bengali pages. Those are clean, made-up pages. On [one real handwritten page](https://alafedoyinsola.github.io/tagcheck/demo.html#handwriting) it read every spoken word correctly and misread one speaker name (MAYA as MATA, not spoken), and 4 of 5 lines passed; the fifth had "laughs" without brackets, which TagCheck flags. That is one page by one writer, so check your own photo before you spend credits. In audio, [the note](https://alafedoyinsola.github.io/tagcheck/demo.html#photo) passed 4 of 6 lines; one happy and one sad line did not stand out.

The same checker and fixer run in the browser at the top of the [live report](https://alafedoyinsola.github.io/tagcheck/#studio). The report also has a **listen and judge** mode: answer "does it do what the text asks?" under any clip, and see how often your ear agrees with TagCheck's automatic checks.

## Run it

Needs Python 3.11+ and a Sarvam API key from [Indus](https://indus.sarvam.ai).

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows; on macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # then fill in SARVAM_API_KEY and TTS_MODEL
python harness/run.py --dry-run # offline: synthetic audio, checks the pipeline
python tests/test_tagcheck.py   # offline unit tests (Python and browser checker agree)
python harness/run.py --name day1
```

Open `runs/day1/report.html`. Clips and API answers are cached in `runs/<name>/cache`, so a rerun costs no credits. `--only emo_en` runs one slice; `--takes 1` makes it cheaper.

`TTS_MODEL` is read from `.env` on purpose: the model is in private beta, so its id is not in this repo.

## Files

- `harness/cases.py`: every test case, each linked to the claim it tests
- `harness/sarvam.py`: REST client for TTS, STT, Prism, Translate, Sarvam 105B, Token Factory, Document AI, Dictate and Dubbing
- `harness/audio.py`, `harness/textscore.py`: measurements
- `harness/noise.py`: is a change bigger than normal variation? `harness/noise_eval.py` sets the cutoffs and scores them on new lines
- `harness/run.py`: the round trip; `harness/report.py`: the HTML report
- `harness/publish.py`: copies a run to `docs/` (report + MP3 clips) for GitHub Pages
- `harness/lint.py`, `harness/fix.py`, `harness/web/lint.js`: the script checker and fixer, in Python and in the browser
- `harness/try_script.py`: round-trip test for your own script
- `harness/read_doc.py`: script from a PDF, photo or Word file; `harness/read_eval.py` and `tests/pages/` check it
- `harness/direct.py`: Sarvam 105B picks the tags; `harness/direct_eval.py` and `tests/direct_scripts.json` score it
- `harness/panel.py`: three models vote on the tags; `harness/director_eval.py` compares six models
- `harness/dub.py`: does the delivery survive a dub; `harness/dub_eval.py` scores it
- `harness/agent.py`: checks what a voice agent said in test calls; `tests/agent/` has the cases and instructions, `tests/test_agent.py` the tests
- `harness/cowork.py`: builds the Cowork skill and checks what Cowork writes; `cowork/` has the skill and the four replies, `tests/cowork/` the briefs, `tests/test_cowork.py` the tests
- `harness/dictate.py`: script from a recording; `harness/dictate_eval.py`, `harness/dictate_noise_eval.py` and `tests/spoken_scripts.json` score it
- `TRY.md`: a short guided tour
- `VIDEO.md`: shot list for the demo video
- `harness/findings.py`: the beta findings page and `FINDINGS.md`, generated from the results
- `harness/ci.py`, `action.yml`: the checker as a GitHub Action; `examples/` has a good script, a bad one and a workflow to copy
- `tests/test_tagcheck.py`, `tests/test_ci.py`: offline tests, run on every push on Linux and Windows (`.github/workflows/tests.yml`)
- `PROGRESS.md`: daily build log

## Licence

MIT

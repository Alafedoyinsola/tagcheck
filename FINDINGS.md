# Beta findings: Sarvam's latest TTS model

8 findings from TagCheck's run, for Sarvam's TTS team. Each one has the evidence and a suggested fix. Where one request shows the problem: the exact request, what Saaras heard, the API's `warnings` and a clip. Live version with players: https://alafedoyinsola.github.io/tagcheck/findings.html

## 1. Unsupported markup is spoken aloud, with no warning (High)

SSML, a closing sound tag and an unknown sound tag were read out as words, and the response's `warnings` list was empty for all 3. Only 1 of 5 unsupported inputs produced any warning. Scripts written by LLMs or ported from other TTS engines can contain exactly this markup.

- **bad_ssml** (en-IN, `aparna_en_companion`) · [clip](https://alafedoyinsola.github.io/tagcheck/audio/bad_ssml_t0_006d76de46d2.mp3)
  - sent: `<speak>Please hold the line.</speak>`
  - heard: Less than, speak, greater than, please hold the line, less than, by, speak, greater than.
  - warnings: `[]`
- **bad_closed_sound** (en-IN, `aparna_en_companion`) · [clip](https://alafedoyinsola.github.io/tagcheck/audio/bad_closed_sound_t0_8e7a353b1409.mp3)
  - sent: `That was so funny [LAUGH][/LAUGH] honestly.`
  - heard: That was so funny. By LA. Honestly.
  - warnings: `[]`
- **bad_yawn** (en-IN, `aparna_en_companion`) · [clip](https://alafedoyinsola.github.io/tagcheck/audio/bad_yawn_t0_ba21ead20612.mp3)
  - sent: `[YAWN] It is very late and I should go to bed.`
  - heard: Yawn. It is very late and I should go to bed.
  - warnings: `[]`

**Suggested fix:** Strip markup the engine does not support (SSML elements, closing `[/TAG]`), or at least add it to `warnings`, the way unknown emotion tags already are. An optional strict mode that returns 400 would let pipelines fail fast.

*TagCheck today:* TagCheck's checker flags all three (rules ssml, closed_sound, unknown_tag); the fixer removes them.

## 2. Unknown emotion tags are silently remapped (Medium)

`<excited>` was performed as `<happy>`. The audio gives no sign of it, and the only trace is a warning in the response (`'excited' tag was resolved to '<happy>'`). The mapping is reasonable, but we found no alias list in the docs, and a client that ignores `warnings` never knows.

- **bad_unknown_emotion** (en-IN, `aparna_en_companion`) · [clip](https://alafedoyinsola.github.io/tagcheck/audio/bad_unknown_emotion_t0_0042d92106ba.mp3)
  - sent: `<excited>We won the match today!`
  - heard: We won the match today.
  - warnings: `["'excited' tag was resolved to '<happy>'"]`

**Suggested fix:** Document the alias table (which unknown names map to which of the 8 tags), and consider a strict mode that rejects unknown tags instead.

*TagCheck today:* TagCheck's fixer applies the same kind of mapping explicitly, so the change is visible in the script.

## 3. A whisper fades after its first sentence (Medium)

The docs warn about this, and we can see it clearly. In one four-sentence request with a single `<whisper>`, the voiced share (the part of the audio that is voice rather than breath) jumped after the first sentence. Sent one sentence per request, it was lower in 6 of 8 sentences, so per-sentence requests help but do not guarantee a whisper. Like for like (the same 2 voices and languages, different lines), `<whisper>` passed in 6 of 6 one-sentence takes but 3 of 6 three-sentence takes, judged on their opening words (neha_en_latenight, simran_hi_latenight). Across all seven soft voices, 41 of 42 one-sentence takes passed.

| Lang | One request, sentence 1 → 4 | One request per sentence |
| --- | --- | --- |
| en | 0.30 → 0.64 → 0.81 → 0.72 | 0.51 / 0.37 / 0.49 / 0.74 |
| hi | 0.35 → 0.77 → 0.75 → 0.73 | 0.25 / 0.54 / 0.65 / 0.63 |

- **one request** (en-IN, `neha_en_latenight`) · [clip](https://alafedoyinsola.github.io/tagcheck/audio/fade_en_one_request_t0_50d4b9c462de.mp3)
  - sent: `<whisper>Shh, listen carefully. The guard changes at midnight. When the light goes out, you walk to the gate. Do not run, and do not look back.`
  - heard: Shh. Listen carefully. The guard changes at midnight. When the light goes out, you walk to the gate. Do not run and do not look back.
  - warnings: `[]`

**Suggested fix:** Carry the emotion state across sentence boundaries within a request, or re-apply the last emotion tag at each sentence internally. If that is by design, state the numbers in the docs, for example "a whisper lasts about one sentence".

*TagCheck today:* TagCheck's fixer splits tagged text into one sentence per request and repeats the tag on each.

## 4. How well a voice whispers varies about 4x between voices (Medium)

Among the seven voices the docs call soft and whisper-like, the voiced share fell by 0.45 for `roopa_hi_narration` (6/6 takes passed) but only 0.12 for `simran_hi_latenight` (6/6).


**Suggested fix:** Publish a small per-voice table showing which tags each voice renders strongly. Developers pick a voice first and only find this out after spending credits.

*TagCheck today:* Full ranking with every clip: [report, Voices](https://alafedoyinsola.github.io/tagcheck/#voices).

## 5. Happy, angry and sad often sound no different from an untagged line (Medium)

We compared tagged takes with several untagged takes of the same line, so normal take-to-take variation does not count as a change. Shout and whisper stood out every time. Angry, happy and sad often did not, although the docs list happy and angry among the most reliable tags. Ten one-sentence lines in English and Hindi, two voices each, four takes per voice:

| Tag | Tagged takes that stand out | Untagged takes that do (false alarms) |
| --- | --- | --- |
| `<shout>` | 16 of 16 | 0 of 16 |
| `<whisper>` | 16 of 16 | 2 of 16 |
| `<angry>` | 7 of 16 | 1 of 16 |
| `<happy>` | 4 of 16 | 0 of 16 |
| `<sad>` | 1 of 16 | 0 of 16 |

Our measures are loudness, pitch, pace and breathiness, so a listener may hear an emotion they miss.


**Suggested fix:** Publish a success rate per tag and voice, measured against untagged takes. An intensity setting, or a seed so that a good take can be reproduced, would also help.

*TagCheck today:* Every score is in [the report](https://alafedoyinsola.github.io/tagcheck/#control); `try_script.py` marks a line whose emotion does not stand out.

## 6. Slash dates are read as fractions in en-IN and hi-IN (Low)

"3/11" became "three by eleven" in English and "तीन बाय ग्यारह" in Hindi. The docs advise writing "3 November", which works, but dates written dd/mm are everywhere in Indian text (bills, appointments, IVR).

- **num_en_date_slash** (en-IN, `aparna_en_companion`) · [clip](https://alafedoyinsola.github.io/tagcheck/audio/num_en_date_slash_t0_f911670dc843.mp3)
  - sent: `Your appointment is on 3/11 at 4 pm.`
  - heard: Your appointment is on three by eleven at four p.m.
  - warnings: `[]`
- **num_hi_date_slash** (hi-IN, `roopa_hi_companion`) · [clip](https://alafedoyinsola.github.io/tagcheck/audio/num_hi_date_slash_t0_117dfa2bafc3.mp3)
  - sent: `आपकी अपॉइंटमेंट 3/11 को शाम 4 बजे है।`
  - heard: आपकी अपॉइंटमेंट तीन बाय ग्यारह को शाम चार बजे है।
  - warnings: `[]`

**Suggested fix:** For en-IN and hi-IN, normalise an unambiguous dd/mm or dd/mm/yyyy to a spoken date, or add a `date_format` hint.

*TagCheck today:* TagCheck's fixer rewrites dd/mm dates in words, in English or Hindi month names.

## 7. Stage directions in brackets are spoken (Low)

"(whispering)" was read as the word "Whispering". That is the documented behaviour, but LLM-written scripts commonly use this style, so a real script can easily go wrong this way.

- **bad_paren** (en-IN, `aparna_en_companion`) · [clip](https://alafedoyinsola.github.io/tagcheck/audio/bad_paren_t0_79b2a7209da1.mp3)
  - sent: `(whispering) Please hold the line.`
  - heard: Whispering, please hold the line.
  - warnings: `[]`

**Suggested fix:** Add a warning when a bracketed word matches a tag name, for example "(whispering): did you mean <whisper>?".

*TagCheck today:* TagCheck maps these to the matching tag.

## 8. Saaras: whispered words are slightly harder to transcribe (Note)

Whispered clips came back almost word-perfect, but not quite: "The guard changes at midnight" was heard as "The card changes at midnight", and a whispered "श्श" lost a letter. Unvoiced consonants are the hard case.

- **fade_en_split_1** (en-IN, `neha_en_latenight`) · [clip](https://alafedoyinsola.github.io/tagcheck/audio/fade_en_split_1_t0_290a95ff1614.mp3)
  - sent: `<whisper>The guard changes at midnight.`
  - heard: The card changes at midnight.
  - warnings: `[]`

**Suggested fix:** Worth a look if Saaras is meant to transcribe ASMR, bedtime-story or late-night content.

*TagCheck today:* TagCheck counts this in CER and keeps the clip for listening.

## What works well

- Supported tags are never spoken: 0 of 93 tagged clips, checked by word match and Sarvam Prism.
- Sound tags land exactly where they are placed: an audible gap at the tag in 24 of 24 takes, in English and Hindi.
- All 22 language clips (11 languages, neutral and happy) generated and came back through Saaras.
- `<shout>` and one-sentence `<whisper>` are unmistakable: 32 of 32 takes stood out clearly from untagged ones, on lines and voices we had not tuned for.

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

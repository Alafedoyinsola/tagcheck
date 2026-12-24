# TagCheck

**Do the docs' promises about Sarvam's latest TTS model hold up? TagCheck tests each one, in 11 languages, and shows you the evidence.**

Built for the Sarvam AI Year-End Hackathon, Beta Testers track.

**Live report with every clip: https://alafedoyinsola.github.io/tagcheck/** (204 clips, verdict per claim, all voices AI-generated)

Sarvam's latest TTS model performs a script: you add emotion tags such as `<whisper>` or `<happy>` and sound tags such as `[LAUGH]`. Its docs make specific claims, for example "tags are not spoken", "whisper fades in long requests" and "happy, angry and shout are the most reliable". TagCheck turns each claim into test cases, runs them through a round trip and writes one report with a verdict per claim, the numbers behind it, and every clip so you can listen.

## How it works

```
text with tags ──► Sarvam TTS (Bulbul) ──► audio
                                          │
          Saaras speech to text (verbatim, word timestamps) ◄┘
                                          │
     words: CER / WER vs what we sent     │   audio: loudness, pitch, pace, voicing
     Sarvam Prism: same meaning? tag read aloud? how wrong?   vs an untagged twin
                                          ▼
                     report.html: verdict per claim + clips
```

| Sarvam product | What it does here |
| --- | --- |
| Bulbul (latest TTS model) | Makes every clip |
| Saaras | Hears every clip back, with word timings |
| Sarvam Prism | Judges each transcript: same meaning (probability), how far off (score), tag read aloud (probability) |
| Sarvam Translate | Writes the test lines for the 9 languages we can't write ourselves |

## What it tests

| Claim from the docs | How TagCheck tests it |
| --- | --- |
| Tags are not spoken | Looks for tag words in the transcript (word match + Prism, any script) |
| An emotion tag sets the performance | Tagged line vs the same words untagged: loudness, pitch, pace, voiced share |
| Happy, angry and shout are the most reliable | 3 takes per tag, success rate per tag |
| A sound tag is heard where it is placed | Word timestamps: is there a new, audible gap at the tag? |
| Unsupported tags are read as words | `[YAWN]`, `[/LAUGH]`, SSML, `(whispering)`, `<excited>` |
| Whisper fades after its sentence | One long whisper request vs one request per sentence |
| The soft, whisper-like voices whisper best | Each of the 7 voices, one sentence with and without `<whisper>`, English and Hindi, 3 takes, ranked |
| Write "3 November", not "3/11" | Both forms, English and Hindi |
| Works in 11 languages | A neutral and a happy line in each |

The audio checks are simple heuristics, not an emotion classifier. The report says so, and every row has the clip so a person can check.

## Run it

Needs Python 3.11+ and a Sarvam API key from [Indus](https://indus.sarvam.ai).

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows; on macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # then fill in SARVAM_API_KEY and TTS_MODEL
python harness/run.py --dry-run # offline: synthetic audio, checks the pipeline
python harness/run.py --name day1
```

Open `runs/day1/report.html`. Clips and API answers are cached in `runs/<name>/cache`, so a rerun costs no credits. `--only emo_en` runs one slice; `--takes 1` makes it cheaper.

`TTS_MODEL` is read from `.env` on purpose: the model is in private beta, so its id is not in this repo.

## Files

- `harness/cases.py`: every test case, each linked to the claim it tests
- `harness/sarvam.py`: REST client for TTS, STT, Prism and Translate
- `harness/audio.py`, `harness/textscore.py`: measurements
- `harness/run.py`: the round trip; `harness/report.py`: the HTML report
- `harness/publish.py`: copies a run to `docs/` (report + MP3 clips) for GitHub Pages
- `PROGRESS.md`: daily build log

## Licence

MIT

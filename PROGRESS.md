# Progress log

## Day 1: Dec 25 (IST) / Dec 24 evening (WAT)
- Read the docs for the new TTS model, Saaras, Sarvam Prism and Sarvam Translate.
- Turned the docs' claims into test cases (emotion tags, sound tags, unsupported tags, whisper fade, dates, 11 languages).
- Built the round trip: TTS -> Saaras (verbatim, word timestamps) -> CER/WER + Prism judgement + audio measures vs untagged twins.
- HTML report with a verdict per claim and every clip.
- Dry-run mode (synthetic audio) so the pipeline is tested without credits.

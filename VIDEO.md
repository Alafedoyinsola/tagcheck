# Demo video: shot list (about 90 seconds)

**Published: https://youtu.be/YgT6_usXYkA** (1:50). It shows captures of the real pages and plays the real clips. The voice-over is Sarvam's latest TTS model,
and its wording differs slightly from this plan.

The original plan, for recording it by hand:
Every line matches a real result in this repo, so nothing needs to be faked.

**Before recording**
- Open these tabs, in this order: `demo.html#handwriting`, `demo.html#director`, the report, `findings.html`, and the Studio
  (all under `https://alafedoyinsola.github.io/tagcheck/`).
- Browser zoom 110-125%, light mode, notifications off.
- Turn the volume up. Shots 2 and 4 play clips, so record system audio too (OBS or Xbox Game Bar, `Win+Alt+R`).
- Play each clip once first, so it starts at once when you record.
- Say "Sarvam's latest TTS model". Never say or show the model's name.

| # | Time | On screen | Voice-over |
|---|------|-----------|------------|
| 1 | 0:00-0:08 | `demo.html#handwriting`: the notebook page fills the screen | "This is a script in someone's handwriting. It says whispering, scared, shouting. Can a voice model perform it?" |
| 2 | 0:08-0:22 | `demo.html#director`: under **Rules only**, play the clip and stop it after "don't look now" (about 6 s) | "Send directions like that straight to Sarvam's latest TTS model, and listen." *(clip)* "It reads them out loud." |
| 3 | 0:22-0:36 | Back to `#handwriting`: scroll from the page to the text, then to the tags | "TagCheck fixes that. Document AI reads the handwriting. Sarvam 105B picks a tag for each direction. It only labels lines, so it can't change a word." |
| 4 | 0:36-0:50 | Under **A real handwritten page**, play the tagged clips of "Don't turn on the light", "You scared me!" and "Make a wish" | "Now the same page, performed." *(three clips)* |
| 5 | 0:50-1:08 | The verdict column, stopping on the "laughs" row, then the 4 / 5 card | "Then it checks itself. Saaras listens back, Prism looks for tags read aloud, and each emotion has to stand out from several plain takes. Four of five passed. On this line the writer forgot the brackets, so the voice said 'laughs'. TagCheck caught it." |
| 6 | 1:08-1:20 | The report: the headline numbers, then `#control` (the untagged column) | "I tested the checker, too. My first version passed lines with no tag at all, so I rebuilt it. Whisper and shout always stand out. Happy and sad rarely do." |
| 7 | 1:20-1:27 | `findings.html`: the list of 8 | "Sarvam's team gets eight findings, each with evidence and a suggested fix." |
| 8 | 1:27-1:32 | The Studio, with **Messy script** loaded | "Try your own script in the Studio. TagCheck." |

**If it runs long:** cut shot 7 first, then the second half of shot 6.

**Facts behind each line** (so you can answer questions)
- Shot 2: `runs/try-demo-scene-rules`. Saaras heard "Maya, leaning in, voice dropping, Do not look now..." and 0 of 1 passed.
- Shot 3: 6 of 6 drawn test pages were read exactly (`docs/read_eval.json`). Sarvam 105B got 161 of 210 cues right (161 to 171 over four full runs) on scripts
  it was not tuned on; the rule fixer got 1 of 21 (`docs/direct_eval.json`). It often misses hushed directions in Marathi and Hinglish.
- Shots 1, 3, 4 and 5: `runs/try-demo-handwritten`, 4 of 5. One real page by one writer; a printed logo is covered. Every spoken word was read
  correctly, and the name MAYA came back as MATA (names are not spoken).
  Other runs: the drawn note 4 of 6, `runs/try-demo-scene-direct` 1 of 4, the Hindi page 2 of 3.
- Shot 6: `docs/noise_eval.json`. The old check passed untagged lines 42% of the time for happy, angry and sad (60 of 144). With the new one,
  whisper and shout pass 32 of 32, angry 7, happy 4 and sad 1 of 16, and untagged lines 3 of 80. Our measures can miss an emotion a person hears.
- Shot 7: `FINDINGS.md`.

**After recording**
- Keep it between 90 and 120 seconds. Upload to YouTube (unlisted is fine) or Loom.
- Put the link in the README, the leaderboard update, the final form and post 5.

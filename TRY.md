# Try TagCheck in 2 minutes

Pick a route. The first two need no API key and no installs.

| Route | You need | You see |
| --- | --- | --- |
| [1. In the browser](#1-in-the-browser) | nothing | your own script checked and fixed, and real clips |
| [2. In a terminal](#2-in-a-terminal) | Git and Python 3.11+ | the same checker and fixer, ready for CI |
| [3. With your Sarvam key](#3-with-your-sarvam-key) | a key and access to the TTS beta | your script spoken, heard back and judged |

## 1. In the browser

1. Open the [Studio](https://alafedoyinsola.github.io/tagcheck/#studio) and click **Messy script**. You get 4 errors and 1 warning, each with the test result behind it.
2. Click the **Fixed** tab. The script is now 3 clean requests, ready to copy as JSON.
3. Replace the text with your own script. It is checked in your browser; nothing is sent anywhere.
4. Hear why it matters: on [this scene](https://alafedoyinsola.github.io/tagcheck/demo.html#director), play the clip under **Rules only**. The voice reads "leaning in, voice dropping" out loud.
5. Then press play on [a real handwritten page](https://alafedoyinsola.github.io/tagcheck/demo.html#handwriting), and open **every line** to see which one failed and why.

## 2. In a terminal

On macOS or Linux, type `python3` instead of `python`.

```bash
git clone --depth 1 https://github.com/Alafedoyinsola/tagcheck
cd tagcheck
python harness/lint.py "(whispering) Don't wake the baby. We leave on 3/11. (shouting) Get out of the way."
python harness/fix.py "(whispering) Don't wake the baby. We leave on 3/11. (shouting) Get out of the way."
```

`lint.py` finds 2 errors and 1 warning, and exits with code 1, so it can stop a bad script in CI. `fix.py` prints:

```
3 request(s):
  1. <whisper> Don't wake the baby.
  2. <whisper> We leave on 3 November.
  3. <shout> Get out of the way.
```

## 3. With your Sarvam key

This one takes longer the first time, because it installs four Python packages.

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

On macOS or Linux, use `source .venv/bin/activate` and `cp .env.example .env`. If PowerShell says running scripts is disabled, use Command Prompt instead.

Open `.env` and fill in `SARVAM_API_KEY` and `TTS_MODEL` (the model id from your beta access email). Then:

```bash
python harness/try_script.py "(whispering) Don't wake the baby. We leave on 3/11. (shouting) Get out of the way." --voice roopa_hi_narration --name first
```

TagCheck speaks each line, has Saaras listen back, asks Prism whether a tag was read aloud, and compares each tagged line with four untagged takes. Open `runs/try-first/report.html` to hear every clip.

- **Time and cost:** about 15 to 30 seconds in our runs. It makes 15 short clips (3 tagged, 12 untagged). Running it again is free, because clips are cached.
- **Your result can differ.** The voice never says a line the same way twice. We chose whisper and shout here because they are the tags that stand out most; happy and sad often don't, and TagCheck will tell you so.

**More to try with a key**

```bash
python harness/direct.py "MAYA: (leaning in, voice dropping) Don't look now. RAVI: (slams the table) I told you to keep quiet."
python harness/try_script.py -f tests/pages/handwritten.jpg --kind handwritten --direct --voice roopa_hi_narration --name page
python harness/try_script.py -f tests/spoken/party.mp3 --names Meera --voice roopa_hi_narration --name spoken
```

The first shows the tags Sarvam 105B picks for free-form stage directions. The second goes from a photo of a handwritten page to a checked performance. The third starts from a recording of someone saying the script.

## Where to look next

- [The report](https://alafedoyinsola.github.io/tagcheck/): every claim we tested, with every clip
- [Beta findings](https://alafedoyinsola.github.io/tagcheck/findings.html): 8 issues for Sarvam's TTS team
- [How we tested our own checker](https://alafedoyinsola.github.io/tagcheck/#control)
- [The 1:50 video](https://youtu.be/YgT6_usXYkA)

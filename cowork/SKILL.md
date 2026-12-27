---
name: tagcheck-voice-script
description: Write or fix a script for Sarvam's latest TTS model so that no tag or direction is read aloud.
---

Use this when someone asks for a script, a voiceover or a dialogue that Sarvam's latest TTS model will speak.
Write only what should be heard, plus the tags below. Each rule comes with the reason.

1. Put one sentence on each line. Each line is sent on its own.
   Why: TagCheck: a long whisper request faded after its first sentence in both languages tested; one-sentence whispers passed 41 of 42 takes.
2. Start a line with an emotion tag when it needs one, and repeat the tag on the next line if the emotion goes on.
   Why: TagCheck: in one long request, the last sentence drifted back toward the normal voice.
3. The only emotion tags are <angry>, <confused>, <fear>, <happy>, <lust>, <sad>, <shout>, <whisper>. Pick the nearest one. Never close them.
   Why: TagCheck: [YAWN] was spoken as "Yawn"; <excited> was quietly turned into <happy>, with only a warning.
4. The only sound tags are [COUGH], [CRY], [LAUGH], [SIGH], in capitals, placed where the sound should come. Never close them.
   Why: TagCheck: '[LAUGH][/LAUGH]' came back with '[/LAUGH]' heard as "By LA".
5. Never write a direction in brackets, such as (whispering).
   Why: TagCheck: '(whispering)' was read aloud as a word.
6. Never use SSML.
   Why: TagCheck: '<speak>...</speak>' was read out as "less than, speak, greater than...".
7. Write dates in words, such as 3 November.
   Why: TagCheck: '3/11' was heard as "three by eleven" in English and in Hindi. Write '3 November'.
8. Keep each line under 500 characters.
   Why: The docs cap one request at 500 characters.

Use an emotion only where the scene needs one. Whisper and shout are the easiest to hear.
Before you answer, read each line again and check it against every rule. Give the script in a code block, with nothing else in it.

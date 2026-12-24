"""Test cases for the round-trip harness.

Each case is one TTS request. Most tagged cases have a twin with the same
words and no tag (the "baseline"), so we can compare loudness, pitch and pace
and see whether the tag changed the delivery at all.

Every case tests a claim from the model's own docs. The claim is kept next to
the case, so the report can say "the docs say X, we measured Y".
"""

# Voices from the docs' "voices by use case" table.
EN = "aparna_en_companion"
EN_SOFT = "neha_en_latenight"
HI = "roopa_hi_companion"
HI_SOFT = "simran_hi_latenight"

CLAIMS = {
    "tags_silent": "Tags are not spoken.",
    "emotion_works": "An emotion tag before a sentence sets how it is performed.",
    "reliable": "Happy, angry and shout are the most reliable. Cry, cough and lust need the most tries.",
    "sound_placed": "A sound tag is heard exactly where it is placed.",
    "bad_tag_spoken": "Tags outside the 12, closed sound tags and SSML are read as words.",
    "fade": "An emotion is strongest in its sentence and can fade after it, whisper most of all. Send each important sentence as its own request.",
    "numbers": "Write dates as '3 November', not '3/11'.",
    "languages": "Works in 11 languages: hi, en, bn, ta, te, gu, kn, ml, mr, pa, od.",
    "voices_whisper": "Some voices whisper clearly and others only speak more softly. Start with the soft and whisper-like voices.",
}

# The docs' "soft and whisper-like" voices. One short sentence each, so a fade can't hide the whisper.
WHISPER_VOICES = ["simran_hi_latenight", "ratan_hi_latenight_warm", "chandrika_en_stories", "ratan_hi_latenight",
                  "roopa_hi_narration", "sanchita_enhi_companion", "neha_en_latenight"]
WHISPER_LINES = {
    "en": "Don't make a sound, the guard is right outside the door.",
    "hi": "आवाज़ मत करना, पहरेदार दरवाज़े के ठीक बाहर है।",
}

# Emotion lines: words that fit the feeling, as the docs advise.
EMOTION_LINES = {
    "en": {
        "happy": "You came back! I knew you would. This is the best news all year!",
        "sad": "I waited all evening. You never called. I guess that's goodbye, then.",
        "angry": "You promised me! Three times you promised, and you lied every time!",
        "fear": "The door... it's open. I locked it! Someone is inside the house.",
        "confused": "Wait, what? You said Tuesday... or was it Thursday? I don't understand.",
        "lust": "Come closer. I have missed you so much tonight.",
        "whisper": "Shh. Don't wake the baby. Just put the bag down very slowly.",
        "shout": "Watch out! The bus is coming! Get off the road, now!",
    },
    "hi": {
        "happy": "तुम वापस आ गए! मुझे पता था तुम आओगे। यह साल की सबसे अच्छी खबर है!",
        "sad": "मैं पूरी शाम इंतज़ार करती रही। तुमने फ़ोन ही नहीं किया। शायद यही अलविदा है।",
        "angry": "तुमने वादा किया था! तीन बार वादा किया, और हर बार झूठ बोला!",
        "fear": "दरवाज़ा... खुला है। मैंने तो ताला लगाया था! घर में कोई है।",
        "confused": "रुको, क्या? तुमने मंगलवार कहा था... या गुरुवार? मुझे समझ नहीं आ रहा।",
        "lust": "पास आओ। आज रात मुझे तुम्हारी बहुत याद आई।",
        "whisper": "श्श। बच्चे को मत जगाओ। बैग धीरे से नीचे रख दो।",
        "shout": "बचो! बस आ रही है! सड़क से हटो, अभी!",
    },
}

SOUND_LINES = {
    "en": {
        "LAUGH": "Oh, you really did that? [LAUGH] That's amazing.",
        "CRY": "I tried so hard, and I still lost it all. [CRY] I'm sorry.",
        "SIGH": "Another meeting at eight tonight. [SIGH] Fine, I'll be there.",
        "COUGH": "Sorry, it's this cold. [COUGH] Where was I? Yes, the report.",
    },
    "hi": {
        "LAUGH": "अरे, तुमने सच में ऐसा किया? [LAUGH] कमाल है।",
        "CRY": "मैंने बहुत कोशिश की, फिर भी सब खो दिया। [CRY] माफ़ करना।",
        "SIGH": "आज रात आठ बजे फिर मीटिंग है। [SIGH] ठीक है, आ जाऊँगी।",
        "COUGH": "माफ़ करना, सर्दी लगी है। [COUGH] हाँ, तो मैं रिपोर्ट की बात कर रही थी।",
    },
}

# Things the docs say NOT to do. We expect these words to be read aloud.
BAD_TAG_LINES = [
    ("yawn", "[YAWN] It is very late and I should go to bed."),
    ("closed_sound", "That was so funny [LAUGH][/LAUGH] honestly."),
    ("ssml", "<speak>Please hold the line.</speak>"),
    ("paren", "(whispering) Please hold the line."),
    ("unknown_emotion", "<excited>We won the match today!"),
]

# One long request with a single whisper tag vs the same sentences sent one by one.
FADE_SENTENCES = {
    "en": [
        "Shh, listen carefully.",
        "The guard changes at midnight.",
        "When the light goes out, you walk to the gate.",
        "Do not run, and do not look back.",
    ],
    "hi": [
        "श्श, ध्यान से सुनो।",
        "पहरेदार आधी रात को बदलता है।",
        "जब बत्ती बुझे, तुम गेट तक चलना।",
        "भागना मत, और पीछे मत देखना।",
    ],
}

NUMBER_LINES = [
    ("date_words", "en", "Your appointment is on 3 November at 4 pm."),
    ("date_slash", "en", "Your appointment is on 3/11 at 4 pm."),
    ("date_words", "hi", "आपकी अपॉइंटमेंट 3 नवंबर को शाम 4 बजे है।"),
    ("date_slash", "hi", "आपकी अपॉइंटमेंट 3/11 को शाम 4 बजे है।"),
]

# Language coverage. The English source is translated with Sarvam Translate
# by build_cases.py, so the native text comes from Sarvam, not from us.
LANG_SOURCE = {
    "neutral": "The train to the city leaves at nine in the morning, so please be at the station early.",
    "happy": "We did it! Our team won the final, and everyone is dancing in the street!",
}
LANGUAGES = {
    # code: (bcp47, voice)  voices from the docs; Odia, Malayalam and Gujarati
    # have no listed voice, and the docs say any Pro voice works with language_code.
    "hi": ("hi-IN", HI),
    "en": ("en-IN", EN),
    "bn": ("bn-IN", "bimal_bn_suspense"),
    "ta": ("ta-IN", "gokul_ta_narration"),
    "te": ("te-IN", "kavitha_te_narration"),
    "gu": ("gu-IN", HI),
    "kn": ("kn-IN", "suchitra_kn_narration"),
    "ml": ("ml-IN", HI),
    "mr": ("mr-IN", "mrunal_mr_narration"),
    "pa": ("pa-IN", "harpreet_pa_narration"),
    "od": ("od-IN", HI),
}


def voice_for(lang, soft=False):
    if lang == "en":
        return EN_SOFT if soft else EN
    return HI_SOFT if soft else HI


def base_cases():
    """Every case except the translated language set."""
    cases = []
    for lang, lines in EMOTION_LINES.items():
        bcp = LANGUAGES[lang][0]
        for emo, line in lines.items():
            soft = emo in ("whisper", "lust")
            v = voice_for(lang, soft)
            cases.append(dict(id=f"emo_{lang}_{emo}", group="emotion", claim="emotion_works",
                              lang=bcp, voice=v, text=f"<{emo}>{line}", spoken=line,
                              emotion=emo, baseline=f"base_emo_{lang}_{emo}"))
            cases.append(dict(id=f"base_emo_{lang}_{emo}", group="baseline", claim="emotion_works",
                              lang=bcp, voice=v, text=line, spoken=line))
    for lang, lines in SOUND_LINES.items():
        bcp = LANGUAGES[lang][0]
        for snd, line in lines.items():
            spoken = " ".join(line.replace(f"[{snd}]", " ").split())
            cases.append(dict(id=f"snd_{lang}_{snd.lower()}", group="sound", claim="sound_placed",
                              lang=bcp, voice=voice_for(lang), text=line, spoken=spoken,
                              sound=snd, sound_after=line.split(f"[{snd}]")[0].strip(),
                              baseline=f"base_snd_{lang}_{snd.lower()}"))
            cases.append(dict(id=f"base_snd_{lang}_{snd.lower()}", group="baseline", claim="sound_placed",
                              lang=bcp, voice=voice_for(lang), text=spoken, spoken=spoken))
    for name, line in BAD_TAG_LINES:
        cases.append(dict(id=f"bad_{name}", group="bad_tag", claim="bad_tag_spoken",
                          lang="en-IN", voice=EN, text=line, spoken=line))
    for lang, sents in FADE_SENTENCES.items():
        bcp = LANGUAGES[lang][0]
        cases.append(dict(id=f"fade_{lang}_one_request", group="fade", claim="fade",
                          lang=bcp, voice=voice_for(lang, True), text="<whisper>" + " ".join(sents),
                          spoken=" ".join(sents), sentences=sents, emotion="whisper"))
        for i, s in enumerate(sents):
            cases.append(dict(id=f"fade_{lang}_split_{i}", group="fade_split", claim="fade",
                              lang=bcp, voice=voice_for(lang, True), text=f"<whisper>{s}", spoken=s,
                              emotion="whisper", part_of=f"fade_{lang}_one_request", index=i))
    for voice in WHISPER_VOICES:
        for lang, line in WHISPER_LINES.items():
            bcp = LANGUAGES[lang][0]
            cases.append(dict(id=f"sweep_{voice}_{lang}", group="voice_sweep", claim="voices_whisper",
                              lang=bcp, voice=voice, text=f"<whisper>{line}", spoken=line, emotion="whisper",
                              baseline=f"base_sweep_{voice}_{lang}"))
            cases.append(dict(id=f"base_sweep_{voice}_{lang}", group="baseline", claim="voices_whisper",
                              lang=bcp, voice=voice, text=line, spoken=line))
    for name, lang, line in NUMBER_LINES:
        bcp = LANGUAGES[lang][0]
        cases.append(dict(id=f"num_{lang}_{name}", group="numbers", claim="numbers",
                          lang=bcp, voice=voice_for(lang), text=line, spoken=line))
    return cases

// TagCheck script checker: the browser twin of harness/lint.py.
// tests/test_lint.py runs both on the same scripts and checks they agree.
(function (root) {
  const EMOTIONS = ["angry", "confused", "fear", "happy", "lust", "sad", "shout", "whisper"];
  const SOUNDS = ["COUGH", "CRY", "LAUGH", "SIGH"];
  const SSML = ["speak", "break", "prosody", "emphasis", "voice", "say", "sub", "phoneme", "p", "s"];
  const MAX_CHARS = 500;
  const STAGE_WORDS = new Set([...EMOTIONS, ...SOUNDS.map(s => s.toLowerCase()),
    "whispering", "shouting", "laughing", "crying", "sighing", "coughing", "softly", "angrily", "sadly", "excited"]);
  const EVIDENCE = {
    unknown_tag: "TagCheck: [YAWN] was spoken as \"Yawn\"; <excited> was quietly turned into <happy>, with only a warning.",
    closed_sound: "TagCheck: '[LAUGH][/LAUGH]' came back with '[/LAUGH]' heard as \"By LA\".",
    ssml: "TagCheck: '<speak>...</speak>' was read out as \"less than, speak, greater than...\".",
    stage_direction: "TagCheck: '(whispering)' was read aloud as a word.",
    slash_date: "TagCheck: '3/11' was heard as \"three by eleven\" in English and in Hindi. Write '3 November'.",
    whisper_fade: "TagCheck: <whisper> passed in 35 of 42 one-sentence takes but only 1 of 6 three-sentence takes.",
    emotion_fade: "TagCheck: in one long request, the last sentence drifted back toward the normal voice.",
    too_long: "The docs cap one request at 500 characters.",
    sound_case: "TagCheck only tested sound tags in capitals, as the docs write them.",
  };
  const TAG = () => /<(\/?)([A-Za-z][\w-]*)[^>]*>|\[(\/?)([A-Za-z]+)\]/g;
  const SENT_END = /[.!?\u0964]+(?=\s|$)/g;

  function f(rule, level, start, end, text, message) {
    return { rule, level, start, end, text, message, evidence: EVIDENCE[rule] };
  }

  function sentences(text) {
    const bare = text.replace(TAG(), " ").trim();
    if (!bare) return 0;
    const n = (bare.match(SENT_END) || []).length;
    const parts = bare.split(SENT_END);
    const tail = parts[parts.length - 1].trim();
    return n + (tail && /[\p{L}\p{N}_]/u.test(tail) ? 1 : 0);
  }

  function lint(text) {
    const out = [];
    const len = [...text].length;
    if (len > MAX_CHARS) out.push(f("too_long", "error", MAX_CHARS, len, "",
      `${len} characters; split it into requests of at most ${MAX_CHARS}.`));
    const emo = [];
    for (const m of text.matchAll(TAG())) {
      const s = m.index, e = s + m[0].length, raw = m[0];
      if (m[2] !== undefined) {
        const low = m[2].toLowerCase();
        if (SSML.includes(low)) out.push(f("ssml", "error", s, e, raw, `${raw} is SSML; remove it.`));
        else if (!EMOTIONS.includes(low)) out.push(f("unknown_tag", "error", s, e, raw,
          `${raw} is not one of the 8 emotion tags: ${EMOTIONS.join(", ")}.`));
        else if (m[1]) out.push(f("unknown_tag", "error", s, e, raw,
          `${raw}: emotion tags are not closed; the next emotion tag replaces it.`));
        else emo.push([s, e, low]);
      } else {
        const name = m[4];
        if (m[3]) out.push(f("closed_sound", "error", s, e, raw, `${raw}: sound tags are single, never closed.`));
        else if (!SOUNDS.includes(name.toUpperCase())) out.push(f("unknown_tag", "error", s, e, raw,
          `${raw} is not one of the 4 sound tags: ${SOUNDS.join(", ")}.`));
        else if (name !== name.toUpperCase()) out.push(f("sound_case", "warning", s, e, raw,
          `Write it as [${name.toUpperCase()}].`));
      }
    }
    for (const m of text.matchAll(/\(([A-Za-z]+)\)/g)) {
      if (STAGE_WORDS.has(m[1].toLowerCase())) out.push(f("stage_direction", "error", m.index,
        m.index + m[0].length, m[0], `${m[0]} will be spoken. Use an emotion tag instead.`));
    }
    for (const m of text.matchAll(/(?<![\d/])\d{1,2}\/\d{1,2}(?:\/\d{2,4})?(?![\d/])/g)) {
      out.push(f("slash_date", "warning", m.index, m.index + m[0].length, m[0],
        `'${m[0]}' may be read as a fraction ("by"). Write the date in words.`));
    }
    emo.forEach(([s, e, name], i) => {
      const stop = i + 1 < emo.length ? emo[i + 1][0] : text.length;
      const n = sentences(text.slice(e, stop));
      if (n > 1) out.push(f(name === "whisper" ? "whisper_fade" : "emotion_fade", "warning", s, e,
        text.slice(s, e), `<${name}> covers ${n} sentences and may fade after the first. ` +
        "Send each sentence as its own request, or repeat the tag."));
    });
    out.sort((a, b) => a.start - b.start || (a.rule < b.rule ? -1 : a.rule > b.rule ? 1 : 0));
    return out;
  }

  root.TagCheckLint = { lint };
  if (typeof module !== "undefined") module.exports = { lint };
})(typeof window !== "undefined" ? window : globalThis);

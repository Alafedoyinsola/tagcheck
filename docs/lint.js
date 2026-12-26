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
    whisper_fade: "TagCheck: a long whisper request faded after its first sentence in both languages tested; one-sentence whispers passed 41 of 42 takes.",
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
        "Send each sentence as its own request."));
    });
    out.sort((a, b) => a.start - b.start || (a.rule < b.rule ? -1 : a.rule > b.rule ? 1 : 0));
    return out;
  }

  // ---- fixer: the browser twin of harness/fix.py ----
  const EMOTION_ALIASES = {
    excited: "happy", joyful: "happy", cheerful: "happy", glad: "happy", joy: "happy",
    scared: "fear", afraid: "fear", nervous: "fear", terrified: "fear", fearful: "fear",
    furious: "angry", mad: "angry", annoyed: "angry", anger: "angry",
    unhappy: "sad", sorrow: "sad", sadness: "sad",
    puzzled: "confused", unsure: "confused",
    yell: "shout", yelling: "shout", scream: "shout", screaming: "shout", shouting: "shout",
    whispering: "whisper", soft: "whisper", softly: "whisper", quiet: "whisper",
    seductive: "lust", flirty: "lust",
    angrily: "angry", sadly: "sad", happily: "happy",
  };
  const SOUND_ALIASES = {
    CHUCKLE: "LAUGH", GIGGLE: "LAUGH", LAUGHS: "LAUGH", LAUGHING: "LAUGH", LAUGHTER: "LAUGH",
    SOB: "CRY", SOBS: "CRY", CRYING: "CRY", WEEP: "CRY",
    SIGHS: "SIGH", SIGHING: "SIGH", COUGHS: "COUGH", COUGHING: "COUGH",
  };
  const MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August",
    "September", "October", "November", "December"];
  const MONTHS_HI = ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त",
    "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"];
  const DEVANAGARI = /[\u0900-\u097F]/;
  const OTHER_SCRIPT = /[^\x00-\u024F\u0900-\u097F\u2000-\u206F\s]/u;
  const clen = s => [...s].length;

  function tagFor(word) {
    const low = word.toLowerCase(), up = word.toUpperCase();
    if (EMOTIONS.includes(low)) return `<${low}>`;
    if (SOUNDS.includes(up)) return `[${up}]`;
    if (Object.prototype.hasOwnProperty.call(EMOTION_ALIASES, low)) return `<${EMOTION_ALIASES[low]}>`;
    if (Object.prototype.hasOwnProperty.call(SOUND_ALIASES, up)) return `[${SOUND_ALIASES[up]}]`;
    return "";
  }

  function clean(text) {
    const changes = [];
    const note = (rule, before, after) => changes.push({ rule, before, after });
    text = text.replace(TAG(), (raw, c1, n1, c3, n4) => {
      if (n1 !== undefined) {
        const low = n1.toLowerCase();
        if (SSML.includes(low)) { note("ssml", raw, ""); return " "; }
        if (c1) { note("unknown_tag", raw, ""); return " "; }
        if (EMOTIONS.includes(low)) return `<${low}>`;
        const nw = tagFor(n1); note("unknown_tag", raw, nw); return nw ? ` ${nw} ` : " ";
      }
      if (c3) { note("closed_sound", raw, ""); return " "; }
      if (SOUNDS.includes(n4.toUpperCase())) {
        if (n4 !== n4.toUpperCase()) note("sound_case", raw, `[${n4.toUpperCase()}]`);
        return `[${n4.toUpperCase()}]`;
      }
      const nw = tagFor(n4); note("unknown_tag", raw, nw); return nw ? ` ${nw} ` : " ";
    });
    text = text.replace(/\(([A-Za-z]+)\)/g, (raw, w) => {
      if (!STAGE_WORDS.has(w.toLowerCase())) return raw;
      const nw = tagFor(w); note("stage_direction", raw, nw); return nw ? ` ${nw} ` : " ";
    });
    const original = text;
    text = text.replace(/(?<![\d/])(\d{1,2})\/(\d{1,2})(?:\/(\d{4}|\d{2}))?(?![\d/])/g, (raw, d, mo, y) => {
      d = +d; mo = +mo;
      if (!(d >= 1 && d <= 31 && mo >= 1 && mo <= 12)) return raw;
      let out;
      if (DEVANAGARI.test(original)) out = `${d} ${MONTHS_HI[mo - 1]}`;
      else if (OTHER_SCRIPT.test(original)) return raw;
      else out = `${d} ${MONTHS_EN[mo - 1]}`;
      if (y) out += " " + (y.length === 4 ? y : "20" + y);
      note("slash_date", raw, out); return out;
    });
    text = text.replace(/[ \t]+/g, " ").replace(/ +([.,!?\u0964])/g, "$1");
    return [text.trim(), changes];
  }

  function splitSentences(text) {
    const parts = []; let start = 0;
    for (const m of text.matchAll(SENT_END)) {
      parts.push(text.slice(start, m.index + m[0].length).trim());
      start = m.index + m[0].length;
    }
    const tail = text.slice(start).trim();
    if (tail) parts.push(tail);
    return parts.filter(Boolean);
  }

  const LONE_SOUND = /^(?:\s*\[[A-Z]+\])+[\s.,!?\u0964]*$/;

  function attachSounds(sents) {
    const out = [];
    for (const s of sents) {
      if (out.length && LONE_SOUND.test(s)) out[out.length - 1] += " " + s.match(/\[[A-Z]+\]/g).join(" ");
      else out.push(s);
    }
    return out;
  }

  function cap(chunk, limit = MAX_CHARS) {
    if (clen(chunk) <= limit) return [chunk];
    const out = []; let cur = "";
    for (const piece of chunk.split(/\s+/)) {
      if (cur && clen(cur) + 1 + clen(piece) > limit) { out.push(cur); cur = piece; }
      else cur = `${cur} ${piece}`.trim();
    }
    if (cur) out.push(cur);
    return out;
  }

  function splitRequests(text) {
    const segs = []; let last = 0, tag = null;
    const re = new RegExp("<(" + [...EMOTIONS].sort().join("|") + ")>", "g");
    for (const m of text.matchAll(re)) {
      segs.push([tag, text.slice(last, m.index)]);
      tag = m[1]; last = m.index + m[0].length;
    }
    segs.push([tag, text.slice(last)]);
    const reqs = [];
    for (const [t, body] of segs) {
      const sents = attachSounds(splitSentences(body));
      if (!sents.length) continue;
      if (t) {
        const prefix = `<${t}> `;
        for (const s of sents) for (const c of cap(s, MAX_CHARS - clen(prefix))) reqs.push(prefix + c);
      } else {
        let cur = "";
        for (const s of sents) for (const c of cap(s)) {
          if (cur && clen(cur) + 1 + clen(c) > MAX_CHARS) { reqs.push(cur); cur = c; }
          else cur = `${cur} ${c}`.trim();
        }
        if (cur) reqs.push(cur);
      }
    }
    return reqs;
  }

  const WHISPER_ADVICE = "Whispers need a soft voice. In TagCheck's voice sweep, roopa_hi_narration whispered in 6 of 6 takes " +
    "(English and Hindi); of the English-only voices, chandrika_en_stories was strongest. " +
    "Default companion voices are less consistent.";

  function fix(text) {
    const [fixed, changes] = clean(text);
    const requests = splitRequests(fixed);
    const advice = requests.some(r => r.startsWith("<whisper>")) ? [WHISPER_ADVICE] : [];
    return { fixed, requests, changes, remaining: requests.flatMap(lint), advice };
  }

  root.TagCheckLint = { lint, fix };
  if (typeof module !== "undefined") module.exports = { lint, fix };
})(typeof window !== "undefined" ? window : globalThis);

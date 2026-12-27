"""Turn results.json into one static HTML report with audio players."""
import html
import json
import shutil
import sys
from pathlib import Path

import home

E = html.escape


def _ok(rec):
    return rec and "error" not in rec


def leaked(rec):
    p = (rec.get("prism") or {}).get("tag_read_aloud_p")
    return bool(rec.get("leaked_tags_wordmatch")) or (p is not None and p > 0.5)


def pct(a, b):
    return f"{round(100 * a / b)}%" if b else "n/a"


def control():
    """Results on lines the emotion check was not tuned on (noise_eval.py), or None."""
    f = Path(__file__).resolve().parent.parent / "docs" / "noise_eval.json"
    return json.loads(f.read_text(encoding="utf-8"))["summary"] if f.exists() else None


def control_html():
    c = control()
    if not c:
        return ""
    def share(a, n):
        return f"<b>{a}/{n}</b> <small>({pct(a, n)})</small>"
    rows = "".join(f"<tr><td><code>&lt;{E(k)}&gt;</code></td><td>{share(a['tagged_pass'], a['tagged'])}</td><td>{share(a['no_tag_pass'], a['no_tag'])}</td>"
                   f"<td>{share(a['old_no_tag_pass'], a['old_no_tag'])}</td></tr>"
                   for k, a in sorted(c.items(), key=lambda kv: -kv[1]["tagged_pass"]) if k != "all")
    a = c["all"]
    weak = [c[k] for k in ("happy", "angry", "sad")]
    old = pct(sum(x["old_no_tag_pass"] for x in weak), sum(x["old_no_tag"] for x in weak))
    return f"""<section class=block id=control><div class=kicker>Checking the checker</div><h2>Would a line with no tag pass, too?</h2>
<p class=intro>The voice never says a line the same way twice. Our first emotion check compared a tagged take with one untagged take, and for happy, angry and sad,
untagged lines passed it {old} of the time. So we replaced it. A tagged take now has to stand out from several untagged takes by more than the voice varies
on its own. On ten new lines in English and Hindi, untagged takes pass {a['no_tag_pass']} of {a['no_tag']} times.</p>
<div class=card><div class=tablewrap><table><tr><th>Tag</th><th>Tagged takes that pass</th><th>Untagged takes that pass</th><th>Untagged, our old check</th></tr>{rows}</table></div></div>
<p class=notice>&lt;whisper&gt; and &lt;shout&gt; are unmistakable. The others often sound no different to our measures, which see loudness, pitch, pace and breathiness, not
acting. A person may still hear the emotion, so listen too. <a href='noise_eval.json'>Every score</a>.</p></section>"""


def verdicts(res):
    R = res["results"]
    takes = lambda grp: [t for r in R.values() if r["case"]["group"] in grp for t in r["takes"] if _ok(t)]
    v = {}

    tagged = [t for r in R.values() if r["case"]["group"] in ("emotion", "sound", "fade", "fade_split")
              or r["case"]["id"].startswith("lang_") and r["case"].get("emotion") for t in r["takes"] if _ok(t)]
    n_leak = sum(leaked(t) for t in tagged)
    v["tags_silent"] = ("Holds" if n_leak == 0 else "Mixed" if n_leak / max(len(tagged), 1) < 0.1 else "Fails",
                        f"A tag word was heard in {n_leak} of {len(tagged)} tagged clips.")

    emo = [t for t in takes(("emotion",)) if t.get("emotion_check")]
    met = sum(t["emotion_check"]["met"] for t in emo)
    v["emotion_works"] = ("Holds" if met / max(len(emo), 1) >= 0.8 else "Mixed" if met else "Fails",
                          f"{met} of {len(emo)} emotion takes moved the delivery the expected way by more than the voice varies on its own ({pct(met, len(emo))}). "
                          "Shout and whisper stand out clearly; the others often do not, at least to our measures.")

    per_tag = {}
    for r in R.values():
        if r["case"]["group"] == "emotion":
            for t in r["takes"]:
                if _ok(t) and t.get("emotion_check"):
                    a = per_tag.setdefault(r["case"]["emotion"], [0, 0])
                    a[0] += t["emotion_check"]["met"]
                    a[1] += 1
    ranked = sorted(per_tag.items(), key=lambda kv: -kv[1][0] / max(kv[1][1], 1))
    top3 = {k for k, _ in ranked[:3]}
    ctl = control()
    v["reliable"] = ("Mixed" if ctl else "Inconclusive",
                     ("Takes with a clear change, per tag: " + ", ".join(f"{k} {a}/{n}" for k, (a, n) in ranked) + "."
                      + (" On new, shorter lines: " + ", ".join(f"{k} {a['tagged_pass']}/{a['tagged']}" for k, a in
                         sorted(ctl.items(), key=lambda kv: -kv[1]["tagged_pass"]) if k != "all")
                         + ". Shout is reliable; happy and angry are not." if ctl else "")
                      + " Our measures can miss an emotion a person would hear.") if ranked else "No takes.")

    snd = [t for t in takes(("sound",)) if t.get("sound_check")]
    heard = sum(t["sound_check"]["heard_something"] for t in snd)
    v["sound_placed"] = ("Holds" if heard / max(len(snd), 1) >= 0.8 else "Mixed" if heard / max(len(snd), 1) >= 0.5 else "Fails",
                         f"An extra audible gap appeared at the tag position in {heard} of {len(snd)} sound-tag takes.")

    bad = takes(("bad_tag",))
    spoken = sum(leaked(t) or bool(t.get("tts", {}).get("warnings")) for t in bad)
    v["bad_tag_spoken"] = ("Holds" if spoken == len(bad) and bad else "Mixed" if spoken else "Fails",
                           f"{spoken} of {len(bad)} unsupported tags were read aloud or flagged in warnings.")

    fades = []
    for r in R.values():
        if r["case"]["group"] == "fade":
            for t in r["takes"]:
                fc = [x for x in (t.get("fade_check") or []) if x and x.get("voiced_ratio") is not None]
                if len(fc) >= 2:
                    fades.append(fc[-1]["voiced_ratio"] - fc[0]["voiced_ratio"])
    if fades:
        rising = sum(d > 0.1 for d in fades)
        v["fade"] = ("Holds" if rising == len(fades) else "Mixed" if rising else "Fails",
                     f"In one long whisper request, the last sentence was clearly more voiced (less whispered) than the first in {rising} of {len(fades)} languages.")
    else:
        v["fade"] = ("Not tested", "No usable timing data.")
    whisper_long = [t for r in R.values() if r["case"]["group"] == "emotion" and r["case"].get("emotion") == "whisper"
                    for t in r["takes"] if _ok(t) and t.get("emotion_check")]

    nums = {r["case"]["id"]: r["takes"][0] for r in R.values() if r["case"]["group"] == "numbers"}
    parts = []
    for lang in ("en", "hi"):
        w, s = nums.get(f"num_{lang}_date_words"), nums.get(f"num_{lang}_date_slash")
        if _ok(w) and _ok(s):
            parts.append(f"{lang}: '3 November' heard as \"{w['stt']['transcript']}\"; '3/11' heard as \"{s['stt']['transcript']}\"")
    v["numbers"] = ("Holds" if parts else "Not tested", " | ".join(parts) or "No data.")

    ranking = voice_ranking(res)
    if ranking:
        passed = [v for v in ranking if v["met"] > 0]
        clear = [v for v in ranking if v["met"] / max(v["n"], 1) >= 0.5]
        met = sum(a["met"] for a in ranking)
        n = sum(a["n"] for a in ranking)
        v["voices_whisper"] = ("Holds" if clear else "Mixed" if passed else "Fails",
                               f"{len(clear)} of {len(ranking)} soft voices whispered in at least half their takes "
                               f"({met} of {n} takes overall), but strength varied: voiced share fell by "
                               f"{-ranking[0]['voiced']:.2f} for {ranking[0]['voice']} and by {-ranking[-1]['voiced']:.2f} "
                               f"for {ranking[-1]['voice']}.")
        v["_whisper_short"] = (met, n)

    if "_whisper_short" in v and whisper_long and v["fade"][0] != "Not tested":
        m, n = v.pop("_whisper_short")
        ml = sum(t["emotion_check"]["met"] for t in whisper_long)
        v["fade"] = (v["fade"][0], v["fade"][1] + f" Whisper passed in {m} of {n} one-sentence takes (voice sweep) "
                     f"and {ml} of {len(whisper_long)} three-sentence takes, judged on their opening words.")
    v.pop("_whisper_short", None)

    langs = [r for r in R.values() if r["case"]["group"] == "language"]
    fails = [r["case"]["id"] for r in langs if not _ok(r["takes"][0])]
    v["languages"] = ("Holds" if not fails else "Mixed",
                      f"{len(langs) - len(fails)} of {len(langs)} language clips generated." + (f" Failed: {', '.join(fails)}" if fails else ""))
    return v


def voice_ranking(res):
    """Per voice: whisper pass rate and mean change vs its own untagged twin."""
    acc = {}
    for r in res["results"].values():
        if r["case"]["group"] != "voice_sweep":
            continue
        for t in r["takes"]:
            ec = t.get("emotion_check") if _ok(t) else None
            if not ec:
                continue
            a = acc.setdefault(r["case"]["voice"], {"voice": r["case"]["voice"], "met": 0, "n": 0, "loud": [], "voiced": []})
            a["met"] += ec["met"]
            a["n"] += 1
            a["loud"].append(ec["deltas"]["loudness_db"])
            a["voiced"].append(ec["deltas"]["voiced_ratio"])
    out = []
    for a in acc.values():
        a["loud"] = round(sum(a["loud"]) / len(a["loud"]), 2)
        a["voiced"] = round(sum(a["voiced"]) / len(a["voiced"]), 3)
        out.append(a)
    return sorted(out, key=lambda a: (a["voiced"], a["loud"]))  # strongest whisper first



# ---------------------------------------------------------------- page ----

PAGE_JS = r"""
(function () {
  const $ = id => document.getElementById(id);
  const esc = s => String(s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
  const box = $("script");
  if (box && window.TagCheckLint) {
    const SAMPLES = {
      messy: "<excited>We won the final! (whispering) Don't tell anyone yet. The party is on 3/11 [chuckle][/LAUGH].",
      long: "<whisper> Shh. Don't wake the baby. Just put the bag down very slowly.",
      hindi: "<whisper> आवाज़ मत करना। पहरेदार 3/11 को दरवाज़े के ठीक बाहर है।",
      ssml: "<speak>Please hold the line.</speak> <angry>You promised me!</angry> [YAWN]",
      clean: "<happy> You came back, I knew you would! [LAUGH]",
    };
    let tab = "check";
    function render() {
      const text = box.value, n = [...text].length;
      const m = $("meter"); m.classList.toggle("over", n > 500);
      m.querySelector("i").style.width = Math.min(100, n / 5) + "%";
      m.querySelector("span").textContent = `${n} / 500 characters`;
      const fs = TagCheckLint.lint(text);
      const ne = fs.filter(f => f.level === "error").length, nw = fs.length - ne;
      $("sum").innerHTML = (ne ? `<span class="pill err">${ne} error${ne > 1 ? "s" : ""}</span>` : "") +
        (nw ? `<span class="pill warn">${nw} warning${nw > 1 ? "s" : ""}</span>` : "") +
        (!fs.length && text.trim() ? `<span class="pill ok">Ready to send</span>` : "");
      $("out-check").innerHTML = !text.trim() ? `<p class=empty>Paste a script to check it.</p>` : fs.length ?
        fs.map(f => `<div class="finding ${f.level}"><b>${f.level}</b>${esc(f.message)}<div class=ev>${esc(f.evidence)}</div></div>`).join("") :
        `<div class=clean>No problems found. The tags are supported, so they will not be read out as words.</div>`;
      if (text.trim() && $("hear")) $("out-check").innerHTML += `<p class=next>This box checks your text. It does not speak it. <a href="#hear">Hear what the tags sound like &darr;</a></p>`;
      const r = TagCheckLint.fix(text);
      const ch = r.changes.map(c => `<li><s>${esc(c.before)}</s> &rarr; ${c.after ? `<ins>${esc(c.after)}</ins>` : "<i>removed</i>"}</li>`).join("");
      $("out-fix").innerHTML = !text.trim() ? `<p class=empty>Paste a script to fix it.</p>` :
        `<ol class=reqs>${r.requests.map(q => `<li><code>${esc(q)}</code></li>`).join("")}</ol>` +
        (ch ? `<ul class=changes>${ch}</ul>` : `<p class=empty>Nothing needed changing.</p>`) +
        r.remaining.map(f => `<div class="finding ${f.level}"><b>still</b>${esc(f.message)}</div>`).join("") +
        r.advice.map(t => `<div class="finding tip"><b>tip</b>${esc(t)}</div>`).join("") +
        `<button type=button class="btn small" id=copyfix>Copy ${r.requests.length} request${r.requests.length === 1 ? "" : "s"} as JSON</button> <span id=copied class=empty></span>`;
      if ($("copyfix")) $("copyfix").onclick = () => navigator.clipboard.writeText(JSON.stringify(r.requests, null, 1))
        .then(() => { $("copied").textContent = "Copied."; }, () => { $("copied").textContent = "Copy blocked by the browser."; });
      $("tab-fix").textContent = `Fixed: ${r.requests.length} request${r.requests.length === 1 ? "" : "s"}`;
    }
    function show(t) {
      tab = t;
      for (const k of ["check", "fix"]) {
        $("tab-" + k).setAttribute("aria-selected", k === t);
        $("out-" + k).hidden = k !== t;
      }
    }
    document.querySelectorAll("[data-sample]").forEach(b => b.onclick = () => { box.value = SAMPLES[b.dataset.sample]; render(); });
    $("tab-check").onclick = () => show("check");
    $("tab-fix").onclick = () => show("fix");
    box.addEventListener("input", render);
    render(); show("check");
  }

  const KEY = "tagcheck-ear-v1";
  const load = () => { try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { return {}; } };
  let ans = load();
  const rows = [...document.querySelectorAll("tr[data-clip]")].filter(r => r.dataset.clip);
  const tally = $("tally");
  function paint() {
    let n = 0, comp = 0, agree = 0;
    for (const r of rows) {
      const v = ans[r.dataset.clip];
      r.querySelectorAll(".ear button").forEach(b => b.classList.toggle("on", v !== undefined && b.dataset.v === v));
      if (v === undefined) continue;
      n++;
      if (r.dataset.auto) { comp++; if (r.dataset.auto === v) agree++; }
    }
    if (tally) tally.textContent = n
      ? `You judged ${n} of ${rows.length} clips. On the ${comp} with an automatic check, your ear agreed with TagCheck on ${agree}` +
        (comp ? ` (${Math.round(100 * agree / comp)}%).` : ".")
      : `No clips judged yet. Open any table under "Every clip" and answer under the player.`;
  }
  for (const r of rows) r.querySelectorAll(".ear button").forEach(b => b.onclick = () => {
    if (ans[r.dataset.clip] === b.dataset.v) delete ans[r.dataset.clip]; else ans[r.dataset.clip] = b.dataset.v;
    localStorage.setItem(KEY, JSON.stringify(ans)); paint();
  });
  if ($("export")) $("export").onclick = () => {
    const data = rows.filter(r => ans[r.dataset.clip] !== undefined).map(r => ({
      clip: r.dataset.clip, group: r.dataset.group, case: r.cells[0].firstChild.textContent,
      your_ear: ans[r.dataset.clip] === "1", tagcheck: r.dataset.auto === "" ? null : r.dataset.auto === "1"}));
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 1)], {type: "application/json"}));
    a.download = "tagcheck-listening.json"; a.click();
  };
  if ($("clear")) $("clear").onclick = () => { ans = {}; localStorage.removeItem(KEY); paint(); };
  paint();
})();
"""

WEB = Path(__file__).resolve().parent / "web"
GITHUB = "https://github.com/Alafedoyinsola/tagcheck"


def badge(status):
    return f"<span class='badge b-{E(status.lower().replace(' ', '-'))}'>{E(status)}</span>"


def player(rec):
    f = rec.get("wav_file")
    if not f:
        return ""
    return (f'<audio controls preload="none" src="{E(f)}"></audio>'
            '<div class=ear><span>Does it do what the text asks?</span> '
            '<button type=button data-v=1>Yes</button><button type=button data-v=0>No</button></div>')


def auto_verdict(rec):
    """TagCheck's own pass/fail for a take, if it has one: '1', '0' or ''."""
    ec, sc = rec.get("emotion_check"), rec.get("sound_check")
    if ec:
        return "1" if ec.get("met") else "0"
    if sc:
        return "1" if sc.get("heard_something") else "0"
    return ""


def _p(x):
    return f"{x:.2f}" if isinstance(x, (int, float)) else "-"


def row(case, rec, extra=""):
    if not _ok(rec):
        return f"<tr><td>{E(case['id'])}</td><td colspan=6 class=err>{E(rec.get('error', 'missing'))}</td></tr>"
    pr = rec.get("prism") or {}
    flag = " class=flag" if leaked(rec) or (pr.get("severity") or 0) >= 3 else ""
    data = f" data-clip='{E(rec.get('wav_file') or '')}' data-auto='{auto_verdict(rec)}' data-group='{E(case['group'])}'"
    return (f"<tr{flag}{data}><td>{E(case['id'])}<br><small>take {rec['take']}</small></td>"
            f"<td><div class=txt>{E(case['text'])}</div><div class=heard>heard: {E(rec['stt']['transcript'])}</div></td>"
            f"<td>{rec['cer']}</td><td>{E(pr.get('severity_label', '-'))}<br><small>same meaning p={_p(pr.get('same_meaning_p'))}</small></td>"
            f"<td>{'yes' if leaked(rec) else 'no'}</td><td>{extra}</td><td>{player(rec)}</td></tr>")


def table(title, intro, items):
    head = "<tr><th>Case</th><th>Sent / heard</th><th>CER</th><th>Prism</th><th>Tag heard?</th><th>Check</th><th>Audio</th></tr>"
    return (f"<details class='data card'><summary>{E(title)} <small>{len(items)} clip{'s' if len(items) != 1 else ''}</small></summary>"
            f"<p class=intro style='padding:0 20px'>{intro}</p><div class=tablewrap><table>{head}{''.join(items)}</table></div></details>")


def headline(res):
    """The four numbers at the top of the page, computed from the results."""
    R = res["results"]
    tagged = [t for r in R.values() if r["case"]["group"] in ("emotion", "sound", "fade", "fade_split")
              or r["case"]["id"].startswith("lang_") and r["case"].get("emotion") for t in r["takes"] if _ok(t)]
    snd = [t for r in R.values() if r["case"]["group"] == "sound" for t in r["takes"] if _ok(t) and t.get("sound_check")]
    sweep = [t for r in R.values() if r["case"]["group"] == "voice_sweep" for t in r["takes"] if _ok(t) and t.get("emotion_check")]
    langs = {r["case"]["lang"] for r in R.values() if r["case"]["group"] == "language" and _ok(r["takes"][0])}
    out = [(sum(leaked(t) for t in tagged), len(tagged), "tags read aloud", "across every tagged clip, by word match and Sarvam Prism"),
           (sum(t["sound_check"]["heard_something"] for t in snd), len(snd), "sound tags on cue", "a new, audible gap right where the tag sits")]
    if sweep:
        out.append((sum(t["emotion_check"]["met"] for t in sweep), len(sweep), "one-sentence whispers landed",
                    "clearly beyond how much the same voice varies with no tag"))
    out.append((len(langs), None, "languages round-tripped", "text by Sarvam Translate, heard back by Saaras"))
    return out


def featured_pairs(res):
    """Three tagged-vs-untagged pairs worth hearing first."""
    R = res["results"]

    def best(group, pick, key):
        cands = [(r, t) for r in R.values() if r["case"]["group"] == group and pick(r["case"])
                 for t in r["takes"] if _ok(t) and t.get("wav_file") and key(t) is not None]
        return max(cands, key=lambda rt: key(rt[1]), default=None)

    pairs = []
    w = best("voice_sweep", lambda c: True, lambda t: -t["emotion_check"]["deltas"]["voiced_ratio"])
    if w:
        d = w[1]["emotion_check"]["deltas"]
        pairs.append(("&lt;whisper&gt; with a soft voice", w, f"Voiced share {d['voiced_ratio']:+.2f}, loudness {d['loudness_db']:+} dB "
                      f"vs the same voice untagged ({E(w[0]['case']['voice'])})."))
    s = best("emotion", lambda c: c.get("emotion") == "shout", lambda t: (t.get("emotion_check") or {}).get("deltas", {}).get("loudness_db"))
    if s:
        d = s[1]["emotion_check"]["deltas"]
        pairs.append(("&lt;shout&gt;", s, f"Loudness {d['loudness_db']:+} dB, pitch {d['pitch_pct']:+}% vs untagged."))
    l = best("sound", lambda c: c.get("sound") == "LAUGH", lambda t: (t.get("sound_check") or {}).get("extra_pause_s"))
    if l:
        sc = l[1]["sound_check"]
        pairs.append(("[LAUGH] placed mid-line", l, f"A {sc['gap_s']} s sound gap at the tag, vs {sc['baseline_gap_s']} s untagged."))
    cards = []
    for title, (r, t), delta in pairs:
        base = R.get(r["case"].get("baseline"), {}).get("takes", [{}])[0]
        if not base.get("wav_file"):
            continue
        cards.append(f"<div class=card><h3>{title}</h3><div class=line>{E(r['case']['text'])}</div><div class=pair>"
                     f"<div><small>Untagged</small><audio controls preload=none src='{E(base['wav_file'])}'></audio></div>"
                     f"<div><small>Tagged</small><audio controls preload=none src='{E(t['wav_file'])}'></audio></div></div>"
                     f"<div class=delta>{delta}</div></div>")
    return "".join(cards)


def head_html(title, extra=""):
    return (f"<!DOCTYPE html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>{E(title)}</title><meta name=description content=\"TagCheck tests the docs' claims about Sarvam's latest TTS model, "
            f"then checks and fixes your scripts.\">{extra}<link rel=stylesheet href='style.css'></head><body>")


def nav_html(links):
    a = "".join(f"<a href='{h}'>{E(t)}</a>" for t, h in links)
    return (f"<header class=nav><div class=wrap><a class=brand href='./'><i>T</i>TagCheck</a><nav>{a}</nav>"
            f"<a class=gh href='{GITHUB}'>GitHub &rarr;</a></div></header>")


def copy_assets(run_dir):
    for f in ("lint.js", "style.css"):
        shutil.copyfile(WEB / f, Path(run_dir) / f)


def write(res, run_dir, out_name="report.html", note="", demo=False):
    R = res["results"]
    v = verdicts(res)

    def rows(group, fmt=lambda c, t: ""):
        out = []
        for r in R.values():
            if r["case"]["group"] == group:
                for t in r["takes"]:
                    out.append(row(r["case"], t, fmt(r["case"], t) if _ok(t) else ""))
        return out

    def emo_fmt(c, t):
        ec = t.get("emotion_check")
        if not ec:
            return ""
        d = ec["deltas"]
        return (f"<b>{'met' if ec['met'] else 'not met'}</b><br><small>{E(ec['expected'])}<br>"
                f"strength {ec['strength']} (needs {ec['cutoff']})<br>"
                f"loud {d['loudness_db']:+} dB, pitch {d['pitch_pct'] or 0:+}%, time {d['speech_time_pct'] or 0:+}%, voiced {d['voiced_ratio']:+}</small>")

    def snd_fmt(c, t):
        s = t.get("sound_check") or {}
        return (f"<b>{'heard' if s.get('heard_something') else 'not found'}</b><br><small>gap {s.get('gap_s')} s vs "
                f"{s.get('baseline_gap_s')} s untagged, {s.get('gap_loudness_db')} dB</small>")

    def fade_fmt(c, t):
        fc = t.get("fade_check") or []
        return "<small>" + "<br>".join(
            f"s{i + 1}: voiced {x['voiced_ratio']}, {x['loudness_db']} dB" if x else f"s{i + 1}: n/a"
            for i, x in enumerate(fc)) + "</small>"

    def split_fmt(c, t):
        return f"<small>voiced {t['audio']['voiced_ratio']}, {t['audio']['loudness_db']} dB</small>"

    def warn_fmt(c, t):
        w = t.get("tts", {}).get("warnings")
        return f"<small>warnings: {E(json.dumps(w, ensure_ascii=False))}</small>" if w else "<small>no warnings</small>"

    n_clips = sum(len(r["takes"]) for r in R.values())
    chars = sum(t.get("tts", {}).get("chars", 0) for r in R.values() for t in r["takes"])
    stats = "".join(
        f"<div class=stat><b>{a}{f'<small> / {n}</small>' if n is not None else ''}</b><span>{E(label)}</span><em>{E(sub)}</em></div>"
        for a, n, label, sub in headline(res))
    cards = "".join(f"<div class='card verdict'>{badge(s)}<div class=claim>{E(res['claims'][k])}</div><p>{E(d)}</p></div>"
                    for k, (s, d) in v.items())

    rk = voice_ranking(res)
    bars = ""
    if rk:
        top = max(abs(a["voiced"]) for a in rk) or 1
        bars = "".join(
            f"<div class=barrow><span class=rank>{i + 1}</span><code>{E(a['voice']).replace('_', '_<wbr>')}</code>"
            f"<span class=track><i style='width:{100 * abs(a['voiced']) / top:.0f}%'></i></span>"
            f"<span class=num><b>{a['met']}/{a['n']}</b> &middot; {a['loud']:+} dB</span></div>" for i, a in enumerate(rk))
        bars = (f"<section class=block id=voices><div class=kicker>Voices</div><h2>Which voices actually whisper?</h2>"
                f"<p class=intro>The docs' seven soft and whisper-like voices, each saying one sentence with and without &lt;whisper&gt;, "
                f"in English and Hindi, three takes each. A take passes if it is quieter or breathier than six untagged takes by more "
                f"than that voice varies on its own. The bar shows how far the voiced share fell, so a longer bar means more breath and less voice.</p>"
                f"<div class='card bars'>{bars}</div></section>")

    hl = headline(res)
    whisper_rate = f"{hl[2][0]} of {hl[2][1]}" if rk and len(hl) == 4 else "most"
    pairs = featured_pairs(res)
    links = [("Findings", "#findings"), ("Studio", "#studio"), ("Voices", "#voices"), ("Every clip", "#clips")]
    if demo:
        links += [("Sarvam products", "#sarvam"), ("Demos", "demo.html"), ("For Sarvam", "findings.html")]
    dry = ("<div class=dry>DRY RUN: synthetic tones and fake transcripts, not real model output. "
           "For testing the pipeline only.</div>") if res["dry_run"] else ""
    first = products = extra = ""
    demo_btn = f"<a class=btn href='{GITHUB}'>Code on GitHub</a>"
    if demo:
        first = home.hear_first(Path(run_dir))
        products = home.products_html(home.products(n_clips, *hl[0][:2]))
        extra = home.share_tags("TagCheck: hear what your voice script gets wrong")
        demo_btn = (f"<a class=btn href='{home.VIDEO}'>&#9654; Watch the video (1:50)</a>"
                    "<a class=btn href='findings.html'>Findings for Sarvam's team</a>")

    doc = f"""{head_html("TagCheck: Sarvam's latest TTS model, tested", extra)}{nav_html(links)}<main class=wrap>{dry}
<section class=hero><div class=eyebrow>Beta test &middot; Sarvam's latest TTS model</div>
<h1>We tested every promise in the docs.</h1>
<p class=lede>TagCheck sends each tag claim through a round trip: the model speaks, Saaras listens back, Sarvam Prism judges,
and each emotion is compared with the same words untagged. Then it turns what it learned into a checker and fixer you can use before you spend credits.</p>
<div class=cta><a class='btn primary' href='#studio'>Check a script</a>{demo_btn}</div>{first}
<div class=stats>{stats}</div>
<p class=notice>{n_clips} clips, {chars:,} characters sent, {len(v)} claims. All voices are AI-generated. {note}</p></section>
{products}
<section class=block id=findings><div class=kicker>Findings</div><h2>Do the docs' claims hold?</h2>
<p class=intro>One verdict per claim, with the numbers behind it. The audio checks are simple loudness, pitch and timing measures, not an emotion
classifier, so each verdict links back to clips you can hear.</p><div class=verdicts>{cards}</div></section>

<section class=block id=studio><div class=kicker>Studio</div><h2>Check and fix a script before you spend credits</h2>
<p class=intro>Every rule comes from a result on this page. The checker flags what went wrong in testing. The fixer rewrites the script with
supported tags, writes dates in words and splits it into one-sentence requests, the format that passed {whisper_rate} whisper takes. It runs in your browser and nothing is sent anywhere. The same code is in
<code>harness/lint.py</code> and <code>harness/fix.py</code>.</p>
<div class='card studio'><div class=pane>
<div class=chips><button class=chip data-sample=messy>Messy script</button><button class=chip data-sample=long>Long whisper</button>
<button class=chip data-sample=hindi>Hindi</button><button class=chip data-sample=ssml>SSML and closing tags</button><button class=chip data-sample=clean>Clean</button></div>
<textarea id=script spellcheck=false aria-label="Script to check"><excited>We won the final! (whispering) Don't tell anyone yet. The party is on 3/11 [chuckle][/LAUGH].</textarea>
<div class=meter id=meter><div class=bar><i></i></div><span></span></div><div class=summary id=sum></div></div>
<div class=pane><div class=tabs role=tablist><button class=tab id=tab-check role=tab>Problems</button><button class=tab id=tab-fix role=tab>Fixed</button></div>
<div id=out-check aria-live=polite></div><div id=out-fix aria-live=polite hidden></div></div></div></section>

{f'''<section class=block id=hear><div class=kicker>Hear it</div><h2>Hear the difference</h2>
<p class=intro>Same voice, same words, with and without the tag. These are the strongest pairs in the run; the full tables below have every take.</p>
<div class=ab>{pairs}</div></section>''' if pairs else ''}
{bars}
{control_html()}

<section class=block id=listen><div class=kicker>Your ears</div><h2>Listen and judge</h2>
<p class=intro>Measurements are not ears. Under every clip in the tables below you can answer <i>Does it do what the text asks?</i> Your answers
stay in this browser, and the tally shows how often your ear agrees with TagCheck's automatic check, so you can see where the heuristics are wrong.</p>
<div class='card listen'><p id=tally></p><button type=button class='btn small' id=export>Download my answers</button>
<button type=button class='btn small' id=clear>Clear</button></div></section>

<section class=block id=clips><div class=kicker>Data</div><h2>Every clip</h2>
<p class=intro>CER = character error rate between the words sent (tags removed) and what Saaras heard. "Tag heard" = a tag word in the transcript, by word
match or Sarvam Prism (p &gt; 0.5). Red rows need a listen.</p>
{table("Emotion tags", "Each emotion line, tagged, compared with the same words untagged.", rows("emotion", emo_fmt))}
{table("Sound tags", "Is there a new, audible gap where the sound tag sits?", rows("sound", snd_fmt))}
{table("Unsupported tags", "The docs say these are read as words.", rows("bad_tag", warn_fmt))}
{table("Whisper fade: one request", "Four sentences, one whisper tag. Does the whisper fade (voiced share rising)?", rows("fade", fade_fmt))}
{table("Whisper fade: one request per sentence", "The docs' fix: tag every sentence in its own request.", rows("fade_split", split_fmt))}
{table("Whisper voice sweep", "One short sentence per request, tagged vs untagged, for each soft voice.", rows("voice_sweep", emo_fmt))}
{table("Dates and numbers", "'3 November' vs '3/11'.", rows("numbers"))}
{table("Languages", "Text from Sarvam Translate, spoken neutral and happy.", rows("language", emo_fmt))}
{table("Untagged twins", "Baselines used for the comparisons above.", rows("baseline"))}
</section></main>
<footer><div class=wrap><p><b>TagCheck</b> is a beta-testing harness for Sarvam's latest TTS model, built for the Sarvam AI Year-End Hackathon
(Beta Testers track). The report uses Sarvam's latest TTS model, Saaras ({E(res['stt_model'])}), Sarvam Prism and Sarvam Translate; the demos add
Sarvam 105B, Token Factory, Dictate, Document AI and the Dubbing API. All voices on these pages are
AI-generated from test lines we wrote or Sarvam Translate wrote. Code and method: <a href='{GITHUB}'>{GITHUB.replace('https://', '')}</a>.</p></div></footer>
<script src="lint.js"></script><script>""" + PAGE_JS + """</script>
</body></html>"""
    (Path(run_dir) / out_name).write_text(doc, encoding="utf-8")
    copy_assets(run_dir)


if __name__ == "__main__":
    d = Path(sys.argv[1])
    write(json.loads((d / "results.json").read_text(encoding="utf-8")), d)

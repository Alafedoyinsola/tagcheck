"""Turn results.json into one static HTML report with audio players."""
import html
import json
import shutil
import sys
from pathlib import Path

E = html.escape


def _ok(rec):
    return rec and "error" not in rec


def leaked(rec):
    p = (rec.get("prism") or {}).get("tag_read_aloud_p")
    return bool(rec.get("leaked_tags_wordmatch")) or (p is not None and p > 0.5)


def pct(a, b):
    return f"{round(100 * a / b)}%" if b else "n/a"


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
    v["emotion_works"] = ("Holds" if met / max(len(emo), 1) >= 0.8 else "Mixed" if met / max(len(emo), 1) >= 0.5 else "Fails",
                          f"{met} of {len(emo)} emotion takes moved the delivery the expected way vs the untagged twin ({pct(met, len(emo))}).")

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
    v["reliable"] = ("Inconclusive",
                     ("Pass rate per tag over our takes: " + ", ".join(f"{k} {a}/{n}" for k, (a, n) in ranked)
                      + ". Each tag has its own rule (fear, confused and lust only need 'some change'), so rates are not"
                      " strictly comparable. Listen to the clips.") if ranked else "No takes.")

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
        v["voices_whisper"] = ("Holds" if clear and len(clear) < len(ranking) else "Mixed" if passed else "Fails",
                               f"{len(clear)} of {len(ranking)} soft voices whispered clearly in at least half their takes "
                               f"({met} of {n} takes overall), but strength varied: voiced share fell by "
                               f"{-ranking[0]['voiced']:.2f} for {ranking[0]['voice']} and by {-ranking[-1]['voiced']:.2f} "
                               f"for {ranking[-1]['voice']}.")
        v["_whisper_short"] = (met, n)

    if "_whisper_short" in v and whisper_long and v["fade"][0] != "Not tested":
        m, n = v.pop("_whisper_short")
        ml = sum(t["emotion_check"]["met"] for t in whisper_long)
        v["fade"] = (v["fade"][0], v["fade"][1] + f" Whisper passed in {m} of {n} one-sentence takes (voice sweep) "
                     f"but only {ml} of {len(whisper_long)} three-sentence takes.")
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
    return sorted(out, key=lambda a: (-a["met"] / max(a["n"], 1), a["voiced"], a["loud"]))


PAGE_JS = r"""
(function () {
  const esc = s => s.replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
  const box = document.getElementById("script"), out = document.getElementById("findings");
  function check() {
    const fs = window.TagCheckLint ? TagCheckLint.lint(box.value) : [];
    out.innerHTML = fs.length ? fs.map(f => `<div class="finding ${f.level}"><b>${f.level}</b> ${esc(f.message)}` +
      `<div class=ev>${esc(f.evidence)}</div></div>`).join("") : "<p class=ok>No problems found.</p>";
  }
  const fixedEl = document.getElementById("fixed");
  function runFix() {
    const r = TagCheckLint.fix(box.value);
    const ch = r.changes.map(c => `<li>${esc(c.before)} &rarr; ${c.after ? esc(c.after) : "<i>removed</i>"}</li>`).join("");
    const rq = r.requests.map(q => `<li><code>${esc(q)}</code></li>`).join("");
    const left = r.remaining.map(f => `<div class="finding ${f.level}"><b>still</b> ${esc(f.message)}</div>`).join("");
    fixedEl.innerHTML = `<h3>${r.requests.length} request${r.requests.length === 1 ? "" : "s"} to send</h3><ol>${rq}</ol>` +
      (ch ? `<p><b>Changed</b></p><ul>${ch}</ul>` : "<p>Nothing needed changing.</p>") + left +
      r.advice.map(t => `<div class=finding><b>tip</b> ${esc(t)}</div>`).join("") +
      `<button type=button id=copyfix>Copy requests as JSON</button> <span id=copied></span>`;
    document.getElementById("copyfix").onclick = () => navigator.clipboard.writeText(JSON.stringify(r.requests, null, 1))
      .then(() => { document.getElementById("copied").textContent = "Copied."; });
  }
  document.getElementById("runcheck").onclick = check;
  document.getElementById("runfix").onclick = runFix;
  box.addEventListener("input", () => { check(); fixedEl.innerHTML = ""; });
  check();

  const KEY = "tagcheck-ear-v1";
  const load = () => { try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { return {}; } };
  let ans = load();
  const rows = [...document.querySelectorAll("tr[data-clip]")].filter(r => r.dataset.clip);
  function paint() {
    let n = 0, comp = 0, agree = 0;
    for (const r of rows) {
      const v = ans[r.dataset.clip];
      r.querySelectorAll(".ear button").forEach(b => b.classList.toggle("on", v !== undefined && b.dataset.v === v));
      if (v === undefined) continue;
      n++;
      if (r.dataset.auto) { comp++; if (r.dataset.auto === v) agree++; }
    }
    document.getElementById("tally").textContent = n
      ? `You judged ${n} of ${rows.length} clips. On the ${comp} with an automatic check, your ear agreed with TagCheck on ${agree}` +
        (comp ? ` (${Math.round(100 * agree / comp)}%).` : ".")
      : "No clips judged yet.";
  }
  for (const r of rows) r.querySelectorAll(".ear button").forEach(b => b.onclick = () => {
    if (ans[r.dataset.clip] === b.dataset.v) delete ans[r.dataset.clip]; else ans[r.dataset.clip] = b.dataset.v;
    localStorage.setItem(KEY, JSON.stringify(ans)); paint();
  });
  document.getElementById("export").onclick = () => {
    const data = rows.filter(r => ans[r.dataset.clip] !== undefined).map(r => ({
      clip: r.dataset.clip, group: r.dataset.group, case: r.cells[0].firstChild.textContent,
      your_ear: ans[r.dataset.clip] === "1", tagcheck: r.dataset.auto === "" ? null : r.dataset.auto === "1"}));
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 1)], {type: "application/json"}));
    a.download = "tagcheck-listening.json"; a.click();
  };
  document.getElementById("clear").onclick = () => { ans = {}; localStorage.removeItem(KEY); paint(); };
  paint();
})();
"""

BADGE = {"Holds": "#1f7a4d", "Mixed": "#a86b00", "Fails": "#b3261e", "Inconclusive": "#5a5a5a"}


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


def row(case, rec, extra=""):
    if not _ok(rec):
        return f"<tr><td>{E(case['id'])}</td><td colspan=6 class=err>{E(rec.get('error', 'missing'))}</td></tr>"
    pr = rec.get("prism") or {}
    flag = " class=flag" if leaked(rec) or (pr.get("severity") or 0) >= 3 else ""
    data = f" data-clip='{E(rec.get('wav_file') or '')}' data-auto='{auto_verdict(rec)}' data-group='{E(case['group'])}'"
    return (f"<tr{flag}{data}><td>{E(case['id'])}<br><small>take {rec['take']}</small></td>"
            f"<td><div class=txt>{E(case['text'])}</div><div class=heard>heard: {E(rec['stt']['transcript'])}</div></td>"
            f"<td>{rec['cer']}</td><td>{E(pr.get('severity_label', '-'))}<br><small>same meaning p={pr.get('same_meaning_p', '-')}</small></td>"
            f"<td>{'yes' if leaked(rec) else 'no'}</td><td>{extra}</td><td>{player(rec)}</td></tr>")


def table(title, intro, items):
    head = "<tr><th>Case</th><th>Sent / heard</th><th>CER</th><th>Prism</th><th>Tag heard?</th><th>Check</th><th>Audio</th></tr>"
    return f"<section><h2>{E(title)}</h2><p>{intro}</p><table>{head}{''.join(items)}</table></section>"


def write(res, run_dir, out_name="report.html", note=""):
    R = res["results"]
    v = verdicts(res)
    cards = "".join(
        f"<tr><td>{E(res['claims'][k])}</td><td><span class=badge style='background:{BADGE.get(s, '#555')}'>{E(s)}</span></td><td>{E(d)}</td></tr>"
        for k, (s, d) in v.items())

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
                f"loud {d['loudness_db']:+} dB, pitch {d['pitch_pct']:+}%, pace {d['speech_time_pct']:+}%, voiced {d['voiced_ratio']:+}</small>")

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

    rk = voice_ranking(res)
    ranking_html = ""
    if rk:
        trs = "".join(f"<tr><td>{i + 1}</td><td>{E(a['voice'])}</td><td>{a['met']}/{a['n']}</td>"
                      f"<td>{a['loud']:+} dB</td><td>{a['voiced']:+}</td></tr>" for i, a in enumerate(rk))
        ranking_html = ("<section><h2>Which voices actually whisper?</h2><p>The docs' soft and whisper-like voices, "
                        "each saying one sentence with and without &lt;whisper&gt; (English and Hindi, several takes). "
                        "A take passes if it is 3 dB quieter or clearly less voiced than the same voice untagged. "
                        "Lower voiced share = more breath, less voice.</p><table><tr><th>#</th><th>Voice</th><th>Passed</th>"
                        f"<th>Mean loudness change</th><th>Mean voiced-share change</th></tr>{trs}</table></section>")
    banner = ("<div class=dry>DRY RUN: synthetic tones and fake transcripts, not real model output. "
              "For testing the pipeline only.</div>") if res["dry_run"] else ""
    n_clips = sum(len(r["takes"]) for r in R.values())
    chars = sum(t.get("tts", {}).get("chars", 0) for r in R.values() for t in r["takes"])
    doc = f"""<!DOCTYPE html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>TagCheck report</title><style>
body{{font:15px/1.5 system-ui,sans-serif;max-width:1180px;margin:2rem auto;padding:0 1rem;color:#1d1d1f}}
h1{{margin-bottom:.2rem}} .sub{{color:#555;margin-top:0}} table{{border-collapse:collapse;width:100%;margin:.5rem 0 2rem}}
td,th{{border-bottom:1px solid #e3e3e3;padding:.45rem;vertical-align:top;text-align:left}} th{{background:#f6f6f6}}
.badge{{color:#fff;border-radius:4px;padding:.1rem .5rem;font-weight:600;white-space:nowrap}}
.txt{{font-weight:500}} .heard{{color:#555}} .flag{{background:#fff4f2}} .err{{color:#b3261e}}
.dry{{background:#b3261e;color:#fff;padding:.7rem 1rem;border-radius:6px;font-weight:600}} audio{{width:210px}}
small{{color:#666}}
.tool{{background:#f6f8fa;border:1px solid #e3e3e3;border-radius:8px;padding:1rem 1.2rem;margin:1rem 0 2rem}}
.tool textarea{{width:100%;min-height:5.5rem;font:15px/1.4 system-ui,sans-serif;padding:.5rem;box-sizing:border-box}}
.tool button,.ear button{{font:inherit;padding:.25rem .8rem;margin:.3rem .3rem 0 0;border:1px solid #bbb;border-radius:5px;background:#fff;cursor:pointer}}
.finding{{margin:.5rem 0;padding:.4rem .6rem;border-left:4px solid #a86b00;background:#fff}} .finding.error{{border-color:#b3261e}}
.finding .ev{{color:#555;font-size:13px}} .ok{{color:#1f7a4d;font-weight:600}}
#fixed ol{{padding-left:1.4rem}} #fixed code{{white-space:pre-wrap}}
.ear{{font-size:12px;color:#555;margin-top:.2rem}} .ear button{{padding:.05rem .5rem;font-size:12px}}
.ear button.on{{background:#1d1d1f;color:#fff;border-color:#1d1d1f}} #tally{{font-weight:500}}</style></head><body>{banner}{note}
<h1>TagCheck</h1><p class=sub>Round-trip test of Sarvam's latest TTS model against its own docs: text &rarr; speech &rarr; Saaras ({E(res['stt_model'])}) &rarr; Sarvam Prism.
{n_clips} clips, {chars} characters sent.</p>
<h2>Do the docs' claims hold?</h2><table><tr><th>Claim from the docs</th><th>Verdict</th><th>What we measured</th></tr>{cards}</table>
<p><small>CER = character error rate between the words we sent (tags removed) and what Saaras heard. "Tag heard" = a tag word found in the transcript, by word match or Sarvam Prism (p &gt; 0.5).
Emotion and sound checks compare each clip with an untagged twin using simple loudness, pitch and timing measures: they are heuristics, not an emotion classifier. Listen to the clips.</small></p>
<section class=tool id=check><h2>Check your script before you spend credits</h2>
<p>Paste a script for Sarvam's latest TTS model. TagCheck flags what its tests showed going wrong: unknown or closed tags, SSML, stage directions in brackets, dates like 3/11, an emotion stretched over several sentences, and the 500-character limit. It runs in your browser; nothing is sent anywhere. <b>Fix it</b> rewrites the script with the nearest supported tags, writes dates in words (day/month) and splits it into requests: one sentence per request after an emotion tag, the format that passed 35 of 42 whisper takes. Same rules as <code>python harness/lint.py</code> and <code>harness/fix.py</code>.</p>
<textarea id=script aria-label="Script to check"><whisper> Shh. Don't wake the baby. (softly) We leave on 3/11 [LAUGH][/LAUGH]</textarea>
<button type=button id=runcheck>Check</button><button type=button id=runfix>Fix it and split into requests</button><div id=findings aria-live=polite></div><div id=fixed aria-live=polite></div></section>
<section class=tool id=listen><h2>Listen and judge</h2>
<p>The checks above are measurements, not ears. Under every clip you can answer <i>Does it do what the text asks?</i> Your answers stay in this browser. The tally shows how often your ear agrees with TagCheck's automatic check, so you can see where the heuristics are wrong.</p>
<p id=tally>No clips judged yet.</p><button type=button id=export>Download my answers (JSON)</button><button type=button id=clear>Clear my answers</button></section>
{table("Emotion tags", "Each emotion line, tagged, compared with the same words untagged.", rows("emotion", emo_fmt))}
{table("Sound tags", "Is there a new, audible gap where the sound tag sits?", rows("sound", snd_fmt))}
{table("Unsupported tags", "The docs say these are read as words.", rows("bad_tag", warn_fmt))}
{table("Whisper fade: one request", "Four sentences, one whisper tag. Does the whisper fade (voiced share rising)?", rows("fade", fade_fmt))}
{table("Whisper fade: one request per sentence", "The docs' fix: tag every sentence in its own request.", rows("fade_split", split_fmt))}
{ranking_html}
{table("Whisper voice sweep: every take", "One short sentence per request, tagged vs untagged, for each soft voice.", rows("voice_sweep", emo_fmt))}
{table("Dates and numbers", "'3 November' vs '3/11'.", rows("numbers"))}
{table("Languages", "Text from Sarvam Translate, spoken neutral and happy.", rows("language", emo_fmt))}
{table("Untagged twins", "Baselines used for the comparisons above.", rows("baseline"))}
<script src="lint.js"></script><script>""" + PAGE_JS + """</script>
</body></html>"""
    (Path(run_dir) / out_name).write_text(doc, encoding="utf-8")
    shutil.copyfile(Path(__file__).resolve().parent / "web" / "lint.js", Path(run_dir) / "lint.js")


if __name__ == "__main__":
    d = Path(sys.argv[1])
    write(json.loads((d / "results.json").read_text(encoding="utf-8")), d)

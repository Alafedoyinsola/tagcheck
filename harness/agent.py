"""Check what a voice agent says before callers hear it.

    python harness/agent.py --calls tests/agent/sample_calls.json   # offline: check saved calls, no key
    python harness/agent.py --version 1 --version 2                 # run test calls on two versions and compare
    python harness/agent.py --version 1 --speak                     # also speak each flagged line and listen back
    python harness/agent.py --version 1 --greeting "Hello, ..."     # also check that every call opens with your greeting

A voice agent writes its own lines, so nobody reads them before they are spoken.
If it writes "(laughs)", "**Total**" or "30/12", the caller may hear those marks.

1. Sarvam Voice Agents plays simulated callers against a committed version of
   your agent (Tests API) and returns each conversation as text.
2. TagCheck checks every line the agent said, with the rules of lint.py plus a
   few that only matter for lines written by a language model.
3. With --greeting, the first thing the agent said must be your greeting. A
   changed greeting can leave an old translation behind, and callers hear that one.
4. With --speak, each flagged line goes to Sarvam's latest TTS model and Saaras
   listens back, so you see whether the mark is really heard.

What it cannot see: the agent platform may clean a line before its own voice
speaks it. --speak shows what Sarvam's latest TTS model does with the raw line,
not what your agent's voice did on a call.

Simulated calls cost Rs 2 each. The script prints the cost first, asks for --yes
above --max-rupees, and keeps finished runs in runs/agent/, so a rerun is free.
Needs VOICE_AGENTS_API_KEY, _ORG_ID, _WORKSPACE_ID and _APP_ID in .env.
"""
import argparse
import hashlib
import html
import json
import os
import re
import sys
import time
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import dictate as DI  # noqa: E402
import lint as L  # noqa: E402
import textscore as T  # noqa: E402
from sarvam import SarvamError, save_json  # noqa: E402

ROOT = HERE.parent
BASE = "https://apps.sarvam.ai/api/evals"
CASES = ROOT / "tests" / "agent" / "cases.json"
RUPEES_PER_CALL = 2
AGENT_ROLES = {"agent", "assistant", "bot", "ai"}

# From lint.py, the rules that are about a mark being spoken. The others are about splitting a script into requests.
SPOKEN_RULES = {"unknown_tag", "closed_sound", "ssml", "stage_direction", "slash_date"}
UNTESTED = "Not measured by TagCheck before this check existed; --speak shows what is heard."
STARS = re.compile(r"(?<![\w*])(\*{1,2}|_{1,2})(?=[^\s*_])([^*_\n]+?)(?<=[^\s*_])\1(?![\w*])")
PARENS = re.compile(r"\([^()\n]+\)|\[[^\[\]\n]+\]")
BULLET = re.compile(r"(?m)^[ \t]*(?:[-*\u2022]|#{1,6})[ \t]+(?=\S)")
LINK = re.compile(r"https?://\S+|www\.\S+")
EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]\ufe0f?")


# Narrower than Dictate's list: an agent also says "(soft sponge)" or "(cold coffee)", and those are fine to speak.
ACTION = re.compile(r"(?:smil|grin|laugh|giggl|chuckl|sigh|sob|gasp|cough|whisper|shout|yell|murmur|paus|nod|wink|beam|clear|"
                    r"breath|gestur|think|typ|check|listen|hum)(?:e?s|ing|e)?")
MANNER = re.compile(r"(?:warm|soft|gent|gentl|cheerful|excited|apologetic|sympathetic|happi|sad|calm|quiet|loud|slow|playful|enthusiastic|"
                    r"reassuring|sincere|kind|bright|empathetic|nervous|serious|thoughtful|friendli)ly")


def _looks_like_direction(words):
    """(laughs warmly) is a direction; (two kilos) and (soft sponge) are something to say."""
    w = re.findall(r"[a-z]+", words.lower())
    if not w or len(w) > 6 or w[0] in DI.SPEAKER:
        return False
    return bool(ACTION.fullmatch(w[0]) or MANNER.fullmatch(w[0]) or w[-1] in ("voice", "tone") or
                (len(w) == 1 and w[0] in L.STAGE_WORDS))


def check_line(text):
    """Marks in one agent line that a voice may read out. Each: rule, text, message, evidence, start, end."""
    out = [f for f in L.lint(text) if f["rule"] in SPOKEN_RULES]
    taken = [(f["start"], f["end"]) for f in out]

    def add(rule, m, msg, evidence=UNTESTED):
        if any(m.start() < e and s < m.end() for s, e in taken):
            return
        taken.append((m.start(), m.end()))
        out.append(dict(rule=rule, level="warning", start=m.start(), end=m.end(), text=m.group(0).strip(),
                        message=msg, evidence=evidence))

    for m in PARENS.finditer(text):
        if L.TAG.fullmatch(m.group(0)):
            continue  # a supported sound tag; lint.py has already flagged the others
        if _looks_like_direction(m.group(0)[1:-1]):
            add("direction", m, f"{m.group(0)} is a direction, not something to say.",
                L.EVIDENCE["stage_direction"])
    for m in STARS.finditer(text):
        if len(m.group(1)) == 1 and _looks_like_direction(m.group(2)):
            add("direction", m, f"{m.group(0)} is a direction, not something to say.",
                L.EVIDENCE["stage_direction"])
        else:
            add("markdown", m, f"{m.group(0)} is written for a screen. Say it without the marks.")
    for m in BULLET.finditer(text):
        add("markdown", m, "A list or heading mark. A caller needs a sentence instead.")
    for m in LINK.finditer(text):
        add("link", m, "A web address is hard to follow by ear. Offer to send it instead.")
    for m in EMOJI.finditer(text):
        add("emoji", m, "An emoji has no agreed way to be spoken.")
    return sorted(out, key=lambda f: (f["start"], f["rule"]))


def agent_lines(calls):
    for c in calls:
        for n, turn in enumerate(c["transcript"], 1):
            if turn["role"].lower() in AGENT_ROLES and turn["content"].strip():
                yield c, n, turn["content"].strip()


def wrong_greeting(said, wanted):
    """The opening line, if it is not the greeting you wrote. Case and punctuation do not count."""
    if T.normalize(said) == T.normalize(wanted):
        return []
    return [dict(rule="greeting", level="warning", start=0, end=len(said), text=said,
                 message=f"The call should open with: {wanted}",
                 evidence="Compared with the greeting you gave, word by word.")]


def check_calls(calls, greeting=None):
    """Every agent line that has a problem, and the totals. With a greeting, each call must open with it."""
    unknown = {t["role"] for c in calls for t in c["transcript"]} - AGENT_ROLES - {"user", "caller", "customer", "human", "system", "tool"}
    if unknown:
        raise SystemExit(f"Unknown speaker names in the calls: {', '.join(sorted(unknown))}. Nothing was checked.")
    rows, n_lines, opened = [], 0, set()
    for c, turn, text in agent_lines(calls):
        n_lines += 1
        found = check_line(text)
        if greeting and id(c) not in opened:
            found = wrong_greeting(text, greeting) + found
        opened.add(id(c))
        if found:
            rows.append(dict(call=c["name"], take=c["take"], turn=turn, text=text, problems=found))
    by_rule = {}
    for r in rows:
        for f in r["problems"]:
            by_rule[f["rule"]] = by_rule.get(f["rule"], 0) + 1
    return dict(calls=len(calls), calls_flagged=len({(r["call"], r["take"]) for r in rows}), lines=n_lines,
                lines_flagged=len(rows), by_rule=dict(sorted(by_rule.items())), rows=rows)


def heard_aloud(problem, transcript):
    """Was the mark itself heard? None when a transcript cannot settle it."""
    heard = f" {' '.join(T.normalize(transcript))} "
    if problem["rule"] == "slash_date":
        return " by " in heard or " slash " in heard
    if problem["rule"] in ("direction", "stage_direction", "unknown_tag", "closed_sound", "ssml"):
        words = " ".join(T.normalize(re.sub(r"[<>\[\]()*_/]", " ", problem["text"])))
        return f" {words} " in heard if words else None
    if problem["rule"] == "markdown":
        return any(f" {w} " in heard for w in ("star", "stars", "asterisk", "hash", "hashtag", "underscore"))
    return None


# --- Sarvam Voice Agents, Tests API ---------------------------------------

class VoiceAgents:
    def __init__(self, env=os.environ):
        names = ["VOICE_AGENTS_API_KEY", "VOICE_AGENTS_ORG_ID", "VOICE_AGENTS_WORKSPACE_ID", "VOICE_AGENTS_APP_ID"]
        missing = [n for n in names if not env.get(n)]
        if missing:
            raise SystemExit(f"Missing in .env: {', '.join(missing)}. To check saved calls without a key, use --calls.")
        key, org, space, self.app = (env[n].strip() for n in names)
        self.base = f"{BASE}/v1/{org}/{space}/test-suites"
        self.s = requests.Session()
        self.s.headers["X-API-Key"] = key

    def call(self, method, path="", retries=4, **kw):
        for attempt in range(retries + 1):
            r = self.s.request(method, self.base + path, timeout=60, **kw)
            # A POST that failed inside the server may still have started a paid run, so only a refusal is repeated.
            if r.status_code == 429 and attempt < retries:
                time.sleep(float(r.headers.get("Retry-After", 30)))
                continue
            if r.status_code >= 400:
                raise SarvamError(r.status_code, r.text)
            return r.json()

    def suite(self, cases):
        return self.call("POST", json={"name": f"TagCheck {digest(cases)}", "test_cases": cases})["test_suite_id"]

    def start(self, suite, version, takes):
        return self.call("POST", f"/{suite}/runs", json={"app_id": self.app, "app_version": version, "frequency": takes,
                                                         "run_name": f"TagCheck v{version}"})["run_id"]

    def wait(self, suite, run, every=30, limit=1800):
        t0 = time.time()
        while True:
            r = self.call("GET", f"/{suite}/runs/{run}")
            print(f"  {r['status']}: {r['completed_executions']} of {r['total_executions']} calls done", flush=True)
            if r["status"] in ("completed", "failed"):
                return r
            if time.time() - t0 > limit:
                raise SystemExit("Still running after 30 minutes. Run the same command later; it picks this run up again.")
            time.sleep(every)

    def results(self, suite, run, summary):
        calls = []
        for case in summary["test_cases"]:
            for x in self.call("GET", f"/{suite}/runs/{run}/test-cases/{case['test_case_id']}")["executions"]:
                calls.append(dict(name=x["test_case_name"], take=x["frequency_index"] + 1, transcript=x["transcript"],
                                  judged=x["evaluation_results"]))
        return calls


def digest(x):
    return hashlib.sha1(json.dumps(x, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:8]


def run_version(client, cases, version, takes, folder):
    """Calls for one agent version. Ids are saved as soon as they exist, so a rerun never pays twice."""
    done = folder / f"v{version}-x{takes}-{digest([client.app, cases])}.json"
    state = json.loads(done.read_text(encoding="utf-8")) if done.exists() else {}
    if "calls" in state:
        return state["calls"]
    suites = folder / f"suite-{digest([client.app, cases])}.json"
    if not suites.exists():
        save_json(suites, {"suite": client.suite(cases)})
    suite = json.loads(suites.read_text(encoding="utf-8"))["suite"]
    if "run" not in state:
        state = {"version": version, "run": client.start(suite, version, takes)}
        save_json(done, state)
    summary = client.wait(suite, state["run"])
    if summary["status"] != "completed":
        raise SystemExit(f"The run for version {version} ended as '{summary['status']}'. Delete {done.name} to start a new one.")
    state["calls"] = client.results(suite, state["run"], summary)
    save_json(done, state)
    return state["calls"]


def speak(rows, folder, lang, limit):
    """Speak flagged lines and listen back. The same line is only spoken once."""
    from dotenv import load_dotenv
    import cases as C
    import run as R
    from sarvam import Sarvam
    load_dotenv(ROOT / ".env")
    client, cache = Sarvam(), folder / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    bcp, voice = C.LANGUAGES[lang][:2]
    done = {}
    for r in rows:
        if all(f["rule"] == "greeting" for f in r["problems"]):
            continue  # wrong words, not a mark: nothing to listen for
        if r["text"] not in done:
            if len(done) >= limit or len(r["text"]) > L.MAX_CHARS:
                continue
            case = dict(id="agent", text=r["text"], spoken=r["text"], lang=bcp, voice=voice)
            done[r["text"]] = R.run_case(client, case, cache, False)[0]
        rec = done[r["text"]]
        r["take_file"], r["error"] = rec.get("wav_file"), rec.get("error")
        if rec.get("stt"):
            r["heard"] = rec["stt"]["transcript"]
            for f in r["problems"]:
                f["heard_aloud"] = heard_aloud(f, r["heard"])
    return len(done)


# --- output ----------------------------------------------------------------

def describe(label, res):
    out = [f"{label}: {res['lines_flagged']} of {res['lines']} agent lines flagged, in {res['calls_flagged']} of {res['calls']} calls"]
    for r in res["rows"]:
        out.append(f"  {r['call']} (call {r['take']}, turn {r['turn']}): {r['text']}")
        for f in r["problems"]:
            tail = {True: "  HEARD ALOUD", False: "  not heard"}.get(f.get("heard_aloud"), "")
            out.append(f"      {f['rule']}: {f['message']}{tail}")
        if r.get("heard"):
            out.append(f"      heard: {r['heard']}")
    return out


def write_html(results, path):
    import report
    esc = html.escape

    def mark(r):
        text, last, out = r["text"], 0, ""
        for f in r["problems"]:
            if f["start"] < last:
                continue
            out += esc(text[last:f["start"]]) + f"<mark>{esc(text[f['start']:f['end']])}</mark>"
            last = f["end"]
        return out + esc(text[last:])

    def row(r):
        notes = "".join(f"<br><small>{esc(f['message'])}"
                        + {True: " <b>Heard aloud.</b>", False: " Not heard."}.get(f.get("heard_aloud"), "") + "</small>"
                        for f in r["problems"])
        heard = f"<div class=heard>heard: {esc(r['heard'])}</div>" if r.get("heard") else ""
        clip = f"<audio controls preload=none src='{esc(r['take_file'])}'></audio>" if r.get("take_file") else ""
        return f"<tr><td>{esc(r['call'])}<br><small>call {r['take']}, turn {r['turn']}</small></td><td>{mark(r)}{notes}{heard}</td><td>{clip}</td></tr>"

    blocks = "".join(
        f"<section class=block><h2>{esc(label)}</h2><p>{res['lines_flagged']} of {res['lines']} agent lines flagged, "
        f"in {res['calls_flagged']} of {res['calls']} calls.</p>"
        + (f"<div class=card><div class=tablewrap><table><tr><th>Call</th><th>What the agent said</th><th>Spoken</th></tr>"
           f"{''.join(map(row, res['rows']))}</table></div></div>" if res["rows"] else "") + "</section>"
        for label, res in results.items())
    path.write_text(f"{report.head_html('TagCheck: your voice agent')}{report.nav_html([])}<main class=wrap>{blocks}"
                    "<p class=notice>Callers are simulated and all voices are AI-generated.</p></main></body></html>", encoding="utf-8")
    report.copy_assets(path.parent)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--calls", help="check saved calls from a JSON file instead of running new ones (no key)")
    ap.add_argument("--version", type=int, action="append", help="committed agent version to test; repeat it to compare")
    ap.add_argument("--cases", default=str(CASES), help="test cases, in the Tests API's format")
    ap.add_argument("--greeting", help="the greeting you wrote; every call must open with it")
    ap.add_argument("--takes", type=int, default=2, choices=[1, 2, 3, 5], help="calls per test case")
    ap.add_argument("--max-rupees", type=float, default=50, help="stop and ask for --yes above this cost")
    ap.add_argument("--yes", action="store_true", help="go ahead even above --max-rupees")
    ap.add_argument("--speak", action="store_true", help="speak flagged lines with Sarvam's latest TTS model and listen back")
    ap.add_argument("--speak-limit", type=int, default=12, help="at most this many different lines are spoken")
    ap.add_argument("--lang", default="en", help="language of the agent's lines, for --speak")
    a = ap.parse_args(argv)
    folder = ROOT / "runs" / "agent"
    folder.mkdir(parents=True, exist_ok=True)
    if a.calls:
        saved = json.loads(Path(a.calls).read_text(encoding="utf-8"))
        groups = saved if isinstance(saved, dict) else {Path(a.calls).name: saved}
    else:
        if not a.version:
            ap.error("give --version (a committed version of your agent) or --calls")
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
        client, cases = VoiceAgents(), json.loads(Path(a.cases).read_text(encoding="utf-8"))
        n = len(cases) * a.takes * len(a.version)
        cost = n * RUPEES_PER_CALL
        print(f"{n} simulated calls, about Rs {cost} (finished runs are reused for free)")
        if cost > a.max_rupees and not a.yes:
            raise SystemExit(f"That is above --max-rupees {a.max_rupees:g}. Add --yes to go ahead.")
        groups = {f"Version {v}": run_version(client, cases, v, a.takes, folder) for v in a.version}
    results = {label: check_calls(calls, a.greeting) for label, calls in groups.items()}
    if a.speak:
        rows = [r for res in results.values() for r in res["rows"]]
        print(f"{speak(rows, folder, a.lang, a.speak_limit)} flagged lines spoken")
    for label, res in results.items():
        print("\n".join(describe(label, res)))
    save_json(folder / "results.json", results)
    write_html(results, folder / "report.html")
    print(f"Report: {folder / 'report.html'}")
    return 1 if any(res["rows"] for res in results.values()) else 0


if __name__ == "__main__":
    sys.exit(main())

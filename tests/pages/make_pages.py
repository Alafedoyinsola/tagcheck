"""Draws the test pages (made-up scripts) with headless Chrome.

    python tests/pages/make_pages.py "C:/Program Files/Google/Chrome/Application/chrome.exe"

"note" uses a handwriting-style font on a tilted, unevenly lit page. It is not
real handwriting.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = "body{margin:0;background:#fff;color:#111;font:30px/1.6 %s;width:1240px;height:1000px;box-sizing:border-box;padding:70px 110px}"
SCREENPLAY = """<style>@page{size:A4;margin:0}body{margin:0;font:12pt/1.35 'Courier New'}.pg{position:relative;height:296mm;box-sizing:border-box;
padding:32mm 25mm;page-break-after:always}.h{position:absolute;top:14mm;left:25mm;font-size:9pt}.n{position:absolute;top:14mm;right:25mm;font-size:9pt}
.c{margin:7mm 0 0 62mm}.p{margin-left:48mm}.d{margin:0 30mm 0 28mm}</style>
<div class=pg><div class=h>THE JUDGE - DRAFT 2</div><div class=n>1.</div>
<div class=c>MAYA</div><div class=p>(leaning in, voice dropping)</div><div class=d>Don't look now, but the judge is standing right behind you. Smile and keep walking.</div>
<div class=c>RAVI</div><div class=p>(giggles nervously)</div><div class=d>She heard everything!</div></div>
<div class=pg><div class=h>THE JUDGE - DRAFT 2</div><div class=n>2.</div>
<div class=c>MAYA</div><div class=p>(slams the table)</div><div class=d>I told you to keep quiet!</div>
<div class=c>RAVI</div><div class=p>(eyes wet)</div><div class=d>I really thought we had a chance on 3/11.</div></div>"""
PAGES = {
    "screenplay.pdf": SCREENPLAY,
    "hindi.png": f"<style>{BASE % 'Nirmala UI'}</style><p>मीरा: (धीमी आवाज़ में) कोई हमारी बात सुन रहा है।</p><p>अर्जुन: (गुस्से से) तुमने दरवाज़ा खुला क्यों छोड़ा?</p>"
                 "<p>मीरा: (रोते हुए) मुझे माफ़ कर दो, मैं भूल गई थी।</p>",
    "tamil.png": f"<style>{BASE % 'Nirmala UI'}</style><p>(மகிழ்ச்சியுடன்) நாம் வெற்றி பெற்றோம்!</p><p>(சோகமாக) ஆனால் அப்பா இங்கே இல்லை.</p>",
    "bengali.png": f"<style>{BASE % 'Nirmala UI'}</style><p>(ফিসফিস করে) শব্দ কোরো না।</p><p>(চিৎকার করে) সবাই পালাও!</p>",
    "table.png": f"<style>{BASE % 'Arial'} table{{border-collapse:collapse;width:100%}}td,th{{border:2px solid #444;padding:14px;text-align:left}}</style>"
                 "<table><tr><th>Speaker</th><th>Line</th></tr><tr><td>Nurse</td><td>(almost inaudible) He is finally asleep.</td></tr>"
                 "<tr><td>Anil</td><td>(sobbing) Will he be all right?</td></tr></table>",
    "note.jpg": "<style>body{margin:0;width:1240px;height:1000px;background:#6b5a48;overflow:hidden}div{position:absolute;left:70px;top:60px;width:1080px;"
                "height:860px;padding:70px;box-sizing:border-box;transform:rotate(-2.4deg);background:linear-gradient(115deg,#fffdf0,#cfc6ad);"
                "font:38px/1.75 'Ink Free';color:#23306b;filter:blur(.6px)}</style><div>Voicemail, take 2<br><br>(hushed) Hi Amma, it's me. I can't talk for long.<br>"
                "(excited) I got the job! I start on 5/1!<br>*sighs* I just wish you were here to see it.</div>",
}


def main(chrome):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for name, body in PAGES.items():
            src, out = Path(tmp) / (name + ".html"), HERE / name
            src.write_text(f"<!doctype html><meta charset=utf-8>{body}", encoding="utf-8")
            how = [f"--print-to-pdf={out}", "--no-pdf-header-footer"] if name.endswith("pdf") else \
                [f"--screenshot={out}", "--window-size=1240,1000", "--hide-scrollbars"]
            subprocess.run([chrome, "--headless=new", "--disable-gpu", f"--user-data-dir={tmp}/profile", *how, src.as_uri()],
                           check=True, capture_output=True, timeout=60)
            print(name, out.stat().st_size)


if __name__ == "__main__":
    main(sys.argv[1])

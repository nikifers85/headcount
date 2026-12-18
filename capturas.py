"""Screenshots with the installed Edge in headless mode (no browser download). python capturas.py"""
import os
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
# HEADCOUNT_BROWSER: another Chromium browser instead of the installed Edge; HEADCOUNT_BROWSER_ARGS: extra flags.
EDGE = os.environ.get("HEADCOUNT_BROWSER") or r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
EXTRA = os.environ.get("HEADCOUNT_BROWSER_ARGS", "").split()
SHOTS = [("index-1440.png", "index.html", 1440, 4850, False),
         ("method-1440.png", "method.html", 1440, 3870, False),
         ("priors-1440.png", "p/priors.html", 1440, 3760, False),
         ("tokyofuturo-1440.png", "p/tokyofuturo.html", 1440, 2770, False),
         ("uniswapv4kemhook-1440.png", "p/uniswapv4kemhook-444552.html", 1440, 2750, False),
         ("volatilepairhook-1440.png", "p/volatilepairhook-987e33.html", 1440, 2820, False),
         ("index-1024.png", "index.html", 1024, 5400, False),
         ("index-390.png", "index.html", 390, 8280, False),
         ("priors-390.png", "p/priors.html", 390, 5830, False),
         ("index-1440-dark.png", "index.html", 1440, 4850, True),
         ("priors-1440-dark.png", "p/priors.html", 1440, 3760, True),
         ("contract-0x9982-1440.png", "p/contract-0x9982.html", 1440, 2650, False),
         ("peridot-1440.png", "p/peridot.html", 1440, 1480, False),
         ("declare-1440.png", "declare.html", 1440, 2400, False),
         ("declare-390.png", "declare.html", 390, 3390, False),
         ("about-1440.png", "about.html", 1440, 1010, False)]


def shoot(out, page, w, h, dark):
    os.makedirs(os.path.join(HERE, "capturas"), exist_ok=True)     # not tracked: a fresh clone has no folder
    url = "file:///" + os.path.join(HERE, "dist", page).replace("\\", "/")
    prof = tempfile.mkdtemp(prefix="edge-")
    win = w
    if w < 600:
        # Edge headless does not shrink its window below ~500 px: the page goes in a w-px iframe, then the shot is
        # cropped to w (media queries inside the iframe see w).
        frame = os.path.join(prof, "frame.html")
        open(frame, "w", encoding="utf-8").write(
            '<!doctype html><body style="margin:0"><iframe src="%s" style="border:0;width:%dpx;height:%dpx;'
            'display:block"></iframe></body>' % (url, w, h))
        url = "file:///" + frame.replace("\\", "/")
        win = 800
    args = [EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
            "--force-prefers-reduced-motion", "--virtual-time-budget=3000", *EXTRA,
            "--user-data-dir=" + prof, "--window-size=%d,%d" % (win, h),
            "--screenshot=" + os.path.join(HERE, "capturas", out)]
    if dark:
        args += ["--force-dark-mode", "--blink-settings=preferredColorScheme=0"]
    else:
        args += ["--blink-settings=preferredColorScheme=1"]
    args += ["--allow-file-access-from-files"]
    subprocess.run(args + [url], check=True, capture_output=True, timeout=120)
    if win != w:
        from PIL import Image
        dst = os.path.join(HERE, "capturas", out)
        Image.open(dst).crop((0, 0, w, h)).save(dst)


def og():
    """assets/og.png (1200 x 630) from dist/og.html; also copied to dist/assets and capturas/."""
    import shutil
    shoot("og.png", "og.html", 1200, 630, False)
    src = os.path.join(HERE, "capturas", "og.png")
    for d in (os.path.join(HERE, "assets"), os.path.join(HERE, "dist", "assets")):
        shutil.copyfile(src, os.path.join(d, "og.png"))


if __name__ == "__main__":
    import sys
    if len(sys.argv) == 1 or "og.png" in sys.argv[1:]:
        og()
        print("og.png")
    for s in SHOTS:
        if len(sys.argv) == 1 or s[0] in sys.argv[1:]:
            shoot(*s)
            print(s[0])

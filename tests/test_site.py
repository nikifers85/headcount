"""Checks of the generated site. No network: the engine data is read with `git show` from the local repo."""
import csv
import hashlib
import io
import json
import os
import re
import sys

import pytest
from eth_hash.auto import keccak

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import build  # noqa: E402

BANNED = ["sybil", "fake", "bot", "farm", "fraud", "verified humans", "KYC"]
BINARY = (".png", ".woff2")
EMPTY = {"contact": "", "site_url": "", "repo_url": "", "maintainer": ""}    # the checks do not depend on config.json


@pytest.fixture(scope="session")
def site(tmp_path_factory):
    d = str(tmp_path_factory.mktemp("dist"))
    sheets, census, totals = build.build(d, cfg=EMPTY)
    return d, sheets, census, totals


def files(d):
    return sorted(os.path.relpath(os.path.join(r, f), d).replace("\\", "/") for r, _, fs in os.walk(d) for f in fs)


def read(d, rel):
    return open(os.path.join(d, rel), encoding="utf-8").read()


def num(s):
    return int(re.sub(r"[^\d]", "", s))


def test_one_page_per_sheet(site):
    d, sheets, _, _ = site
    pages = [f for f in files(d) if f.startswith("p/")]
    assert len(sheets) == 38 and len(pages) == 38
    assert sorted(pages) == sorted("p/%s.html" % build.pub(F["slug"]) for F in sheets)


def test_sheets_match_census_csv(site):
    _, sheets, census, _ = site
    rows = {r["slug"]: r for r in census if r["slug"]}
    for F in sheets:
        r = rows[F["slug"]]
        assert int(r["minimo_conservador_03"]) == F["minimo_conservador"]
        assert int(r["usuarios_reales_03"]) == F["usuarios_reales"]
        assert int(r["actores"]) == F["actores"] and int(r["actores_2dias"]) == F["actores_2dias"]
        assert r["hash"] == F["hash_prueba"]


def test_ranking_figures_match_json(site):
    d, sheets, _, _ = site
    html = read(d, "index.html")
    by = {build.pub(F["slug"]): F for F in sheets}
    rows = re.findall(r'<tr data-name="[^"]*">(.*?)</tr>', html, re.S)
    seen = set()
    for row in rows:
        slug = re.search(r'href="p/([^"]+)\.html"', row).group(1)
        F = by[slug]
        seen.add(slug)
        v = dict(re.findall(r'data-label="([^"]+)" data-v="([^"]*)"', row))
        assert int(v["Wallets"]) == F["actores"]
        assert int(v["Active 2+ days"]) == F["actores_2dias"]
        assert int(v["Real users"]) == F["minimo_conservador"]
        assert int(v["Transactions"]) == F["transacciones"]
        assert v["Proof"] == F["hash_prueba"]
        shown = re.search(r'class="c-real num" data-label="Real users"[^>]*>([^<]+)<', row).group(1)
        assert num(shown) == F["minimo_conservador"]
        assert shown.startswith("≥") == (F["muestra"] > 1)
    main = {s for s, F in by.items() if F["minimo_conservador"] >= 10}
    assert seen == main
    vals = [int(dict(re.findall(r'data-label="([^"]+)" data-v="([^"]*)"', r))["Real users"]) for r in rows]
    assert vals == sorted(vals, reverse=True)
    few = html.split("Fewer than 10 real users")[1].split("</details>")[0]
    for s, F in by.items():
        if F["minimo_conservador"] < 10:
            assert 'href="p/%s.html"' % s in few
    assert "CreateX" in html and "Uniswap protocol fees" in html


def test_sheet_figures_match_json(site):
    d, sheets, _, _ = site
    for F in sheets:
        h = read(d, "p/%s.html" % build.pub(F["slug"]))
        big = re.search(r'<div class="headline"><div class="big">([^<]+)</div>', h).group(1)
        assert num(big) == F["minimo_conservador"] and big.startswith("≥") == (F["muestra"] > 1)
        funnel = {lab: v for v, lab in re.findall(
            r'<div class="f-num">([^<]+)</div><div class="f-body"><span class="f-lab">([^<]+)</span>', h)}
        assert num(funnel["Wallets"]) == F["actores"]
        assert num(funnel["Active on 2+ days"]) == F["actores_2dias"]
        assert num(funnel["Not funded by the team"]) == F["actores_contados"]
        assert num(funnel["Real users"]) == F["minimo_conservador"]
        up = re.search(r"Upper figure: ([^.]+)\.", h)
        if F["usuarios_reales"] != F["minimo_conservador"]:
            assert num(up.group(1)) == F["usuarios_reales"]
        else:
            assert up is None
        assert F["hash_prueba"] in h
        assert "project unknown" in h if F["atribucion"]["estado"] == "dudosa" else "attribution unconfirmed" in h
        assert ("chip\">sample<" in h) == (F["muestra"] > 1)


def test_team_counts_add_up(site):
    _, sheets, _, _ = site
    for F in sheets:
        assert F["actores_2dias"] - F["excluidos_equipo_actores"] == F["actores_contados"]
        assert sum(F["excluidos_equipo_detalle"].values()) == F["excluidos_equipo_actores"]


def test_totals_are_sums(site):
    d, sheets, _, totals = site
    assert totals == {"products": len(sheets), "wallets": sum(F["actores"] for F in sheets),
                      "active_2plus_days": sum(F["actores_2dias"] for F in sheets),
                      "real_users": sum(F["minimo_conservador"] for F in sheets)}
    html = read(d, "index.html")
    hero = html.split('class="funnel big-funnel"')[1].split("</ol>")[0]
    figs = [num(x) for x in re.findall(r'<div class="f-num">([^<]+)</div>', hero)]
    assert figs == [totals["wallets"], totals["active_2plus_days"], totals["real_users"]]
    assert "First census: %d products" % len(sheets) in html
    a, b = round(100 * totals["active_2plus_days"] / totals["wallets"]), round(100 * totals["real_users"] / totals["wallets"])
    assert "Of every 100 wallets that touch a product, %d come back on a second day and %d are real users." % (a, b) in html
    doc = json.loads(read(d, "data/census.json"))
    assert doc["totals"] == totals
    rows = list(csv.DictReader(io.StringIO(read(d, "data/census.csv"))))
    assert sum(int(r["real_users"]) for r in rows) == totals["real_users"]


def test_proof_hashes(site):
    d, sheets, _, _ = site
    for F in sheets:
        raw = open(os.path.join(d, "data", build.pub(F["slug"]) + ".proof.json"), "rb").read()
        assert "0x" + keccak(raw).hex() == F["hash_prueba"]


def test_evidence(site):
    d, sheets, _, _ = site
    for F in sheets:
        p = os.path.join(d, "data", build.pub(F["slug"]) + ".evidence.json")
        assert os.path.getsize(p) < 1024 * 1024
        ev = json.load(open(p, encoding="utf-8"))
        assert len(ev["wallets"]) == F["actores_contados"]
        assert all(w["days"] >= 2 for w in ev["wallets"])
        assert ev["proof_hash"] == F["hash_prueba"]
        txt = open(p, encoding="utf-8").read()
        assert '"tx"' not in txt and "historial" not in txt


def _check_external(d, allowed):
    """Nothing is loaded from another host, and every link out starts with one of `allowed`."""
    for f in files(d):
        if not f.endswith((".html", ".css", ".js")):
            continue
        t = read(d, f)
        for u in re.findall(r'(?:src|href|action|poster)\s*=\s*"([^"]*)"', t) + re.findall(r"url\(([^)]*)\)", t):
            if u.startswith("data:image/svg+xml,"):   # the inline favicon
                continue
            if re.match(r"^[a-z][a-z0-9+.-]*:|^//", u, re.I):
                assert any(u.startswith(a) for a in allowed), (f, u)
        assert "@import" not in t
        if f.endswith(".html"):
            for tag in re.findall(r"<(?:script|link|img|iframe)[^>]*>", t):
                if 'rel="canonical"' in tag:      # a link out, checked above; it loads nothing
                    continue
                assert not re.search(r'(?:src|href)="(?:https?:)?//', tag), (f, tag)


def test_no_external_resources(site):
    d, _, _, _ = site
    _check_external(d, [build.EXPLORER, build.DATA_LICENSE[1]])


def test_deterministic(site, tmp_path):
    d, _, _, _ = site
    d2 = str(tmp_path / "again")
    build.build(d2, cfg=EMPTY)
    assert files(d) == files(d2)
    for f in files(d):
        a = open(os.path.join(d, f), "rb").read()
        b = open(os.path.join(d2, f), "rb").read()
        assert hashlib.sha256(a).digest() == hashlib.sha256(b).digest(), f


def test_banned_words(site):
    d, _, _, _ = site
    pat = re.compile(r"\b(%s)\b" % "|".join(re.escape(w) for w in BANNED), re.I)
    for f in files(d):
        if f.endswith(BINARY):
            continue
        t = open(os.path.join(d, f), encoding="utf-8").read()
        m = pat.search(t)
        assert m is None, (f, m and t[max(0, m.start() - 60):m.end() + 60])


def test_doubtful_attribution_is_not_named(site):
    """The names listed in private.json reach neither the site nor the tracked files of the repository."""
    import subprocess
    words = [w.lower() for w in build.PRIVATE.get("unnamed", [])]
    assert words, "private.json has no list of names"
    d, sheets, _, _ = site
    for f in files(d):
        if f.endswith(BINARY):
            continue
        t = open(os.path.join(d, f), encoding="utf-8").read().lower()
        assert not any(w in t for w in words), f
    tracked = subprocess.run(["git", "-C", HERE, "ls-files"], capture_output=True, text=True, check=True).stdout
    for f in filter(None, tracked.split("\n")):
        if f.endswith(BINARY) or not os.path.isfile(os.path.join(HERE, f)):
            continue
        t = open(os.path.join(HERE, f), encoding="utf-8", errors="replace").read().lower()
        assert not any(w in t for w in words), f
        assert not any(w in f.lower() for w in words), "a tracked file name"


def test_no_guillemets(site):
    d, _, _, _ = site
    for f in files(d):
        if f.endswith(BINARY):
            continue
        t = open(os.path.join(d, f), encoding="utf-8").read()
        assert "«" not in t and "»" not in t, f


def _lum(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contrast(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def contrast_l(la, lb):
    la, lb = max(la, lb), min(la, lb)
    return (la + 0.05) / (lb + 0.05)


def test_contrast_aa():
    css = open(os.path.join(HERE, "assets", "style.css"), encoding="utf-8").read()
    light = dict(re.findall(r"--([\w-]+):(#[0-9A-Fa-f]{6})", css.split("@media (prefers-color-scheme:dark)")[0]))
    dark = dict(light, **dict(re.findall(r"--([\w-]+):(#[0-9A-Fa-f]{6})",
                                         css.split("@media (prefers-color-scheme:dark)")[1].split("}")[0])))
    for pal in (light, dark):
        for fg, bg, need in [("ink", "bg", 4.5), ("ink", "surface", 4.5), ("muted", "bg", 4.5),
                             ("muted", "surface", 4.5), ("accent-text", "bg", 4.5), ("accent-text", "surface", 4.5),
                             ("red-text", "bg", 4.5), ("red-text", "surface", 4.5),
                             ("bg", "accent", 4.5),           # button text on the accent
                             ("accent", "bg", 3.0), ("accent", "surface", 3.0), ("red", "bg", 3.0),   # dots, large figures
                             ("on-band", "band", 4.5), ("on-band-muted", "band", 4.5), ("band-accent", "band", 4.5),
                             ("band-red", "band", 3.0), ("band-line", "band", 1.3), ("band-pale", "band", 2.0),
                             ("pale", "bg", 1.4), ("pale", "surface", 1.3)]:   # the faintest dots stay visible
            assert contrast(pal[fg], pal[bg]) >= need, (fg, bg, pal[fg], pal[bg], contrast(pal[fg], pal[bg]))
        # the tones of the dots differ in lightness, not only in hue
        for trio in (("pale", "red", "accent"), ("band-pale", "band-red", "band-accent")):
            lums = sorted(_lum(pal[k]) for k in trio)
            assert all(contrast_l(b, a) >= 1.5 for a, b in zip(lums, lums[1:])), (trio, lums)


def test_batch_sentence_only_outside_unresolved_arrivals(site):
    d, sheets, _, _ = site
    for F in sheets:
        if F["actores_2dias"] == 0:
            continue
        inside, other = build.tandas_split(F)
        h = read(d, "p/%s.html" % build.pub(F["slug"]))
        reasons = h.split('<ul class="reasons">')[1].split("</ul>")[0] if '<ul class="reasons">' in h else ""
        m = re.search(r"<li>([\d,]+) wallets received identical deliveries in the same arrival and count as ([\d,]+)\.", reasons)
        if other:
            assert m and num(m.group(1)) == sum(len(t["actores"]) for t in other) and num(m.group(2)) == len(other)
        else:
            assert m is None
        if inside and F["usuarios_reales"] != F["minimo_conservador"]:
            assert "It merges only the wallets that received identical deliveries" in h


def test_proof_snippet_in_method_page(site, tmp_path):
    d, sheets, _, _ = site
    import html as H
    code = H.unescape(read(d, "method.html").split("<pre><code>")[1].split("</code></pre>")[0])
    import shutil, subprocess
    shutil.copyfile(os.path.join(d, "data", "priors.proof.json"), tmp_path / "priors.proof.json")
    out = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True, text=True, check=True).stdout
    assert out.strip() == next(F for F in sheets if F["slug"] == "priors")["hash_prueba"]


# ---------------------------------------------------------------- publication kit
import copy  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402

import declaration  # noqa: E402

FIXED = {"headcount_declaration": 1, "chain_id": 4663, "product": "Café Ñandú — test",
         "contracts": ["0x00000000000000000000000000000000000000aa", "0x77d3000000000000000000000000000000000001"],
         "payout": "0x00000000000000000000000000000000000000bb",
         "links": {"site": "https://example.org/a?b=1&c=\u00e9", "x": "", "repo": ""}, "date": "2026-12-18"}


def _signed_submission(sheet, key):
    from eth_account import Account
    from eth_account.messages import encode_defunct
    d = {"headcount_declaration": 1, "chain_id": 4663, "product": "Test product",
         "contracts": sorted(c.lower() for c in sheet["contratos_producto"])[:1],
         "payout": "0x00000000000000000000000000000000000000bb",
         "links": {"site": "https://example.org", "x": "", "repo": ""}, "date": "2026-12-18"}
    sig = Account.sign_message(encode_defunct(primitive=declaration.canonical(d)), private_key=key.key)
    return {"via": "signature", "declaration": d, "signer": key.address.lower(), "signature": "0x" + sig.signature.hex().removeprefix("0x")}


def _test_sheets(deployer):
    sheets, _ = build.load()
    sheets = copy.deepcopy(sheets)
    F = next(F for F in sheets if F["slug"] == "tokyofuturo")
    c = sorted(x.lower() for x in F["contratos_producto"])[0]
    F["desplegadores"] = dict(F["desplegadores"] or {}, **{c: {"direccion": deployer, "como": "test"}})
    return sheets, F


def test_signed_declaration_is_accepted_and_shown(tmp_path):
    from eth_account import Account
    key = Account.create()              # made in the test, never written to disk
    sheets, F = _test_sheets(key.address.lower())
    sub = _signed_submission(F, key)
    r = declaration.verify(sub, sheets)
    assert r["accepted"] and r["sheet"] == "tokyofuturo" and r["signer"] == key.address.lower(), r
    ddir = tmp_path / "declarations"
    ddir.mkdir()
    (ddir / "tokyofuturo.json").write_text(json.dumps(sub), encoding="utf-8")
    d = str(tmp_path / "dist")
    build.build(d, cfg=EMPTY, sheets=sheets, declarations_dir=str(ddir))
    page = read(d, "p/tokyofuturo.html")
    assert "declared by the team" in page and "attribution unconfirmed" not in page
    assert "Declared by the team on 2026-12-18, signed by the deployer or owner." in page
    assert '<h1 class="name">Test product</h1>' in page and 'href="https://example.org"' in page
    assert "Test product" in read(d, "index.html")


def test_declaration_signed_by_another_key_is_rejected():
    from eth_account import Account
    owner, other = Account.create(), Account.create()
    sheets, F = _test_sheets(owner.address.lower())
    sub = _signed_submission(F, other)
    r = declaration.verify(sub, sheets)
    assert not r["accepted"] and "neither the deployer nor the current owner()" in " ".join(r["messages"])
    sub["signer"] = owner.address.lower()          # claiming the owner's address does not help
    r = declaration.verify(sub, sheets)
    assert not r["accepted"] and "not by the stated signer" in " ".join(r["messages"])


def test_unmeasured_contract_and_bad_format():
    sheets, _ = build.load()
    d = dict(FIXED, contracts=["0x00000000000000000000000000000000000000aa"])
    r = declaration.verify({"via": "repository", "declaration": d, "repository": "x/y"}, sheets)
    assert not r["accepted"] and "has to be measured" in r["messages"][0]
    bad = dict(FIXED, contracts=["0xBB00000000000000000000000000000000000000"])
    assert declaration.format_errors(bad)


def test_verify_tool_runs_offline(tmp_path):
    f = tmp_path / "d.json"
    f.write_text(json.dumps({"via": "signature", "declaration": FIXED, "signature": "0x00"}), encoding="utf-8")
    r = subprocess.run([sys.executable, os.path.join(HERE, "tools", "verify_declaration.py"), str(f)],
                       capture_output=True, text=True, encoding="utf-8", cwd=str(tmp_path))
    assert r.returncode == 1 and "has to be measured" in r.stdout and "NOT ACCEPTED" in r.stdout, r.stdout + r.stderr


def test_page_json_is_python_canonical():
    """declare.js builds, byte for byte, the canonical JSON of Python (run with Node)."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    form = {"product": "  Café Ñandú — test ", "contracts": "0x77D3000000000000000000000000000000000001\n"
            "0x00000000000000000000000000000000000000AA, 0x77d3000000000000000000000000000000000001",
            "payout": "0x00000000000000000000000000000000000000BB", "site": "https://example.org/a?b=1&c=\u00e9",
            "x": "", "repo": "", "date": "2026-12-18"}
    js = ("const m=require(process.argv[1]);const r=m.buildDeclaration(JSON.parse(process.argv[2]));"
          "if(r.errors.length)throw new Error(r.errors.join());process.stdout.write(Buffer.from(r.text,'utf8'));")
    out = subprocess.run([node, "-e", js, os.path.join(HERE, "assets", "declare.js"), json.dumps(form)],
                         capture_output=True, check=True).stdout
    assert out == declaration.canonical(FIXED)
    assert out.decode("utf-8").startswith('{"chain_id":4663,"contracts":["0x00000000000000000000000000000000000000aa"')


def test_badges(site):
    d, sheets, _, _ = site
    for F in sheets:
        p = "badge/%s.svg" % build.pub(F["slug"])
        page = read(d, "p/%s.html" % build.pub(F["slug"]))
        if F["minimo_conservador"] < 10:
            assert not os.path.exists(os.path.join(d, p)) and "Badge</h2>" not in page
            continue
        svg = read(d, p)
        label = "%s%s real users" % ("≥" if F["muestra"] > 1 else "", "{:,}".format(F["minimo_conservador"]))
        assert "<title>headcount: %s</title>" % label in svg and ">%s</text>" % label in svg
        assert "http" not in svg.replace('xmlns="http://www.w3.org/2000/svg"', "") and "@font-face" not in svg
        assert 'src="../badge/%s.svg"' % build.pub(F["slug"]) in page
        assert "Markdown:" not in page          # site_url is empty
    assert any(F["muestra"] > 1 and F["minimo_conservador"] >= 10 for F in sheets)


def _internal_refs(d, f):
    t = read(d, f)
    for u in re.findall(r'(?:src|href)\s*=\s*"([^"]*)"', t):
        u = html_unescape(u)
        if re.match(r"^[a-z][a-z0-9+.-]*:|^//", u, re.I) or u.startswith("#") or u == "":
            continue
        yield u


def html_unescape(u):
    import html
    return html.unescape(u)


def test_internal_links_resolve_and_are_relative(site):
    d, _, _, _ = site
    for f in files(d):
        if not f.endswith(".html"):
            continue
        for u in _internal_refs(d, f):
            assert not u.startswith("/"), (f, u)
            target = os.path.normpath(os.path.join(d, os.path.dirname(f), u.split("#")[0].split("?")[0]))
            assert os.path.isfile(target), (f, u)
            frag = u.split("#")[1] if "#" in u else ""
            if frag and target.endswith(".html"):
                assert 'id="%s"' % frag in open(target, encoding="utf-8").read(), (f, u)
    css = read(d, "assets/style.css")
    urls = [u.strip("'\"") for u in re.findall(r"url\(([^)]*)\)", css)]
    assert urls and all(re.match(r"^fonts/[\w.-]+\.woff2$", u) for u in urls), urls
    for u in urls:
        assert os.path.isfile(os.path.join(d, "assets", u)), u


def test_new_pages_and_meta(site):
    d, sheets, _, totals = site
    for f in ("declare.html", "about.html", "404.html", "robots.txt"):
        assert os.path.exists(os.path.join(d, f)), f
    assert not os.path.exists(os.path.join(d, "sitemap.xml"))      # site_url empty
    titles = set()
    for f in [x for x in files(d) if x.endswith(".html") and x != "og.html"]:
        t = read(d, f)
        for k in ("og:title", "og:description", "twitter:title", "twitter:description"):
            assert 'property="%s"' % k in t or 'name="%s"' % k in t, (f, k)
        assert "og:image" not in t and "og:url" not in t     # need site_url
        titles.add(re.search(r'og:title" content="([^"]*)"', t).group(1))
    assert len(titles) == len([x for x in files(d) if x.endswith(".html")]) - 1
    for page in ("index.html", "about.html", "method.html", "p/priors.html"):
        assert 'href="%sdeclare.html"' % ("../" if page.startswith("p/") else "") in read(d, page)
        assert 'href="%sabout.html"' % ("../" if page.startswith("p/") else "") in read(d, page)
    about = read(d, "about.html")
    assert "Headcount is an independent project. It is not affiliated with Robinhood, Arbitrum, Uniswap or any product listed here." in about
    assert "Maintainer" not in about
    assert 'are published under <a href="%s">%s</a>' % (build.DATA_LICENSE[1], build.DATA_LICENSE[0]) in about
    assert json.loads(read(d, "data/census.json"))["license"] == build.DATA_LICENSE[0]
    assert "Contact details will be added before launch." in read(d, "index.html")
    dec = read(d, "declare.html")
    assert "Confirm your entry. Declared contracts replace our attribution, and only declared products will be able to receive milestone payments." in dec
    assert 'id="issue-link"' not in dec and "Sign with wallet" in dec and 'src="assets/declare.js"' in dec
    og = read(d, "og.html")
    for v in (totals["wallets"], totals["active_2plus_days"], totals["real_users"]):
        assert "{:,}".format(v) in og


def test_config_keys_switch_features_on(tmp_path):
    d = str(tmp_path / "dist")
    before = dict(build.CFG)
    build.build(d, cfg={"site_url": "https://headcount.example/sub/", "repo_url": "https://github.com/o/r",
                        "maintainer": "Test Maintainer", "contact": "https://x.com/some_one"})
    assert read(d, "sitemap.xml").count("<loc>https://headcount.example/sub/") == 4 + 38
    assert "Sitemap: https://headcount.example/sub/sitemap.xml" in read(d, "robots.txt")
    idx = read(d, "index.html")
    assert 'og:image" content="https://headcount.example/sub/assets/og.png"' in idx
    assert "summary_large_image" in idx
    dec = read(d, "declare.html")
    assert 'id="issue-link"' in dec and 'data-repo-url="https://github.com/o/r"' in dec
    assert "<h2 id=\"a4\">Maintainer</h2><p>Test Maintainer</p>" in read(d, "about.html")
    assert 'href="https://github.com/o/r/issues"' in read(d, "about.html")
    pr = read(d, "p/priors.html")
    assert "Markdown:" in pr and "https://headcount.example/sub/badge/priors.svg" in pr
    assert '<base href="https://headcount.example/sub/">' in read(d, "404.html")
    assert "Updated</dt><dd>" in pr
    assert ('Contact: <a href="https://x.com/some_one">@some_one on X</a>, or '
            '<a href="https://github.com/o/r/issues">open an issue</a>.') in idx and "before launch" not in idx
    assert ('write to <a href="https://x.com/some_one">@some_one on X</a> or open an issue in '
            '<a href="https://github.com/o/r/issues">the repository</a>') in read(d, "about.html")
    assert '<a href="https://github.com/o/r">Source</a>' in idx and '<a href="https://github.com/o/r">Source</a>' in pr
    _check_external(d, [build.EXPLORER, build.DATA_LICENSE[1], "https://headcount.example/sub/",
                        "https://github.com/o/r", "https://x.com/some_one"])
    assert build.CFG == before                # restored after the build


def test_contact_link_labels():
    saved = dict(build.CFG)
    try:
        for c, want in (("", None),
                        ("hello@example.org", ("mailto:hello@example.org", "hello@example.org")),
                        ("https://x.com/some_one", ("https://x.com/some_one", "@some_one on X")),
                        ("https://example.org/contact", ("https://example.org/contact", "example.org/contact"))):
            build.CFG["contact"] = c
            assert build.contact_link() == want, c
    finally:
        build.CFG.clear()
        build.CFG.update(saved)


def test_site_as_configured(tmp_path):
    """The site as config.json has it: nothing loads from elsewhere and every link out is one we chose."""
    d = str(tmp_path / "dist")
    build.build(d)
    su, repo, cl = build.site_url(), build.repo_url(), build.contact_link()
    _check_external(d, [build.EXPLORER, build.DATA_LICENSE[1]] + [x for x in (su and su + "/", repo, cl and cl[0]) if x])
    assert ("before launch" in read(d, "index.html")) == (not repo and not cl)
    for f in [x for x in files(d) if x.endswith(".html") and x != "og.html"]:
        assert ('<link rel="canonical" href="%s/%s">' % (su, f) in read(d, f)) == bool(su), f
    assert os.path.exists(os.path.join(d, "sitemap.xml")) == bool(su)
    pat = re.compile(r"\b(%s)\b" % "|".join(re.escape(w) for w in BANNED), re.I)
    for f in files(d):
        if not f.endswith(BINARY):
            assert pat.search(read(d, f)) is None, f


def test_og_png_is_copied_not_made(site):
    d, _, _, _ = site
    src = os.path.join(HERE, "assets", "og.png")
    assert os.path.exists(src), "run python capturas.py og.png"
    from PIL import Image
    assert Image.open(src).size == (1200, 630)
    assert open(src, "rb").read() == open(os.path.join(d, "assets", "og.png"), "rb").read()


# ---------------------------------------------------------------- redesign: dot fields, typefaces
FIELD_RE = re.compile(r'<div class="field ([^"]*)" role="img" aria-label="([^"]*)" style="--c:(\d+);--r:(\d+);'
                      r'--u:(\d+)px">(.*?)</div>', re.S)
CELL_RE = re.compile(r'<i class="d-(\w+)" style="grid-area:(\d+)/(\d+)/(\d+)/(\d+)"></i>')


def _fields(h):
    """[(classes, {tone: dots}, columns, rows, unit)] of a page; a dot drawn twice or outside the grid fails."""
    out = []
    for cls, _, c, r, u, body in FIELD_RE.findall(h):
        c, r, u = int(c), int(r), int(u)
        seen, tones = set(), {}
        for tone, r0, c0, r1, c1 in CELL_RE.findall(body):
            r0, c0, r1, c1 = int(r0), int(c0), int(r1), int(c1)
            assert 1 <= r0 < r1 <= r + 1 and 1 <= c0 < c1 <= c + 1, (cls, tone, r0, c0, r1, c1, c, r)
            cells = {(y, x) for y in range(r0, r1) for x in range(c0, c1)}
            assert not (cells & seen), (cls, tone)
            seen |= cells
            tones[tone] = tones.get(tone, 0) + len(cells)
        assert CELL_RE.sub("", body).strip() == "", body[:80]
        out.append((cls.split(), tones, c, r, u))
    return out


def _tones(W, A, T, R):
    return {k: v for k, v in (("pale", W - A), ("team", A - T), ("back", T - R), ("real", R)) if v}


def test_field_blocks_tile_any_run():
    for by in ("col", "row"):
        for lines in (1, 2, 5, 7):
            for runs in ([("a", 3)], [("a", 0), ("b", 9)], [("a", 13), ("b", 1), ("c", 22)], [("a", 7), ("b", 7)],
                         [("a", 1), ("b", 1), ("c", 1), ("d", 30)]):
                cells = {}
                for tone, r0, c0, r1, c1 in build.field_blocks(runs, lines, by):
                    for y in range(r0, r1):
                        for x in range(c0, c1):
                            assert (y, x) not in cells
                            cells[(y, x)] = tone
                order = sorted(cells, key=(lambda k: (k[1], k[0])) if by == "col" else None)
                assert [cells[k] for k in order] == [t for t, k in runs for _ in range(k)], (by, lines, runs)
                assert all((y if by == "col" else x) <= lines for y, x in cells)


def test_home_field_shows_the_totals(site):
    d, sheets, _, totals = site
    h = read(d, "index.html")
    hero = h.split('<section class="hero">')[1].split("</section>")[0]
    want = _tones(totals["wallets"], totals["active_2plus_days"], sum(F["actores_contados"] for F in sheets),
                  totals["real_users"])
    fs = _fields(hero)
    assert [f[0] for f in fs] == [["wide", "total"], ["narrow"]]
    for cls, tones, c, r, u in fs:
        assert tones == want, (cls, tones, want)
        assert c * (5 if "wide" in cls else 1) * u <= (build.FIELD_W if "wide" in cls else build.NARROW_W)
    assert "Small dots: %s wallets" % "{:,}".format(want["team"]) in hero
    og = _fields(read(d, "og.html"))
    assert len(og) == 1 and og[0][1] == want


def test_sheet_fields_show_the_sheet(site):
    d, sheets, _, _ = site
    for F in sheets:
        h = read(d, "p/%s.html" % build.pub(F["slug"]))
        want = _tones(F["actores"], F["actores_2dias"], F["actores_contados"], F["minimo_conservador"])
        fs = _fields(h)
        assert [f[0] for f in fs] == [["wide"], ["narrow"]], F["slug"]
        for cls, tones, c, r, u in fs:
            assert tones == want, (F["slug"], cls, tones, want)
            if "wide" in cls:
                assert c * 6 * u <= build.FIELD_W and u in (1, 2, 3, 4)
            else:
                assert c * u <= build.NARROW_W
        key = h.split('<ul class="key">')[1].split("</ul>")[0]
        assert set(re.findall(r'class="k-(\w+)"', key)) == set(want)


def test_ranking_dots_are_out_of_100(site):
    d, sheets, _, _ = site
    h = read(d, "index.html")
    rows = re.findall(r'<tr data-name="[^"]*">(.*?)</tr>', h, re.S)
    by = {build.pub(F["slug"]): F for F in sheets}
    for row in rows:
        F = by[re.search(r'href="p/([^"]+)\.html"', row).group(1)]
        fs = _fields(row)
        assert [f[0] for f in fs] == [["mix"], ["mix", "strip"]]
        want = {t: k for t, k in build.per100(build.tone_counts(F["actores"], F["actores_2dias"], F["actores_contados"],
                                                                 F["minimo_conservador"])) if k}
        assert sum(want.values()) == 100
        for cls, tones, c, r, u in fs:
            assert tones == want and c * r == 100, (F["slug"], tones, want)
        exact = 100.0 * F["minimo_conservador"] / F["actores"]
        assert abs(want.get("real", 0) - exact) < 1, (F["slug"], want, exact)


def test_typefaces_are_local_and_licensed(site):
    d, _, _, _ = site
    fonts = sorted(os.listdir(os.path.join(d, "assets", "fonts")))
    assert fonts == ["OFL-DM-Mono.txt", "OFL-Jost.txt", "dm-mono-latin-400.woff2", "jost-latin-ext.woff2",
                     "jost-latin.woff2"], fonts
    for f in fonts:
        raw = open(os.path.join(d, "assets", "fonts", f), "rb").read()
        if f.endswith(".woff2"):
            assert raw[:4] == b"wOF2"
        else:
            assert b"SIL OPEN FONT LICENSE Version 1.1" in raw
    css = read(d, "assets/style.css")
    assert css.count("@font-face") == 3 and "font-display:swap" in css


def test_brand_is_readable_and_pages_have_one_h1(site):
    """the wordmark draws its «o» as a dot; as plain text and for a screen reader it is the name, once."""
    d, _, _, _ = site
    name = build.CFG["product_name"]
    for f in [x for x in files(d) if x.endswith(".html")]:
        t = read(d, f)
        marks = re.findall(r'<(a|div) class="brand"([^>]*)>(.*?)</\1>', t)
        assert len(marks) == 1, f
        tag, attrs, inner = marks[0]
        assert re.sub(r"<[^>]+>", "", inner) == name, f
        assert tag == "div" or 'aria-label="%s"' % name in attrs, f
        assert len(re.findall(r"<h1[ >]", t)) == 1, f


def test_prose_uses_typographic_apostrophes(site):
    """our own text; code, addresses and lines quoted from other projects' READMEs keep theirs."""
    from html.parser import HTMLParser

    class Prose(HTMLParser):
        def __init__(self):
            super().__init__()
            self.skip, self.stack, self.bad = 0, [], []

        def handle_starttag(self, tag, attrs):
            quiet = tag in ("script", "style", "pre", "code") or (tag == "td" and "origin" in (dict(attrs).get("class") or ""))
            self.stack.append((tag, quiet))
            self.skip += quiet

        def handle_endtag(self, tag):
            while self.stack:
                t, quiet = self.stack.pop()
                self.skip -= quiet
                if t == tag:
                    break

        def handle_data(self, data):
            if not self.skip and "'" in data:
                self.bad.append(data.strip()[:80])

    d, _, _, _ = site
    for f in [x for x in files(d) if x.endswith(".html")]:
        p = Prose()
        p.feed(read(d, f))
        assert not p.bad, (f, p.bad[:3])

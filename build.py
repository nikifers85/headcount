"""Headcount: static site for the census of the measurement engine (method 0.3).

    python build.py          reads ../motor at the commit in config.json and writes dist/

Every number comes from the engine's sheets (fichas/*.json) and censo/censo.csv at that commit, read with `git show`
(the engine folder is never written). The proof file of each sheet is built with the engine's own function
motor/prueba.py:canonica, loaded from the same commit without changes. No network.
"""
import csv
import html
import io
import json
import os
import re
import shutil
import subprocess
import time
import types

import declaration
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8"))
NAMES = json.load(open(os.path.join(HERE, "names.json"), encoding="utf-8"))      # by public file name
# private.json is not tracked: the public file name of each sheet whose attribution must not be shown
# ("public_slugs") and the names that must not appear on the site or in the repository ("unnamed").
_PRIVATE = os.path.join(HERE, "private.json")
PRIVATE = json.load(open(_PRIVATE, encoding="utf-8")) if os.path.exists(_PRIVATE) else {}
MOTOR = os.path.normpath(os.path.join(HERE, CFG["motor_dir"]))
COMMIT = CFG["motor_commit"]
DIST = os.path.join(HERE, "dist")
EXPLORER = CFG["explorer_address_url"]

CATEGORY = {"hooks y AMM": "Hooks and AMMs", "agentes": "Agents", "vaults": "Vaults",
            "opciones y perps": "Options and perps", "seguridad y riesgo": "Security and risk",
            "lanzamientos y memecoins": "Launches and memecoins"}
FUNDER_CLASS = {"sin identificar": "unidentified", "puente": "bridge", "ninguno": "no visible ETH inflow",
                "operador": "operator", "exchange": "exchange", "contrato conocido": "known contract"}
BRIDGE = {"puente nativo": "native bridge"}
REASON = {"financiador": "same funder", "origen": "same bridge origin", "tanda": "same delivery in one arrival",
          "fila": "fixed order", "llegada sin resolver": "unresolved joint arrival"}
NOT_MEASURED = [("CreateX", "pcaversaccio/createx"), ("Uniswap protocol fees", "Uniswap/protocol-fees")]


# ---------------------------------------------------------------- engine data (read-only, pinned commit)
def git_show(path, binary=False):
    r = subprocess.run(["git", "-C", MOTOR, "show", "%s:%s" % (COMMIT, path)], capture_output=True)
    if r.returncode:
        raise SystemExit("git show %s:%s failed: %s" % (COMMIT, path, r.stderr.decode(errors="replace")))
    return r.stdout if binary else r.stdout.decode("utf-8")


def sheet_paths():
    r = subprocess.run(["git", "-C", MOTOR, "ls-tree", "--name-only", COMMIT, "fichas/"], capture_output=True,
                       text=True, check=True)
    return sorted(p for p in r.stdout.split() if p.endswith(".json"))


def commit_date():
    return subprocess.run(["git", "-C", MOTOR, "log", "-1", "--format=%cs", COMMIT], capture_output=True, text=True,
                          check=True).stdout.strip()


def engine_proof_module():
    """motor/prueba.py from the pinned commit, executed unchanged in its own module."""
    m = types.ModuleType("motor_prueba")
    exec(compile(git_show("motor/prueba.py"), "motor/prueba.py@" + COMMIT, "exec"), m.__dict__)
    return m


def load():
    sheets = [json.loads(git_show(p)) for p in sheet_paths()]
    census = list(csv.DictReader(io.StringIO(git_show("censo/censo.csv"))))
    return sheets, census


# ---------------------------------------------------------------- helpers
E = html.escape


def n(x):
    return "{:,}".format(int(x))


def pub(slug):
    return PRIVATE.get("public_slugs", {}).get(slug, slug)


def short(a):
    return "%s…%s" % (a[:6], a[-4:])


def addr(a, full=False):
    if not a:
        return "—"
    t = a if full else short(a)
    return '<a class="addr" href="%s%s"><code>%s</code></a>' % (EXPLORER, E(a), E(t))


def ymd(ts):
    return time.strftime("%d %b %Y %H:%M", time.gmtime(ts))


def period_text(P):
    return "%s – %s UTC" % (ymd(P["ts_inicio"]), ymd(P["ts_fin"]))


def period_short(P):
    """«16 Nov – 16 Dec 2026» (no hours)."""
    a, b = time.gmtime(P["ts_inicio"]), time.gmtime(P["ts_fin"])
    left = "%d %s" % (a.tm_mday, time.strftime("%b", a))
    if a.tm_year != b.tm_year:
        left += " %d" % a.tm_year
    return "%s – %d %s %d" % (left, b.tm_mday, time.strftime("%b", b), b.tm_year)


def blocks_text(P):
    return "blocks %s – %s" % (n(P["bloque_inicio"]), n(P["bloque_fin"]))


def sample(F):
    return F["muestra"] > 1


def ge(F):
    return "≥" if sample(F) else ""


def name_of(F):
    """names.json; an empty name means: the verified name of the implementation, else «Proxy 0x1234…»."""
    if F.get("_decl"):
        return F["_decl"]["declaration"]["product"]
    v = NAMES[pub(F["slug"])]
    if v:
        return v
    if doubtful(F):   # project not identified: the verified name of the measured contract
        for c in F["contratos_producto"]:
            nm = (F["nombres_verificados"].get(c) or {}).get("nombre")
            if nm:
                return nm
        return "Contract %s…" % F["contratos_producto"][0][:6]
    for c in F["contratos_producto"]:
        for i in (F["nombres_verificados"].get(c) or {}).get("implementaciones") or []:
            if i.get("nombre"):
                return i["nombre"]
    return "Proxy %s…" % F["contratos_producto"][0][:6]


def wallets_were(k):
    return "1 wallet was" if k == 1 else "%s wallets were" % n(k)


def doubtful(F):
    return F["atribucion"]["estado"] == "dudosa"


def source_line(F):
    if F.get("_decl"):
        return "Source: declared by the team"
    if doubtful(F):
        return "Source: verified contract name; project not identified"
    loc = F.get("contratos_localizados") or {}
    if F["pid"].startswith("hook:"):
        return "Source: Uniswap hook list"
    repo = F["proyecto"]
    origins = {o.split(",")[0] for o in F["origen_contratos"].values()
               if re.match(r"^[\w.-]+/[\w.-]+, ", o)}
    if loc and origins and repo not in origins:
        return "Source: GitHub %s (contracts from %s)" % (repo, ", ".join(sorted(origins)))
    return "Source: GitHub %s" % repo


def origin_text(F, c):
    """origin of a contract's attribution, translated; withheld for a doubtful attribution."""
    if doubtful(F):
        return "project not identified"
    o = F["origen_contratos"].get(c, "")
    m = re.match(r"recon/landscape/landscape\.db repo_addr: ([^,]+), ([^,]+), línea «(.*)»?$", o, re.S)
    if m:
        line = re.sub(r"\*\*|~~|`", "", m.group(3).rstrip("»")).strip(" |")
        line = re.sub(r"\s*\|\s*", " | ", line)
        line = line if len(line) <= 90 else line[:89] + "…"
        return "GitHub %s, %s, line “%s”" % (m.group(1), m.group(2), line)
    m = re.match(r"recon/landscape/landscape\.db hooklist: (.+)$", o)
    if m:
        return "Uniswap hook list: %s" % m.group(1)
    m = re.match(r"creado por el factory de Saffron \(([^,]+), ([^,]+), línea (\d+) \(factory (0x[0-9a-f]+)[^)]*\)\); "
                 r"evento (0x[0-9a-f]+) en la tx (0x[0-9a-f]+), bloque (\d+)", o)
    if m:
        return ("created by the factory %s declared in GitHub %s, %s, line %s; creation event %s in tx %s, block %s"
                % (short(m.group(4)), m.group(1), m.group(2), m.group(3), m.group(5), short(m.group(6)),
                   n(m.group(7))))
    m = re.match(r"([\w.-]+/[\w.-]+), ([^,]+), línea (\d+) \((\w+)\)$", o)
    if m:
        return "GitHub %s, %s, line %s (%s)" % m.groups()
    m = re.match(r"recon/landscape/data/manual\.json \(owner, reasignado a mano", o)
    if m:
        return "assigned by hand in the recon data (contract owner)"
    raise SystemExit("untranslated contract origin in %s: %r" % (F["slug"], o))


def token_warning(text):
    m = re.match(r"^(?:responde como (ERC-\d+))?(?:; )?(?:([\d,]+) % de sus logs son Transfer o Approval)?$", text)
    if not m or not (m.group(1) or m.group(2)):
        raise SystemExit("untranslated token warning: %r" % text)
    parts = []
    if m.group(1):
        parts.append("responds as an %s token" % m.group(1))
    if m.group(2):
        parts.append("%s %% of its logs are Transfer or Approval events" % m.group(2).replace(",", "."))
    return "; ".join(parts)


def bridge(b):
    return BRIDGE.get(b, b)


# ---------------------------------------------------------------- per-sheet analysis
def entity_reason(F, e, lista):
    out = []
    for p in e.get("por", []):
        if p == "financiador":
            fe = (e.get("financiadores_efectivos") or [None])[0]
            via_origin = any((lista[a].get("origen") or {}).get("estado") == "resuelto"
                             and (lista[a].get("origen") or {}).get("direccion") == fe
                             and lista[a]["financiador"]["direccion"] != fe for a in e["actores"] if a in lista)
            out.append("origen" if via_origin else "financiador")
        else:
            out.append(p)
    return out


def tandas_split(F):
    """(batches inside an unresolved joint arrival, other batches)."""
    unres = {L["id"] for L in F["llegadas"] if L["sin_resolver"]}
    inside = [t for t in F["tandas"] if t.get("llegada") in unres]
    return inside, [t for t in F["tandas"] if t.get("llegada") not in unres]


def reductions(F):
    """the «What reduced the count» sentences, each only if its figure is above 0, in this order: team, same funder,
    same bridge origin, joint arrival, fixed order, batch (only batches outside unresolved arrivals)."""
    lista = {x["actor"]: x for x in F["lista"]}
    out = []
    det = F["excluidos_equipo_detalle"]
    team_addrs = sorted({m.group(1) for v in F["excluidas_detalle"].values()
                         for m in [re.search(r"financiado por el equipo \((0x[0-9a-f]{40})\)", v)] if m})
    k = det.get("financiado por el equipo")
    if k:
        out.append("%s funded by the team (%s) and %s left out." % (
            wallets_were(k), ", ".join(addr(a) for a in team_addrs), "is" if k == 1 else "are"))
    k = det.get("del equipo")
    if k:
        out.append("%s to the team (a deployer or the current owner of a measured contract) and %s left out." % (
            "1 wallet belongs" if k == 1 else "%s wallets belong" % n(k), "is" if k == 1 else "are"))
    k = det.get("misma entidad que un financiado por el equipo")
    if k:
        out.append("%s a funder with a team-funded wallet and %s left out." % (
            "1 wallet shares" if k == 1 else "%s wallets share" % n(k), "is" if k == 1 else "are"))
    fund, orig = [], []
    for e in F["entidades_usuarios"]:
        if len(e["actores"]) < 2:
            continue
        rs = entity_reason(F, e, lista)
        if "financiador" in rs:
            fund.append(e)
        elif "origen" in rs:
            orig.append(e)
    if fund:
        big = max(fund, key=lambda e: (len(e["actores"]), e["id"]))
        out.append("%s wallets share a funder with other wallets here and count as %s. Largest group: %s funded %s "
                   "wallets." % (n(sum(len(e["actores"]) for e in fund)), n(len(fund)),
                                 addr(big["financiadores_efectivos"][0]), n(len(big["actores"]))))
    if orig:
        out.append("%s wallets were bridged in from an address that also bridged funds to other wallets here. Each "
                   "origin counts once." % n(sum(len(e["actores"]) for e in orig)))
    unres = [L for L in F["llegadas"] if L["sin_resolver"]]
    if F["actores_en_llegadas_sin_resolver"] and unres:
        big = max(unres, key=lambda L: (len(L["sin_resolver"]), -L["desde"]))
        med = big["evidencia"]["mediana_segundos_entre_financiaciones"]
        vias = sorted({bridge(L["via"]) for L in unres})
        mins = (big["hasta"] - big["desde"]) / 60
        tail = "%s wallets in %s minutes" % (n(len(big["actores"])), n(round(mins)))
        if med is not None and med < 60:
            tail += ", one every %d seconds" % round(med)
        out.append("%s wallets arrived through %s within 60 minutes of each other and their origin cannot be "
                   "resolved. Each arrival counts once. Largest arrival: %s." % (
                       n(F["actores_en_llegadas_sin_resolver"]), " and ".join(vias), tail))
    if F["actores_en_filas"]:
        out.append("%s wallets use the product one after another, in the same order, on two or more days, and count "
                   "as %s." % (n(F["actores_en_filas"]), n(len(F["filas"]))))
    _, other = tandas_split(F)
    if other:
        out.append("%s wallets received identical deliveries in the same arrival and count as %s." % (
            n(sum(len(t["actores"]) for t in other)), n(len(other))))
    return out


def closing_line(F):
    return "From %s%s wallets to %s%s real users." % (ge(F), n(F["actores_contados"]), ge(F),
                                                      n(F["minimo_conservador"]))


def upper_text(F):
    if F["usuarios_reales"] == F["minimo_conservador"]:
        return None
    inside, _ = tandas_split(F)
    if inside:
        return ("Upper figure: %s%s. It merges only the wallets that received identical deliveries (%s wallets count "
                "as %s), not whole arrivals." % (ge(F), n(F["usuarios_reales"]),
                                                n(sum(len(t["actores"]) for t in inside)), n(len(inside))))
    return "Upper figure: %s%s. It counts every wallet of an unresolved joint arrival on its own." % (
        ge(F), n(F["usuarios_reales"]))


def evidence(F):
    lista = {x["actor"]: x for x in F["lista"]}
    ent_min = {a: e for e in F["entidades_minimo"] for a in e["actores"]}
    wallets = []
    for a in sorted(lista):
        x = lista[a]
        f = x["financiador"]
        o = x.get("origen") or {}
        st = ("no bridge" if not o else "self-bridged (resolved to the same address)" if o.get("propio")
              else "resolved" if o.get("estado") == "resuelto" else "unresolved")
        e = ent_min.get(a)
        rs = [REASON[r] for r in entity_reason(F, e, lista)] if e and len(e["actores"]) > 1 else []
        wallets.append({"wallet": a, "days": len(x["dias"]),
                        "funder": {"address": f["direccion"], "class": FUNDER_CLASS.get(f["clase"], f["clase"]),
                                   "name": bridge(f["nombre"]) if f.get("nombre") else None},
                        "bridge_origin": None if not o else {"bridge": bridge(o["puente"]), "status": st},
                        "entity_minimum": e["id"] if e else None,
                        "grouped_by": rs or ["not grouped"]})
    team = [{"entity": k, "reason": "team member" if "es del equipo" in v else "funded by the team",
             "team_address": (re.search(r"\((0x[0-9a-f]{40})\)", v) or [None, None])[1]}
            for k, v in sorted(F["excluidas_detalle"].items())]
    return {"product": name_of(F), "page": "p/%s.html" % pub(F["slug"]), "method": F["metodo"], "chain_id": 4663,
            "blocks": [F["periodo"]["bloque_inicio"], F["periodo"]["bloque_fin"]], "proof_hash": F["hash_prueba"],
            "note": ("Wallets active on 2 or more UTC days in the period that count towards the figures. Wallets "
                     "excluded as team appear only as excluded entities, without their members."),
            "wallets": wallets, "team_excluded_entities": team}


# ---------------------------------------------------------------- HTML
# brand: the first «o» of the name is drawn as a dot of the census (a real user)
def brand_html():
    """the wordmark: its first «o» is drawn as a dot and stays in the text, so the name reads whole as plain text."""
    name = CFG["product_name"]
    i = name.find("o")
    if i < 0:
        return '<i class="o" aria-hidden="true"></i> %s' % E(name)
    return '%s<i class="o"><span class="sr">o</span></i>%s' % (E(name[:i]), E(name[i + 1:]))


FAVICON = ("data:image/svg+xml," + quote('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
                                         '<circle cx="12" cy="12" r="10" fill="#2A39F0"/></svg>', safe=":/=,. "))

# ---------------------------------------------------------------- dot fields
# One dot is one wallet. Tones, in fill order: seen on one day, left out as team, came back and grouped with others,
# real users. The dots of a field are the same sheet numbers as the figures printed under it.
TONE_TEXT = {"pale": "seen on one day", "team": "team, left out", "back": "came back, grouped with others",
             "real": "real users"}
FIELD_W, FIELD_H, NARROW_W = 1218, 216, 288   # px: widest field at full size, tallest field, width on a phone
TOTAL_COLS = 243                              # the field of the whole census: 243 columns of 5 px


def tone_counts(W, A, T, R):
    """wallets, active on 2+ days, not funded by the team, real users -> dots per tone (they add up to W)."""
    return [("pale", W - A), ("team", A - T), ("back", T - R), ("real", R)]


def field_blocks(runs, lines, by="col"):
    """Rectangles that tile the runs when the cells are filled column by column, `lines` cells per column, or with
    by="row" row by row, `lines` cells per row. Returns [(tone, row0, col0, row1, col1)], 1-based grid lines."""
    out, s = [], 0
    for tone, k in runs:
        a, e = s, s + k
        if a < e and a % lines:                        # the rest of a started line
            b = min(e, (a // lines + 1) * lines)
            out.append((tone, a // lines, a % lines, a // lines + 1, a % lines + b - a))
            a = b
        if e // lines > a // lines:                    # whole lines
            out.append((tone, a // lines, 0, e // lines, lines))
            a = e // lines * lines
        if a < e:                                      # the start of the last line
            out.append((tone, a // lines, 0, a // lines + 1, e - a))
        s = e
    if by == "col":
        return [(t, c0 + 1, l0 + 1, c1 + 1, l1 + 1) for t, l0, c0, l1, c1 in out]
    return [(t, l0 + 1, c0 + 1, l1 + 1, c1 + 1) for t, l0, c0, l1, c1 in out]


def wide_shape(total):
    """(cells per column, unit) of the wide field: about 8 times as wide as tall, with the largest dots that fit.
    The dot pitch is 6 * unit px at full size (style.css steps it down to 5, 4 and 3 * unit on narrower screens)."""
    aspect = max(1, round((total / 8) ** 0.5))
    for unit in (4, 3, 2, 1):
        lines = max(aspect, -(-total // (FIELD_W // (6 * unit))))
        if lines * 6 * unit <= FIELD_H:
            return lines, unit
    return max(aspect, -(-total // (FIELD_W // 6))), 1


def narrow_shape(total):
    """(cells per row, dot pitch in px) of the phone field, filled row by row."""
    for p in (24, 18, 12, 6, 3):
        if p == 3 or -(-total // (NARROW_W // p)) * p <= NARROW_W:
            return NARROW_W // p, p


def field_html(counts, lines, unit, by, cls, label):
    total = sum(k for _, k in counts)
    other = max(1, -(-total // lines))
    cols, rows = (other, lines) if by == "col" else (lines, other)
    cells = "".join('<i class="d-%s" style="grid-area:%d/%d/%d/%d"></i>' % b for b in field_blocks(counts, lines, by))
    return '<div class="field %s" role="img" aria-label="%s" style="--c:%d;--r:%d;--u:%dpx">%s</div>' % (
        cls, E(label), cols, rows, unit, cells)


def fields(counts, label, census=False):
    """the same dots twice: a wide field and a narrow one for phones (style.css shows one of them).
    census: the field of the whole census, TOTAL_COLS columns wide."""
    total = sum(k for _, k in counts)
    if not total:
        return ""
    wl, wu = (-(-total // TOTAL_COLS), 1) if census else wide_shape(total)
    nl, npx = narrow_shape(total)
    return (field_html(counts, wl, wu, "col", "wide total" if census else "wide", label)
            + field_html(counts, nl, npx, "row", "narrow", label))


def field_label(counts, what="wallet", pre=""):
    c = dict(counts)
    return ("%s%s dots, one for each %s: %s seen on one day, %s left out as team wallets, %s that came back and are "
            "grouped with others, %s real users." % (pre, n(sum(c.values())), what, n(c["pale"]), n(c["team"]),
                                                     n(c["back"]), n(c["real"])))


def field_key(counts=None):
    """the tones of a field, the most important first; only the tones that appear in it."""
    return '<ul class="key">%s</ul>' % "".join(
        '<li class="k-%s">%s</li>' % (t, TONE_TEXT[t]) for t in ("real", "back", "team", "pale")
        if counts is None or dict(counts)[t])


def per100(counts):
    """the tones as whole dots out of 100 (largest remainders), in the same order."""
    total = sum(k for _, k in counts)
    if not total:
        return [(t, 0) for t, _ in counts]
    raw = [100.0 * k / total for _, k in counts]
    out = [int(v) for v in raw]
    for i in sorted(range(len(raw)), key=lambda i: (int(raw[i]) - raw[i], i))[:100 - sum(out)]:
        out[i] += 1
    return [(t, v) for (t, _), v in zip(counts, out)]


def mix_html(F, lines=5):
    """a sheet's wallets as 100 dots: `lines` cells per column."""
    c = per100(tone_counts(F["actores"], F["actores_2dias"], F["actores_contados"], F["minimo_conservador"]))
    d = dict(c)
    label = ("Of every 100 wallets: %d real users, %d that came back and are grouped with others, %d left out as team, "
             "%d seen on one day." % (d["real"], d["back"], d["team"], d["pale"]))
    return field_html(c, lines, 1, "col", "mix strip" if lines == 2 else "mix", label)


# pictograms of the four steps (240 x 84). Rings are wallets not yet classified; the tones are those of the fields.
PICTOS = (
    # 1. the real sender: one wallet calls the contract, two go through a relayer
    '<svg viewBox="0 0 240 84" aria-hidden="true" focusable="false">'
    '<path class="pg-l" d="M18 14 196 34M18 42 100 56M18 70 100 58M122 56 196 46"/>'
    '<circle class="pg-h" cx="12" cy="14" r="6"/><circle class="pg-h" cx="12" cy="42" r="6"/>'
    '<circle class="pg-h" cx="12" cy="70" r="6"/><circle class="pg-h" cx="111" cy="57" r="11"/>'
    '<rect class="pg-h" x="196" y="28" width="24" height="24"/>'
    '<text class="pg-t" x="111" y="84" text-anchor="middle">relayer</text>'
    '<text class="pg-t" x="208" y="70" text-anchor="middle">contract</text></svg>',
    # 2. repeat use: seven days, three wallets; the one seen on a single day stays pale
    '<svg viewBox="0 0 240 84" aria-hidden="true" focusable="false">'
    '<path class="pg-l" d="M4 14H236M4 42H236M4 70H236"/>'
    '<circle class="pg-pale" cx="92" cy="14" r="6"/>'
    '<circle class="pg-back" cx="24" cy="42" r="6"/><circle class="pg-back" cx="126" cy="42" r="6"/>'
    '<circle class="pg-back" cx="160" cy="42" r="6"/>'
    '<circle class="pg-back" cx="58" cy="70" r="6"/><circle class="pg-back" cx="194" cy="70" r="6"/></svg>',
    # 3. grouping: one funder, five wallets, one real user
    '<svg viewBox="0 0 240 84" aria-hidden="true" focusable="false">'
    '<path class="pg-l" d="M20 42 104 10M20 42 104 26M20 42H104M20 42 104 58M20 42 104 74'
    'M116 10 214 42M116 26 214 42M116 42H214M116 58 214 42M116 74 214 42"/>'
    '<circle class="pg-h" cx="13" cy="42" r="7"/>'
    '<circle class="pg-back" cx="110" cy="10" r="6"/><circle class="pg-back" cx="110" cy="26" r="6"/>'
    '<circle class="pg-back" cx="110" cy="42" r="6"/><circle class="pg-back" cx="110" cy="58" r="6"/>'
    '<circle class="pg-back" cx="110" cy="74" r="6"/><circle class="pg-real" cx="224" cy="42" r="10"/></svg>',
    # 4. the team: the wallets funded by the deployer or the owner shrink to specks; the others count
    '<svg viewBox="0 0 240 84" aria-hidden="true" focusable="false">'
    '<path class="pg-l" d="M28 42 106 14M28 42H106M28 42 106 70"/>'
    '<rect class="pg-h" x="4" y="30" width="24" height="24"/>'
    '<circle class="pg-team" cx="110" cy="14" r="2.5"/><circle class="pg-team" cx="110" cy="42" r="2.5"/>'
    '<circle class="pg-team" cx="110" cy="70" r="2.5"/>'
    '<circle class="pg-real" cx="176" cy="42" r="8"/><circle class="pg-real" cx="202" cy="42" r="8"/>'
    '<circle class="pg-real" cx="228" cy="42" r="8"/></svg>')


def site_url():
    return (CFG.get("site_url") or "").rstrip("/")


def repo_url():
    return (CFG.get("repo_url") or "").rstrip("/")


DATA_LICENSE = ("CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/")


def contact_link():
    """(href, label) of the contact in config.json; None when it is empty. An X profile reads as a handle."""
    c = (CFG.get("contact") or "").strip()
    if not c:
        return None
    href = c if re.match(r"^(mailto:|https://)", c) else "mailto:" + c
    m = re.match(r"^https://(?:www\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})/?$", href)
    return href, ("@%s on X" % m.group(1) if m else re.sub(r"^(mailto:|https://)", "", href))


def page(title, body, depth=0, desc="", path="index.html", noindex=False, scripts=("app.js",), kind="doc"):
    """path: the page's path from the site root (for og:url and the sitemap)."""
    up = "../" * depth
    su = site_url()
    meta = ['<meta property="og:type" content="website">',
            '<meta property="og:site_name" content="%s">' % E(CFG["product_name"]),
            '<meta property="og:title" content="%s">' % E(title),
            '<meta property="og:description" content="%s">' % E(desc),
            '<meta name="twitter:title" content="%s">' % E(title),
            '<meta name="twitter:description" content="%s">' % E(desc)]
    if su:
        meta += ['<meta property="og:url" content="%s/%s">' % (E(su), E(path)),
                 '<meta property="og:image" content="%s/assets/og.png">' % E(su),
                 '<meta property="og:image:width" content="1200">', '<meta property="og:image:height" content="630">',
                 '<meta name="twitter:card" content="summary_large_image">',
                 '<meta name="twitter:image" content="%s/assets/og.png">' % E(su),
                 '<link rel="canonical" href="%s/%s">' % (E(su), E(path))]
    else:
        meta.append('<meta name="twitter:card" content="summary">')
    if noindex:
        meta.append('<meta name="robots" content="noindex">')
    return """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%s</title>
<meta name="description" content="%s">
<meta name="referrer" content="no-referrer">
%s
<link rel="icon" href="%s">
<link rel="stylesheet" href="%sassets/style.css">
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="top"><div class="wrap">
<a class="brand" href="%sindex.html" aria-label="%s">%s</a>
<nav aria-label="Main"><a href="%sindex.html#ranking">Ranking</a><a href="%smethod.html">Method</a><a href="%sdeclare.html">Declare</a><a href="%sindex.html#data">Data</a></nav>
</div></header>
<main id="main" class="wrap %s">
%s
</main>
<footer class="foot"><div class="wrap">%s</div></footer>
%s
</body>
</html>
""" % (E(title), E(desc), "\n".join(meta), E(FAVICON), up, up, E(CFG["product_name"]), brand_html(),
       up, up, up, up, kind, body,
       FOOTER.replace("{up}", up),
       "\n".join('<script src="%sassets/%s" defer></script>' % (up, x) for x in scripts))


def declared(F):
    return F.get("_decl")


VIA = {"signature": "signed by the deployer or owner", "repository": "published in the project's repository"}


def chips(F):
    c = []
    if declared(F):
        c.append('<span class="chip decl">declared by the team</span>')
    elif doubtful(F):
        c.append('<span class="chip warn">project unknown</span>')
    else:
        c.append('<span class="chip">attribution unconfirmed</span>')
    if sample(F):
        c.append('<span class="chip">sample</span>')
    return " ".join(c)


def category(F):
    return CATEGORY.get(F["categoria"]) if F.get("categoria") else None


def subline(F):
    return ", ".join(x for x in (category(F), source_line(F).replace("Source: ", "")) if x)


def kept(F):
    return F["minimo_conservador"] / F["actores_2dias"] if F["actores_2dias"] else 0


def ranking_table(rows):
    head = [("rank", "#", "num"), ("name", "Product", "text"), ("wallets", "Wallets", "num"),
            ("active", "Active 2+ days", "num"), ("real", "Real users", "num"), ("mix", "Per 100 wallets", "num"),
            ("share", "Kept", "num"),
            ("tx", "Transactions", "num"), ("proof", "Proof", "text")]
    th = "".join('<th scope="col" data-key="%s" data-type="%s"%s>%s</th>' % (
        k, t, ' aria-sort="descending"' if k == "real" else "", lab) for k, lab, t in head)
    body = []
    for i, F in enumerate(rows, 1):
        share = kept(F)
        body.append(
            '<tr data-name="%s">'
            '<td class="c-rank num" data-label="#" data-v="%d">%d</td>'
            '<th class="c-name" scope="row" data-label="Product" data-rank="%d" data-v="%s">'
            '<a href="p/%s.html">%s</a>%s<span class="sub">%s</span></th>'
            '<td class="c-w num" data-label="Wallets" data-v="%d">%s%s</td>'
            '<td class="c-a num" data-label="Active 2+ days" data-v="%d">%s%s</td>'
            '<td class="c-real num" data-label="Real users" data-v="%d">%s%s</td>'
            '<td class="c-mix" data-label="Per 100 wallets" data-v="%.6f">%s</td>'
            '<td class="c-kept num" data-label="Kept" data-v="%.6f"><span class="pct">%d%%</span></td>'
            '<td class="c-tx num" data-label="Transactions" data-v="%d">%s</td>'
            '<td class="c-proof" data-label="Proof" data-v="%s"><a href="p/%s.html#proof"><code>%s</code></a></td>'
            '<td class="c-m">%s%s%s wallets, %s%s active on 2+ days, %d%% kept</td></tr>' % (
                E(name_of(F).lower()), i, i, i, E(name_of(F).lower()), pub(F["slug"]), E(name_of(F)),
                ' <span class="chip small">sample</span>' if sample(F) else "", E(subline(F)),
                F["actores"], ge(F), n(F["actores"]), F["actores_2dias"], ge(F), n(F["actores_2dias"]),
                F["minimo_conservador"], ge(F), n(F["minimo_conservador"]),
                F["minimo_conservador"] / F["actores"] if F["actores"] else 0, mix_html(F), share, round(100 * share),
                F["transacciones"], n(F["transacciones"]), F["hash_prueba"], pub(F["slug"]),
                E(F["hash_prueba"][:10] + "…"),
                mix_html(F, 2), ge(F), n(F["actores"]), ge(F), n(F["actores_2dias"]), round(100 * share)))
    return ('<table class="rank" id="rank-table"><caption class="sr">Products ranked by real users. '
            '“Kept” is the share of wallets active on 2+ days that remain as real users.</caption>'
            '<thead><tr>%s</tr></thead><tbody>%s</tbody></table>' % (th, "".join(body)))


def funnel_rows(rows):
    """[(label, value, tone, prefix)]: the figures under a field; the tone class draws the dots each one covers."""
    return "".join('<li class="%s"><div class="f-num">%s%s</div><div class="f-body"><span class="f-lab">%s</span>'
                   '</div></li>' % (tone, pre, n(v), E(lab)) for lab, v, tone, pre in rows)


def index_page(sheets, totals, P):
    ranked = sorted(sheets, key=lambda F: (-F["minimo_conservador"], -F["actores_2dias"], name_of(F).lower()))
    main = [F for F in ranked if F["minimo_conservador"] >= 10]
    few = [F for F in ranked if F["minimo_conservador"] < 10]
    W, A, R = totals["wallets"], totals["active_2plus_days"], totals["real_users"]
    counts = tone_counts(W, A, sum(F["actores_contados"] for F in sheets), R)
    team = dict(counts)["team"]
    funnel = funnel_rows([("wallets used these products", W, "t1", ""),
                          ("came back on a second day", A, "t2", ""),
                          ("real users, after grouping wallets that belong together", R, "acc", "")])
    hundred = ("Of every 100 wallets that touch a product, %d come back on a second day and %d are real users."
               % (round(100 * A / W), round(100 * R / W)))
    steps = [
        ("Find the real sender.", "Every transaction that touches the product’s contracts, including those sent "
                                  "through ERC-4337 bundlers and relayers."),
        ("Keep repeat use.", "Only wallets active on two or more days in the period."),
        ("Group wallets that belong together.", "Same funder, same bridge origin, funded in the same batch, or "
                                                "operating in a fixed order."),
        ("Leave the team out.", "Wallets funded by the deployer or the owner don’t count.")]
    cl, repo = contact_link(), repo_url()
    if cl and repo:
        contact_html = ('<p>Contact: <a href="%s">%s</a>, or <a href="%s/issues">open an issue</a>.</p>'
                        % (E(cl[0]), E(cl[1]), E(repo)))
    elif cl:
        contact_html = '<p>Contact: <a href="%s">%s</a></p>' % (E(cl[0]), E(cl[1]))
    elif repo:
        contact_html = '<p>Contact: <a href="%s/issues">open an issue in the repository</a>.</p>' % E(repo)
    else:
        contact_html = "<p>Contact details will be added before launch.</p>"
    few_list = "".join('<li><a href="p/%s.html">%s</a> <span class="muted">%s real users, %s wallets</span></li>' % (
        pub(F["slug"]), E(name_of(F)), n(F["minimo_conservador"]), n(F["actores"])) for F in few)
    nm = "".join("<li>%s <span class=\"muted\">(GitHub %s)</span></li>" % (E(a), E(b)) for a, b in NOT_MEASURED)
    nxt = ""
    if CFG.get("whats_next"):
        nxt = ('<section aria-labelledby="next"><h2 id="next">What’s next</h2><p>Milestone payments in USDG. A funder '
               'locks USDG against a headcount target for a product. When the measured headcount reaches the target '
               'and the challenge window closes, the vault releases the payment.</p><p>In development.</p></section>')
    body = """
<section class="hero">
<div class="hero-text">
<h1><span>Wallets are cheap.</span> <span>Real users aren’t.</span></h1>
<p class="lede">Headcount measures how many real users an on-chain product has. First census: %s products on Robinhood Chain, %s.</p>
</div>
<div class="hero-fig">
<div class="census">
%s
<ol class="funnel big-funnel" style="--split:%.2f%%">%s</ol>
</div>
<p class="per100">%s</p>
<p class="note">Each dot is one wallet.%s Totals add up per-product figures. A wallet that uses two products counts in both.</p>
</div>
</section>
<section class="how" aria-labelledby="how"><h2 id="how">How it’s counted</h2>
<ol class="steps">%s</ol>
<p class="how-end">What remains is the headcount: a conservative minimum, published with a proof hash. <a href="method.html">Read the method</a>.</p>
</section>
<section id="ranking" class="ranking" aria-labelledby="rank-h">
<div class="rank-head"><h2 id="rank-h">Ranking</h2>
<div class="tools" hidden><label for="q">Search by name</label><input id="q" type="search" autocomplete="off"></div></div>
<div class="rank-key"><span>Per 100 wallets:</span>%s</div>
%s
<details class="few"><summary>Fewer than 10 real users in the period (%d)</summary><ul>%s</ul></details>
<h3>Not measured: generic infrastructure</h3><ul class="plain">%s</ul>
</section>
<div class="closing">
<section aria-labelledby="yours"><h2 id="yours">Is this your product?</h2>
<p>Attributions come from public repositories and the Uniswap hook list, and stay unconfirmed until the team declares its contracts. If an entry is wrong or incomplete, tell us and we will measure it again.</p>
<p><a class="btn" href="declare.html">Declare your contracts</a></p>
%s
</section>
%s
<section id="data" aria-labelledby="data-h"><h2 id="data-h">Data</h2>
<p>Every figure on this site, as files: <a href="data/census.json">census.json</a> and <a href="data/census.csv">census.csv</a>. Each product page links its evidence file (wallets active on 2+ days, their funders and groups) and its proof file.</p>
<p>Free to reuse under <a href="%s">%s</a>, citing Headcount as the source.</p>
</section>
</div>
""" % (n(totals["products"]), E(period_short(P)), fields(counts, field_label(counts), census=True),
       100.0 * (W - R) / W, funnel,
       E(hundred),
       (" Small dots: %s wallets that belong to a team or were funded by one, left out." % n(team)) if team else "",
       "".join('<li>%s<span class="step-n" aria-hidden="true">%d</span><strong>%s</strong> <span class="step-t">%s</span></li>' % (
           PICTOS[i - 1], i, E(a), E(b)) for i, (a, b) in enumerate(steps, 1)),
       field_key(), ranking_table(main), len(few), few_list, nm, contact_html, nxt, DATA_LICENSE[1], DATA_LICENSE[0])
    return page(CFG["product_name"] + " — real users of on-chain products", body, path="index.html", kind="home",
                desc="Wallets are cheap. Real users aren’t. %s real users across %d products on Robinhood Chain, %s." % (
                    n(R), totals["products"], period_short(P)))


def contract_row(F, c, role, logs):
    nv = F["nombres_verificados"].get(c)
    if nv is None and role != "product":
        vn = '<span class="muted">not checked (token or pool contracts are not looked up)</span>'
    elif nv is None:
        vn = '<span class="muted">not checked (under 100 logs)</span>'
    elif nv.get("nombre"):
        vn = E(nv["nombre"]) + "".join(", implementation %s" % E(i["nombre"])
                                       for i in nv.get("implementaciones", []) if i.get("nombre"))
    else:
        vn = '<span class="muted">not verified</span>'
    return ('<tr><td data-label="Address">%s</td><td data-label="Role">%s</td>'
            '<td data-label="Logs" class="num">%s</td><td data-label="Verified name">%s</td>'
            '<td data-label="Attribution origin" class="origin">%s</td></tr>' % (
                addr(c), role, n(logs.get(c) or 0), vn, E(origin_text(F, c))))


CONTRACT_HEAD = ('<thead><tr><th scope="col">Address</th><th scope="col">Role</th><th scope="col" class="num">Logs'
                 '</th><th scope="col">Verified name</th><th scope="col">Attribution origin</th></tr></thead>')


def sheet_page(F):
    W, A, T, R = F["actores"], F["actores_2dias"], F["actores_contados"], F["minimo_conservador"]
    cat = category(F)
    funnel = funnel_rows([("Wallets", W, "t1", ge(F)), ("Active on 2+ days", A, "t2", ge(F)),
                          ("Not funded by the team", T, "t3", ge(F)), ("Real users", R, "acc", ge(F))])
    counts = tone_counts(W, A, T, R)
    dots = fields(counts, field_label(counts, "wallet measured in the sample" if sample(F) else "wallet"))
    up = upper_text(F)
    upper = '<p class="upper">%s</p>' % E(up) if up else ""
    if A == 0:
        reasons_html = ('<section aria-labelledby="r"><h2 id="r">What reduced the count</h2>'
                        '<p>No wallet used these contracts on two or more days in the period.</p></section>')
        funds_html = ""
    else:
        red = reductions(F)
        lst = ("<ul class=\"reasons\">%s</ul>" % "".join("<li>%s</li>" % x for x in red)) if red else \
            "<p>Nothing reduced the count beyond the two-day rule: each remaining wallet counts as one real user.</p>"
        reasons_html = ('<section aria-labelledby="r"><h2 id="r">What reduced the count</h2>%s'
                        '<p class="closing-line">%s</p></section>' % (lst, E(closing_line(F))))
        cls = sorted(F["clases_financiador"].items(), key=lambda kv: (-kv[1], kv[0]))
        cls_html = "".join("<tr><th scope=\"row\">%s</th><td class=\"num\">%s</td></tr>" % (
            E(FUNDER_CLASS.get(k, k)), n(v)) for k, v in cls)
        obp = {}
        for x in F["lista"]:  # counted wallets, the same set as the class table (the sheet's origen_por_puente
            o = x.get("origen")  # also includes some team-excluded wallets)
            if o:
                v = obp.setdefault(o["puente"], {"actores": 0, "resueltos": 0, "propio": 0})
                v["actores"] += 1
                v["resueltos"] += o.get("estado") == "resuelto"
                v["propio"] += bool(o.get("propio"))
        br = sorted(obp.items(), key=lambda kv: (-kv[1]["actores"], kv[0]))
        br_html = "".join("<tr><th scope=\"row\">%s</th><td class=\"num\">%s</td><td class=\"num\">%s</td>"
                          "<td class=\"num\">%s</td></tr>" % (E(bridge(k)), n(v["actores"]), n(v["resueltos"]),
                                                               n(v["propio"])) for k, v in br)
        bridge_tbl = ('<table><caption>Bridge origin of the wallets that count</caption><thead><tr><th scope="col">'
                      'Bridge</th><th scope="col" class="num">Wallets</th><th scope="col" class="num">Resolved</th>'
                      '<th scope="col" class="num">Self-bridged</th></tr></thead><tbody>%s</tbody></table>' % br_html) \
            if br_html else "<p>No wallet was funded through a bridge.</p>"
        funds_html = ('<section aria-labelledby="src"><h2 id="src">Where the funds came from</h2><div class="two">'
                      '<table><caption>Funder class of the wallets that count</caption><thead><tr><th scope="col">'
                      'Class</th><th scope="col" class="num">Wallets</th></tr></thead><tbody>%s</tbody></table>%s'
                      '</div></section>' % (cls_html, bridge_tbl))
    many, few = [], []
    for role, cs, logs in (("product", F["contratos_producto"], F["logs_producto_por_contrato"]),
                           ("token or pool", F["contratos_token"], F["logs_token_por_contrato"])):
        for c in sorted(cs, key=lambda c: (-(logs.get(c) or 0), c)):
            (many if (logs.get(c) or 0) >= 100 else few).append(contract_row(F, c, role, logs))
    contracts = ""
    if many:
        contracts += '<table class="contracts">%s<tbody>%s</tbody></table>' % (CONTRACT_HEAD, "".join(many))
    if few:
        contracts += ('<details class="more"><summary>Show %d contract%s with fewer than 100 logs</summary>'
                      '<table class="contracts">%s<tbody>%s</tbody></table></details>' % (
                          len(few), "" if len(few) == 1 else "s", CONTRACT_HEAD, "".join(few)))
    warn = []
    if sample(F):
        warn.append("Sample: %s of %s transactions measured (a transaction is kept when its hash modulo %d is 0). "
                    "Figures are minimums." % (n(F["transacciones_medidas"]), n(F["transacciones"]), F["muestra"]))
    for c, t in sorted(F["avisos_token"].items()):
        warn.append("Contract %s: %s." % (addr(c), E(token_warning(t))))
    unnamed = [c for c, v in F["nombres_verificados"].items() if not (v or {}).get("nombre")]
    if unnamed:
        warn.append("Product contracts with 100 logs or more and no verified source code on Blockscout: %s." %
                    ", ".join(addr(c) for c in unnamed))
    warn_html = ('<section aria-labelledby="w"><h2 id="w">Notes</h2><ul>%s</ul></section>' % "".join(
        "<li>%s</li>" % w for w in warn)) if warn else ""
    P = F["periodo"]
    s = pub(F["slug"])
    nm = name_of(F)
    body = """
<p class="crumb"><a href="../index.html#ranking">Ranking</a></p>
<div class="sheet-head">
<div class="sheet-id">
<h1 class="name%s">%s</h1>
<p class="source">%s</p>
<p class="meta">%s%s <span>%s</span></p>
%s
</div>
<div class="sheet-fig"><div class="headline"><div class="big">%s%s</div><p>Real users</p></div>
%s</div>
</div>
<section class="wide" aria-labelledby="f"><h2 id="f">From wallets to real users</h2>
%s%s
<ol class="funnel">%s</ol></section>
%s
%s
<section aria-labelledby="c"><h2 id="c">Contracts measured</h2>%s</section>
%s
%s
<section id="proof" aria-labelledby="p"><h2 id="p">Proof</h2>
<dl class="proof"><dt>Method</dt><dd>%s</dd><dt>Chain</dt><dd>Robinhood Chain (4663)</dd><dt>Period</dt><dd>%s</dd><dt>Blocks</dt><dd>%s – %s</dd><dt>Hash</dt><dd><code class="hash">%s</code></dd><dt>Updated</dt><dd>%s</dd></dl>
<p>keccak256 of the proof file equals this hash.</p>
<p><a href="../data/%s.proof.json" download>Proof file</a> and <a href="../data/%s.evidence.json" download>evidence file</a></p>
</section>
""" % (" long" if len(nm) > 20 else "", E(nm), E(source_line(F)), ("<span>%s</span> " % E(cat)) if cat else "",
       chips(F), E(period_short(P)), declaration_html(F), ge(F), n(R), upper, dots, field_key(counts) if dots else "",
       funnel, reasons_html, funds_html, contracts, warn_html,
       badge_block(F), E(F["metodo"]), E(period_text(P)), n(P["bloque_inicio"]), n(P["bloque_fin"]),
       E(F["hash_prueba"]), E(F["_updated"]), s, s)
    return page("%s — %s" % (name_of(F), CFG["product_name"]), body, depth=1, path="p/%s.html" % s, kind="doc sheet",
                desc="%s%s real users of %s on Robinhood Chain, %s. Method 0.3, with a proof hash." % (
                    ge(F), n(R), name_of(F), period_short(P)))


def declaration_html(F):
    D = declared(F)
    if not D:
        return ""
    d = D["declaration"]
    links = [(lab, d["links"][k]) for k, lab in (("site", "Website"), ("x", "X"), ("repo", "Repository")) if d["links"][k]]
    return ('<p class="declared">Declared by the team on %s, %s.%s</p>' % (
        E(d["date"]), E(VIA[D["via"]]),
        (" " + ", ".join('<a href="%s" rel="nofollow noopener">%s</a>' % (E(u), E(lab)) for lab, u in links))
        if links else ""))


# ---------------------------------------------------------------- badges
BADGE_MIN = 10


def _text_width(t):
    """approximate width at 11px of a sans-serif face; the text is drawn with textLength, so it always fits."""
    w = 0.0
    for ch in t:
        w += 3.3 if ch in "il.,:;'|!" else 3.6 if ch == " " else 4.6 if ch in "frtjI()" else 8.2 if ch in "mwMW≥" \
            else 7.6 if ch.isupper() else 6.6
    return round(w, 1)


def badge_label(F):
    return "%s%s real users" % (ge(F), n(F["minimo_conservador"]))


def badge_svg(F):
    left, right = "headcount", badge_label(F)
    lw, rw = _text_width(left), _text_width(right)
    a, b = lw + 12, rw + 12
    title = "headcount: %s" % right
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="%.1f" height="20" role="img" aria-label="%s">'
            '<title>%s</title>'
            '<rect width="%.1f" height="20" fill="#14173D"/><rect x="%.1f" width="%.1f" height="20" fill="#2A39F0"/>'
            '<rect x="0.5" y="0.5" width="%.1f" height="19" fill="none" stroke="#FFFFFF" stroke-opacity="0.3"/>'
            '<g fill="#FFFFFF" font-family="Verdana,Geneva,DejaVu Sans,sans-serif" font-size="11">'
            '<text x="6" y="14" textLength="%.1f" lengthAdjust="spacingAndGlyphs">%s</text>'
            '<text x="%.1f" y="14" textLength="%.1f" lengthAdjust="spacingAndGlyphs">%s</text></g></svg>\n' % (
                a + b, E(title), E(title), a, a, b, a + b - 1, lw, E(left), a + 6, rw, E(right)))


def has_badge(F):
    return F["minimo_conservador"] >= BADGE_MIN


def badge_block(F):
    if not has_badge(F):
        return ""
    s = pub(F["slug"])
    alt = "headcount: %s" % badge_label(F)
    out = ('<section aria-labelledby="b"><h2 id="b">Badge</h2><p><img src="../badge/%s.svg" alt="%s"></p>'
           % (s, E(alt)))
    su = site_url()
    if su:
        img, href = "%s/badge/%s.svg" % (su, s), "%s/p/%s.html" % (su, s)
        md = "[![%s](%s)](%s)" % (alt, img, href)
        ht = '<a href="%s"><img src="%s" alt="%s"></a>' % (href, img, alt)
        out += ('<p>Markdown:</p><pre><code>%s</code></pre><p>HTML:</p><pre><code>%s</code></pre>' % (E(md), E(ht)))
    return out + "</section>"


PROOF_SNIPPET = '''from eth_hash.auto import keccak  # pip install "eth-hash[pycryptodome]"

data = open("priors.proof.json", "rb").read()
print("0x" + keccak(data).hex())'''


def method_page(sheets, P):
    by = {F["slug"]: F for F in sheets}
    pr, um, tk, kem, vph, fab = (by["priors"], by["umia"], by["tokyofuturo"], by["uniswapv4kemhook-444552"],
                                 by["volatilepairhook-987e33"], by["fables"])
    ac = {}
    for F in sheets:
        for k, v in F["actor_como"].items():
            ac[k] = ac.get(k, 0) + v
    tx_from = ac.get("tx.from", 0)
    uo = ac.get("4337 UserOperationEvent", 0)
    relayer = sum(v for k, v in ac.items() if k.startswith("relayer: receptor final"))
    cls = {}
    for F in sheets:
        for k, v in F["clases_financiador"].items():
            cls[k] = cls.get(k, 0) + v
    # largest group by one funder in the census
    best = None
    for F in sheets:
        if doubtful(F):
            continue
        lista = {x["actor"]: x for x in F["lista"]}
        for e in F["entidades_usuarios"]:
            if "financiador" in entity_reason(F, e, lista) and (best is None or len(e["actores"]) > best[1]):
                best = (F, len(e["actores"]), e["financiadores_efectivos"][0])
    big_arr = max(pr["llegadas"], key=lambda L: len(L["actores"]))
    # counted wallets (lista) per bridge, summed per product, as in the engine README
    def by_bridge(b, own=False):
        return sum(1 for F in sheets for x in F["lista"] if (x.get("origen") or {}).get("puente") == b
                   and (not own or (x.get("origen") or {}).get("propio")))
    across, across_all, relay_all = by_bridge("Across", True), by_bridge("Across"), by_bridge("Relay")
    tok_team = tk["excluidos_equipo_actores"]
    sec = []
    sec.append(("Definition", """<p>A real user is a group of wallets that the method cannot tell apart from one person or one organization, among the wallets that used a product’s contracts on two or more days in the period. The published figure, “Real users”, is the conservative minimum described below.</p>
<p>Example: across the %s products, %s wallets used the contracts, %s of them on two or more days, and they make %s real users.</p>""" % (
        n(len(sheets)), n(sum(F["actores"] for F in sheets)), n(sum(F["actores_2dias"] for F in sheets)),
        n(sum(F["minimo_conservador"] for F in sheets)))))
    sec.append(("What is measured", """<ul><li>All logs of the product’s contracts in the period (%s), and the receipt of every transaction that emitted them.</li>
<li>The real sender of each transaction: <code>tx.from</code>, the sender of an ERC-4337 <code>UserOperationEvent</code>, or the end user behind a relayer. In this census: %s transactions by <code>tx.from</code>, %s by ERC-4337 sender and %s by relayer end user.</li>
<li>Only wallets with activity on two or more UTC days count. Example: UniswapV4KEMHook has %s wallets; %s of them were active on two or more days.</li>
<li>Products with more than 60,000 transactions in the period are measured on a sample: a transaction is kept when <code>int(hash) %% m == 0</code>, with <code>m = ceil(total / 20,000)</code>. The page is marked “sample” and its figures are minimums. Example: VolatilePairHook, %s transactions, sample 1 in %d (%s measured). Fables (%s transactions) was measured in full.</li></ul>""" % (
        blocks_text(P), n(tx_from), n(uo), n(relayer), n(kem["actores"]), n(kem["actores_2dias"]),
        n(vph["transacciones"]), vph["muestra"], n(vph["transacciones_medidas"]), n(fab["transacciones"]))))
    sec.append(("Funder classes", """<p>The funder of a wallet is the address that sent it its first ETH on Robinhood Chain (from Blockscout). Each funder gets a class from a versioned list of addresses kept with the method:</p>
<ul><li><strong>bridge</strong>: a bridge contract or its solver/relayer (Relay, Across, Layerswap, the native bridge and others). %s counted wallets.</li>
<li><strong>exchange</strong>: an exchange wallet. %s counted wallets.</li>
<li><strong>operator</strong>: a wallet or service operator. %s counted wallets.</li>
<li><strong>known contract</strong>: a pass-through contract such as Multicall3 or a router; the transaction sender counts instead.</li>
<li><strong>unidentified</strong>: anything else, including high-volume addresses without a public label. %s counted wallets.</li></ul>
<p>An address outside the list takes its class from its public Blockscout label when it has one. %s counted wallets show no ETH inflow.</p>
<p><strong>Effective funder.</strong> Bridge: the origin address, when it can be resolved, differs from the wallet and is not infrastructure; none when the origin is the wallet itself (“self-bridged”) or cannot be resolved. Exchange, operator or known contract: none. Any other funder, including unidentified: the funder itself.</p>""" % (
        n(cls.get("puente", 0)), n(cls.get("exchange", 0)), n(cls.get("operador", 0)), n(cls.get("sin identificar", 0)),
        n(cls.get("ninguno", 0)))))
    sec.append(("Grouping rules", """<ul>
<li><strong>Same funder or same bridge origin.</strong> Wallets with the same effective funder are one group. Example: %s funded %s wallets of %s, which count as one.%s</li>
<li><strong>Joint arrival.</strong> 3 or more counted wallets whose funds arrive through the same bridge or the same exchange (by name, not by address) within 60 minutes; overlapping windows are chained. Example: Priors, %s wallets through %s between %s and %s UTC, one every %g seconds (median).</li>
<li><strong>Same delivery (batch).</strong> Inside a joint arrival, 3 or more wallets that received the same delivery are one group: the same ETH (±1%%) and the same tokens in the funding transaction, either none or the same token with the same amount (±1%%). Tokens are read from the ERC-20 Transfer events to the wallet in that transaction’s receipt. Example: Priors, %s wallets in %s batches.</li>
<li><strong>Fixed order.</strong> Inside a joint arrival, wallets are ordered by funding time. Two consecutive wallets are in order on a day when the second one’s first product transaction comes after the first one’s and less than 25,000 blocks later (about 45 minutes). Pairs in order on 2 or more days are joined; each joined group of 3 or more is one group. Example: Umia, %s wallets in %s groups.</li></ul>""" % (
        addr(best[2]), n(best[1]), E(name_of(best[0])),
        " Across: %s of %s counted wallets bridged from their own address on another chain, so the bridge does not group them." % (n(across), n(across_all)),
        n(len(big_arr["actores"])), E(bridge(big_arr["via"])), ymd(big_arr["desde"]), ymd(big_arr["hasta"])[12:],
        big_arr["evidencia"]["mediana_segundos_entre_financiaciones"], n(pr["actores_en_tandas"]), n(len(pr["tandas"])),
        n(um["actores_en_filas"]), n(len(um["filas"])))))
    sec.append(("Team", """<p>The team is the deployers of the measured contracts and their current <code>owner()</code>. A group is left out when any of its wallets belongs to the team or was funded by it, directly, through a bridge origin or through its effective funder. Each page shows how many wallets were left out. Example: TokyoFuturo, %s wallets left out.</p>""" % n(tok_team)))
    sec.append(("Conservative minimum", """<p>Two figures come out of the groups above, without the team:</p>
<ul><li><strong>Upper figure</strong>: groups by effective funder, fixed order and batch.</li>
<li><strong>Real users</strong> (the conservative minimum, the public figure): the same, and also each joint arrival of wallets whose origin is unresolved counts as one. Wallets that arrive through an exchange count as unresolved.</li></ul>
<p>Example: Priors has an upper figure of %s and %s real users, because %s wallets arrived through Relay with an unresolved origin.</p>""" % (
        n(pr["usuarios_reales"]), n(pr["minimo_conservador"]), n(pr["actores_en_llegadas_sin_resolver"]))))
    sec.append(("Proof hash", """<p>Each product page publishes keccak256 of the canonical JSON (keys sorted, no spaces, UTF-8) of <code>{metodo, chain_id, contratos, bloque_inicio, bloque_fin, entidades_usuarios, entidades_minimo}</code> (method version, chain id, product contracts, first block, last block, groups behind the upper figure, groups behind the real users), each group as <code>{id, financiadores_efectivos, actores}</code> (group id, effective funders, wallets). The proof file holds exactly those bytes, so keccak256 of the file is the hash. Example: Priors, <code class="hash">%s</code>.</p>
<p>To check a proof file in Python:</p>
<pre><code>%s</code></pre>""" % (E(pr["hash_prueba"]), E(PROOF_SNIPPET))))
    sec.append(("Known limits", """<ul>
<li>Relay does not show where the funds came from: its API only shows requests created with one’s own key. Wallets funded through Relay have no resolved origin (%s counted wallets in this census, summed per product).</li>
<li>Someone who funds each wallet separately, from different sources and at different times, is not detected.</li>
<li>A product measured on a sample gives a minimum.</li>
<li>Attributions are unconfirmed: they come from public repositories and the Uniswap hook list.</li>
<li>The funder is whoever sends the first ETH on Robinhood Chain; funding on other chains is not followed, except the origin of Across and native-bridge transfers.</li>
<li>Fixed order uses 25,000 blocks as about 45 minutes, the average pace of the period.</li></ul>""" % n(relay_all)))
    sec.append(("Version", """<p>Method 0.3, December 2026.</p><p>Period: %s (%s).</p><p>Engine commit: <code>%s</code>.</p>""" % (
        E(period_text(P)), blocks_text(P), E(COMMIT))))
    body = "<h1>Method</h1>" + "".join('<section aria-labelledby="m%d"><h2 id="m%d">%s</h2>%s</section>' % (
        i, i, E(t), b) for i, (t, b) in enumerate(sec))
    return page("Method — " + CFG["product_name"], body, path="method.html",
                desc="How Headcount counts real users: real senders, repeat use, grouped wallets and the team left out.")


# ---------------------------------------------------------------- other pages
def declare_page():
    repo = repo_url()
    issue = ('<p><a id="issue-link" href="#" hidden>Open an issue with this result</a></p>' if repo else "")
    body = """
<h1>Declare your contracts</h1>
<p class="lede">Confirm your entry. Declared contracts replace our attribution, and only declared products will be able to receive milestone payments.</p>
<section aria-labelledby="d1"><h2 id="d1">How it works</h2>
<ol>
<li>Fill in the form. The page builds the declaration as canonical JSON (keys sorted, no spaces, UTF-8), the same serialization as the proof files.</li>
<li>Prove that you control the contracts, in one of two ways: sign the declaration with the address that deployed one of the contracts or with its current <code>owner()</code>; or publish the same JSON as <code>headcount.json</code> at the root of the public repository that the product page cites as its source.</li>
<li>Send us the result (see <a href="about.html#a2">Corrections</a>). We check it and update the product page: the chip “attribution unconfirmed” becomes “declared by the team”, with the date and the route, and the page shows your name and links.</li>
</ol>
<p>Nothing on this page is sent to any server. The form runs in your browser.</p>
</section>
<noscript><p class="note">This form needs JavaScript. Without it, write the declaration by hand in the format below.</p></noscript>
<div id="decl-js" hidden>
<section aria-labelledby="d2"><h2 id="d2">Declaration</h2>
<form id="decl-form" class="decl-form" data-repo-url="%s">
<label for="f-product">Product name</label><input id="f-product" required maxlength="80" autocomplete="off">
<label for="f-contracts">Contracts on Robinhood Chain (one address per line)</label><textarea id="f-contracts" rows="4" required spellcheck="false"></textarea>
<label for="f-payout">Payout address</label><input id="f-payout" required spellcheck="false" autocomplete="off">
<label for="f-site">Website (https://…, optional)</label><input id="f-site" type="url">
<label for="f-x">X profile (https://…, optional)</label><input id="f-x" type="url">
<label for="f-repo">Repository (https://…, optional)</label><input id="f-repo" type="url">
<label for="f-date">Date</label><input id="f-date" pattern="[0-9]{4}-[0-9]{2}-[0-9]{2}">
<p id="decl-errors" class="errors" role="alert"></p>
<p><button type="submit">Build declaration</button></p>
</form>
</section>
<section aria-labelledby="d3" hidden><h2 id="d3">Text to sign or publish</h2>
<pre><code id="decl-text"></code></pre>
<p><button type="button" data-copy="decl-text">Copy</button></p>
<h3>Sign with a wallet</h3>
<p><button type="button" id="sign-btn">Sign with wallet</button> <span id="sign-status" role="status"></span></p>
<h3>Without a wallet</h3>
<p>Any tool that makes a <code>personal_sign</code> (EIP-191) signature works, as long as it signs this exact text, byte for byte, with no added spaces or line breaks. Paste the signing address and the signature here:</p>
<div class="decl-form">
<label for="m-signer">Signer address</label><input id="m-signer" spellcheck="false" autocomplete="off">
<label for="m-signature">Signature</label><input id="m-signature" spellcheck="false" autocomplete="off">
<p><button type="button" id="manual-btn">Make result</button></p>
</div>
</section>
<section aria-labelledby="d4" hidden><h2 id="d4">Result</h2>
<p>Declaration, signer and signature. Copy it and send it to us.</p>
<pre><code id="result-text"></code></pre>
<p><button type="button" data-copy="result-text">Copy</button></p>
%s
</section>
</div>
<section aria-labelledby="d5"><h2 id="d5">Repository route</h2>
<ol>
<li>Build the declaration above, or write it by hand.</li>
<li>Save the text to sign, exactly as shown, as <code>headcount.json</code> at the root of the public repository that your product page cites as its source.</li>
<li>Tell us (see <a href="about.html#a2">Corrections</a>). We compare the file with the declaration and update the page.</li>
</ol>
<p>Products whose source is the Uniswap hook list cite no repository: use a signature.</p>
</section>
<section aria-labelledby="d6"><h2 id="d6">Format</h2>
<pre><code>%s</code></pre>
<p>Contracts and the payout address in lowercase; contracts sorted and without repeats; links empty or starting with <code>https://</code>. Every declared contract must already be on a product page: a contract that is not there has to be measured first.</p>
</section>
""" % (E(repo), issue, E(declaration.canonical(EXAMPLE_DECL).decode("utf-8")))
    return page("Declare your contracts — " + CFG["product_name"], body, path="declare.html",
                desc="Confirm your product's entry on Headcount: declare its contracts with a signature or a file in "
                     "your repository.", scripts=("declare.js",))


EXAMPLE_DECL = {"headcount_declaration": 1, "chain_id": 4663, "product": "Example",
                "contracts": ["0x1111111111111111111111111111111111111111", "0x2222222222222222222222222222222222222222"],
                "payout": "0x3333333333333333333333333333333333333333",
                "links": {"site": "https://example.org", "x": "", "repo": ""}, "date": "2026-12-18"}


def about_page():
    cl, repo = contact_link(), repo_url()
    how = []
    if cl:
        how.append('write to <a href="%s">%s</a>' % (E(cl[0]), E(cl[1])))
    if repo:
        how.append('open an issue in <a href="%s/issues">the repository</a>' % E(repo))
    how_txt = ("To ask for a correction, %s. " % " or ".join(how)) if how else \
        "Contact details for corrections will be added before launch. "
    sec = [("What this is", "<p>Headcount counts the real users of on-chain products, as a conservative minimum "
                            "published with a proof hash.</p>"),
           ("Independence", "<p>Headcount is an independent project. It is not affiliated with Robinhood, Arbitrum, "
                            "Uniswap or any product listed here.</p>"),
           ("Corrections", "<p>%sA team can also confirm its entry on the <a href=\"declare.html\">declaration "
                           "page</a>. Each change is dated on the product page.</p>" % how_txt),
           ("Data", "<p>The data comes from public transactions on Robinhood Chain. The <a href=\"index.html#data\">"
                    "files</a> are published under <a href=\"%s\">%s</a>: reuse them freely, citing Headcount "
                    "as the source.</p>" % (DATA_LICENSE[1], DATA_LICENSE[0]))]
    if CFG.get("maintainer"):
        sec.append(("Maintainer", "<p>%s</p>" % E(CFG["maintainer"])))
    body = "<h1>About</h1>" + "".join('<section aria-labelledby="a%d"><h2 id="a%d">%s</h2>%s</section>' % (
        i, i, E(t), b) for i, (t, b) in enumerate(sec))
    return page("About — " + CFG["product_name"], body, path="about.html",
                desc="Headcount is an independent count of the real users of on-chain products.")


def notfound_page():
    body = ('<h1>Page not found</h1><p class="lede">This page does not exist.</p>'
            '<p><a href="index.html">Go to the ranking</a></p>')
    html_ = page("Page not found — " + CFG["product_name"], body, path="404.html", noindex=True,
                 desc="Page not found.")
    su = site_url()
    if su:   # served at any depth: links resolve from the site root
        html_ = html_.replace("<head>\n", '<head>\n<base href="%s/">\n' % E(su), 1)
    return html_


def og_page(totals, counts, P):
    """1200 x 630 card for og.png (shot by capturas.py); not linked from the site."""
    W, A, R = totals["wallets"], totals["active_2plus_days"], totals["real_users"]
    rows = funnel_rows([("wallets used these products", W, "t1", ""), ("came back on a second day", A, "t2", ""),
                        ("real users", R, "acc", "")])
    return """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="robots" content="noindex"><title>Headcount card</title>
<link rel="stylesheet" href="assets/style.css"></head>
<body class="og"><div class="og-card">
<div class="og-top"><div class="brand">%s</div><p>%d products on Robinhood Chain, %s</p></div>
<h1>Wallets are cheap. Real users aren’t.</h1>
<div class="census">%s
<ol class="funnel big-funnel" style="--split:%.2f%%">%s</ol></div>
</div></body></html>
""" % (brand_html(), totals["products"], E(period_short(P)),
       field_html(counts, -(-W // TOTAL_COLS), 1, "col", "wide total", field_label(counts)), 100.0 * (W - R) / W, rows)


def robots_txt():
    su = site_url()
    return "User-agent: *\nAllow: /\n" + ("Sitemap: %s/sitemap.xml\n" % su if su else "")


def sitemap_xml(paths):
    su = site_url()
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "".join("<url><loc>%s/%s</loc></url>\n" % (E(su), E(p)) for p in paths) + "</urlset>\n")


def sheet_updated(slug):
    return subprocess.run(["git", "-C", MOTOR, "log", "-1", "--format=%cs", COMMIT, "--", "fichas/%s.json" % slug],
                          capture_output=True, text=True, check=True).stdout.strip()


def load_declarations(sheets, folder):
    """accepted submissions in folder -> sets F["_decl"]; a rejected one stops the build."""
    if not os.path.isdir(folder):
        return
    by = {F["slug"]: F for F in sheets}
    for f in sorted(os.listdir(folder)):
        if not f.endswith(".json"):
            continue
        sub = json.load(open(os.path.join(folder, f), encoding="utf-8"))
        r = declaration.verify(sub, sheets)
        if not r["accepted"]:
            raise SystemExit("declaration %s not accepted: %s" % (f, "; ".join(r["messages"])))
        if "_decl" in by[r["sheet"]]:
            raise SystemExit("two declarations for %s" % r["sheet"])
        by[r["sheet"]]["_decl"] = {"via": sub["via"], "declaration": sub["declaration"]}


# ---------------------------------------------------------------- build
FOOTER = ""


def census_rows(sheets):
    out = []
    for F in sorted(sheets, key=lambda F: (-F["minimo_conservador"], -F["actores_2dias"], name_of(F).lower())):
        out.append({"slug": pub(F["slug"]), "product": name_of(F),
                    "category": CATEGORY.get(F["categoria"]) if F.get("categoria") else None,
                    "source": source_line(F).replace("Source: ", ""),
                    "attribution": "declared by the team" if declared(F) else "project unknown" if doubtful(F)
                    else "unconfirmed",
                    "sample_1_in": F["muestra"], "transactions": F["transacciones"],
                    "transactions_measured": F["transacciones_medidas"], "wallets": F["actores"],
                    "active_2plus_days": F["actores_2dias"], "not_team_funded": F["actores_contados"],
                    "team_excluded": F["excluidos_equipo_actores"], "real_users": F["minimo_conservador"],
                    "upper_figure": F["usuarios_reales"], "method": F["metodo"], "proof_hash": F["hash_prueba"],
                    "page": "p/%s.html" % pub(F["slug"])})
    return out


def write(path, data, binary=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb" if binary else "w", **({} if binary else {"encoding": "utf-8", "newline": "\n"})) as fh:
        fh.write(data)


def build(dist=None, cfg=None, sheets=None, declarations_dir=None):
    """cfg: keys that override config.json for this build; sheets: sheets to use instead of the engine's (tests);
    declarations_dir: instead of declarations/."""
    saved = dict(CFG)
    CFG.update(cfg or {})
    try:
        return _build(dist or DIST, sheets, declarations_dir or os.path.join(HERE, "declarations"))
    finally:
        CFG.clear()
        CFG.update(saved)


def _build(dist, sheets, ddir):
    global FOOTER
    if sheets is None:
        sheets, census = load()
    else:
        census = load()[1]
    assert len(sheets) == len(NAMES) == 38, (len(sheets), len(NAMES))
    assert all(F["slug"] in PRIVATE.get("public_slugs", {}) for F in sheets if doubtful(F)), \
        "private.json is missing, or lacks the public file name of a sheet whose attribution must not be shown"
    assert all(F["metodo"] == "0.3" for F in sheets)
    periods = {json.dumps(F["periodo"], sort_keys=True) for F in sheets}
    assert len(periods) == 1, "sheets with different periods"
    P = sheets[0]["periodo"]
    load_declarations(sheets, ddir)
    for F in sheets:
        F["_updated"] = sheet_updated(F["slug"])
    prueba = engine_proof_module()
    snapshot = commit_date()
    FOOTER = ('<dl class="build"><div><dt>Method</dt><dd><a href="{up}method.html">0.3</a></dd></div>'
              '<div><dt>Period</dt><dd>%s</dd></div><div><dt>Blocks</dt><dd>%s – %s</dd></div>'
              '<div><dt>Built from</dt><dd>the census data of %s, engine commit <code>%s</code></dd></div></dl>'
              '<p class="foot-nav"><a href="{up}index.html#data">Data</a> <a href="{up}about.html">About</a>%s</p>') % (
        E(period_text(P)), n(P["bloque_inicio"]), n(P["bloque_fin"]), snapshot, E(COMMIT),
        ' <a href="%s">Source</a>' % E(repo_url()) if repo_url() else "")
    if os.path.isdir(dist):
        shutil.rmtree(dist)
    totals = {"products": len(sheets), "wallets": sum(F["actores"] for F in sheets),
              "active_2plus_days": sum(F["actores_2dias"] for F in sheets),
              "real_users": sum(F["minimo_conservador"] for F in sheets)}
    paths = ["index.html", "method.html", "declare.html", "about.html"]
    write(os.path.join(dist, "index.html"), index_page(sheets, totals, P))
    write(os.path.join(dist, "method.html"), method_page(sheets, P))
    write(os.path.join(dist, "declare.html"), declare_page())
    write(os.path.join(dist, "about.html"), about_page())
    write(os.path.join(dist, "404.html"), notfound_page())
    write(os.path.join(dist, "og.html"), og_page(totals, tone_counts(
        totals["wallets"], totals["active_2plus_days"], sum(F["actores_contados"] for F in sheets),
        totals["real_users"]), P))
    for F in sheets:
        s = pub(F["slug"])
        paths.append("p/%s.html" % s)
        write(os.path.join(dist, "p", s + ".html"), sheet_page(F))
        if has_badge(F):
            write(os.path.join(dist, "badge", s + ".svg"), badge_svg(F))
        proof = prueba.canonica(F["metodo"], 4663, F["contratos_producto"], P["bloque_inicio"], P["bloque_fin"],
                                F["entidades_usuarios"], F["entidades_minimo"])
        write(os.path.join(dist, "data", s + ".proof.json"), proof, binary=True)
        write(os.path.join(dist, "data", s + ".evidence.json"),
              json.dumps(evidence(F), indent=1, ensure_ascii=False, sort_keys=True) + "\n")
    rows = census_rows(sheets)
    doc = {"product": CFG["product_name"], "license": DATA_LICENSE[0], "license_url": DATA_LICENSE[1],
           "method": "0.3", "chain_id": 4663,
           "period": {"start_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(P["ts_inicio"])),
                      "end_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(P["ts_fin"])),
                      "start_block": P["bloque_inicio"], "end_block": P["bloque_fin"]},
           "engine_commit": COMMIT, "snapshot_date": snapshot, "totals": totals,
           "totals_note": "Totals add up per-product figures. A wallet that uses two products counts in both.",
           "products": rows,
           "not_measured": [{"product": a, "repository": b, "reason": "generic infrastructure"} for a, b in NOT_MEASURED]}
    write(os.path.join(dist, "data", "census.json"), json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    write(os.path.join(dist, "data", "census.csv"), buf.getvalue())
    write(os.path.join(dist, "robots.txt"), robots_txt())
    if site_url():
        write(os.path.join(dist, "sitemap.xml"), sitemap_xml(paths))
    os.makedirs(os.path.join(dist, "assets"), exist_ok=True)
    for f in ("style.css", "app.js", "declare.js", "og.png"):
        if os.path.exists(os.path.join(HERE, "assets", f)):   # og.png is made by capturas.py
            shutil.copyfile(os.path.join(HERE, "assets", f), os.path.join(dist, "assets", f))
    os.makedirs(os.path.join(dist, "assets", "fonts"), exist_ok=True)
    for f in sorted(os.listdir(os.path.join(HERE, "assets", "fonts"))):   # typefaces and their licences
        shutil.copyfile(os.path.join(HERE, "assets", "fonts", f), os.path.join(dist, "assets", "fonts", f))
    return sheets, census, totals


if __name__ == "__main__":
    s, c, t = build()
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(DIST) for f in fs)
    print("built %d product pages; totals %s; dist %.1f KB" % (len(s), t, size / 1024))

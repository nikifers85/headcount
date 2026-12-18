"""Contract declarations: format, canonical bytes, signature recovery and checks against the engine's sheets.

A declaration is a JSON object:
    {"headcount_declaration": 1, "chain_id": 4663, "product": "...", "contracts": ["0x..", ...],
     "payout": "0x..", "links": {"site": "", "x": "", "repo": ""}, "date": "YYYY-MM-DD"}
The text that is signed or published is its canonical JSON: the serialization of the engine's proof
(motor/prueba.py: json.dumps with sort_keys=True, separators=(",", ":"), ensure_ascii=False, UTF-8).

A submission (a file in declarations/) is one of:
    {"via": "signature", "declaration": {...}, "signer": "0x..", "signature": "0x.."}
        personal_sign (EIP-191) of the canonical JSON by the deployer or the current owner() of a declared contract;
    {"via": "repository", "declaration": {...}, "repository": "owner/name"}
        the same JSON in headcount.json at the root of the public repository the sheet cites as its source. Checking
        that the file is there needs the network: the maintainer does it by hand before committing the submission.
"""
import json
import re

ADDR = re.compile(r"^0x[0-9a-f]{40}$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
KEYS = {"headcount_declaration", "chain_id", "product", "contracts", "payout", "links", "date"}
LINK_KEYS = ("site", "x", "repo")
NOT_OWNERS = {"0x0000000000000000000000000000000000000000", "0x000000000000000000000000000000000000dead"}


def canonical(doc):
    """canonical JSON bytes, the same serialization as the engine's proof (motor/prueba.py:canonica)."""
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def format_errors(d):
    e = []
    if not isinstance(d, dict):
        return ["the declaration is not a JSON object"]
    if set(d) != KEYS:
        e.append("keys must be exactly: " + ", ".join(sorted(KEYS)))
    if d.get("headcount_declaration") != 1:
        e.append("headcount_declaration must be 1")
    if d.get("chain_id") != 4663:
        e.append("chain_id must be 4663")
    p = d.get("product")
    if not isinstance(p, str) or not p.strip() or len(p) > 80 or p != p.strip():
        e.append("product must be a name of 1 to 80 characters, without spaces at the ends")
    cs = d.get("contracts")
    if not isinstance(cs, list) or not cs:
        e.append("contracts must be a non-empty list")
    else:
        if not all(isinstance(c, str) and ADDR.match(c) for c in cs):
            e.append("contracts must be lowercase 0x addresses")
        elif cs != sorted(set(cs)):
            e.append("contracts must be sorted and without repeats")
    if not (isinstance(d.get("payout"), str) and ADDR.match(d["payout"])):
        e.append("payout must be a lowercase 0x address")
    ln = d.get("links")
    if not isinstance(ln, dict) or set(ln) != set(LINK_KEYS):
        e.append("links must have exactly the keys site, x and repo")
    elif not all(isinstance(v, str) and (v == "" or v.startswith("https://")) for v in ln.values()):
        e.append("each link must be empty or start with https://")
    if not (isinstance(d.get("date"), str) and DATE.match(d["date"])):
        e.append("date must be YYYY-MM-DD")
    return e


def recover(declaration, signature):
    """signer of personal_sign (EIP-191) over the canonical JSON, lowercase."""
    from eth_account import Account
    from eth_account.messages import encode_defunct
    return Account.recover_message(encode_defunct(primitive=canonical(declaration)), signature=signature).lower()


def roles(sheet):
    """{address: [(contract, "deployer" | "owner")]} for a sheet."""
    out = {}
    for c, d in (sheet.get("desplegadores") or {}).items():
        if d and d.get("direccion"):
            out.setdefault(d["direccion"].lower(), []).append((c, "deployer"))
    for c, o in (sheet.get("owners") or {}).items():
        if o and o.lower() not in NOT_OWNERS:
            out.setdefault(o.lower(), []).append((c, "owner"))
    return out


def sheet_repo(sheet):
    """the GitHub repository the sheet cites as its source, or None (hook-list entries cite no repository)."""
    if sheet["pid"].startswith("repo:") and re.match(r"^[\w.-]+/[\w.-]+$", sheet.get("proyecto") or ""):
        return sheet["proyecto"]
    return None


def verify(sub, sheets):
    """-> dict(accepted, sheet (slug or None), via, signer, role, messages[])"""
    msgs = []
    out = {"accepted": False, "sheet": None, "via": sub.get("via") if isinstance(sub, dict) else None,
           "signer": None, "role": None, "messages": msgs}
    if not isinstance(sub, dict) or sub.get("via") not in ("signature", "repository"):
        msgs.append('the file must have "via": "signature" or "via": "repository"')
        return out
    d = sub.get("declaration")
    errs = format_errors(d)
    if errs:
        msgs += ["format: " + x for x in errs]
        return out
    where = {}
    for F in sheets:
        for c in list(F["contratos_producto"]) + list(F.get("contratos_token") or []):
            where.setdefault(c.lower(), []).append(F)
    missing = [c for c in d["contracts"] if c not in where]
    for c in missing:
        msgs.append("%s is not in any sheet: it has to be measured before it can be declared" % c)
    hit = sorted({F["slug"] for c in d["contracts"] for F in where.get(c, [])})
    if len(hit) > 1:
        msgs.append("the declared contracts are in more than one sheet: %s" % ", ".join(hit))
    if missing or len(hit) != 1:
        return out
    F = next(F for F in sheets if F["slug"] == hit[0])
    out["sheet"] = F["slug"]
    if sub["via"] == "signature":
        try:
            who = recover(d, sub.get("signature") or "")
        except Exception as ex:  # malformed signature
            msgs.append("the signature cannot be read: %s" % type(ex).__name__)
            return out
        out["signer"] = who
        if sub.get("signer") and sub["signer"].lower() != who:
            msgs.append("the signature was made by %s, not by the stated signer %s" % (who, sub["signer"].lower()))
            return out
        r = [(c, k) for c, k in roles(F).get(who, []) if c in d["contracts"]]
        if not r:
            msgs.append("%s is neither the deployer nor the current owner() of any declared contract" % who)
            return out
        out["role"] = "; ".join("%s of %s" % (k, c) for c, k in sorted(r))
        msgs.append("signed by %s, %s" % (who, out["role"]))
    else:
        repo = sheet_repo(F)
        if not repo:
            msgs.append("the sheet cites no public repository: use the signature route")
            return out
        if (sub.get("repository") or "").lower() != repo.lower():
            msgs.append("the repository must be the one the sheet cites: %s" % repo)
            return out
        msgs.append("repository route: check by hand that https://github.com/%s/blob/HEAD/headcount.json holds "
                    "exactly the canonical JSON of this declaration" % repo)
    out["accepted"] = True
    return out

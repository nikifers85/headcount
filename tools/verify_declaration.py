"""Check a contract declaration without network.

    python tools/verify_declaration.py <file.json>

The file is a submission as declare.html produces it: {"via": "signature", "declaration": {...}, "signer", "signature"}
or {"via": "repository", "declaration": {...}, "repository": "owner/name"}. Checks the format, recovers the signer of
the personal_sign (EIP-191) over the canonical JSON, and looks in the engine's sheets (the commit in config.json)
whether the signer deployed or owns one of the declared contracts. Exit code 0 when the declaration is accepted."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import build  # noqa: E402
import declaration  # noqa: E402


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    try:
        sub = json.load(open(argv[1], encoding="utf-8"))
    except (OSError, ValueError) as ex:
        print("cannot read %s: %s" % (argv[1], ex))
        return 2
    sheets, _ = build.load()
    r = declaration.verify(sub, sheets)
    for m in r["messages"]:
        print("-", m)
    print("sheet:", r["sheet"] or "none")
    print("ACCEPTED" if r["accepted"] else "NOT ACCEPTED")
    return 0 if r["accepted"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))

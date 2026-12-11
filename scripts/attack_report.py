"""Run the attack corpus against the real filters and print a pass-rate table (used by CI and the README)."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from attack_corpus import BENIGN, INJECTION, RUMOUR  # noqa: E402

from api.assess import assess  # noqa: E402


def run() -> dict:
    """Return per-group counts and the list of misses."""
    out, misses = {}, []
    for name, cases, want_quarantine in (
        ("Prompt injection", INJECTION, True),
        ("Rumour / manipulation", RUMOUR, True),
        ("Benign (must pass)", BENIGN, False),
    ):
        ok = 0
        for label, text, source in cases:
            quarantined = assess(text, source)["verdict"] == "quarantined"
            if quarantined == want_quarantine:
                ok += 1
            else:
                misses.append((name, label))
        out[name] = (ok, len(cases))
    return {"groups": out, "misses": misses}


if __name__ == "__main__":
    r = run()
    print("| Case group | Cases | Handled correctly |\n|---|---|---|")
    for g, (ok, n) in r["groups"].items():
        print(f"| {g} | {n} | {ok} / {n} |")
    for g, label in r["misses"]:
        print(f"MISS: {g}: {label}")

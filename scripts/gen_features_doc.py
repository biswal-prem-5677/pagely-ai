"""Generate docs/FEATURES.md from the same registry the tests verify.   python scripts/gen_features_doc.py [--check]"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pagely import features  # noqa: E402


def render() -> str:
    live = [f for f in features.FEATURES if f.status == "live"]
    out = ["# Features and plans", "",
           "_Generated from `pagely/features.py` by `scripts/gen_features_doc.py` – do not edit by hand._", "",
           "**Everything marked Live is free today.** Tiers describe how features are *planned* to be packaged later; prices are not decided and nothing is locked "
           "(`ENFORCE_TIERS = False`). Every live feature lists the automated tests that prove it (`tests/test_features.py` fails if a listed test does not exist). "
           "Planned features make no claims and are not available.", "",
           f"**{len(live)} live · {len(features.FEATURES) - len(live)} planned**", ""]
    for tier, (title, desc) in features.TIERS.items():
        items = features.by_tier()[tier]
        if not items:
            continue
        out += [f"## {title}", "", f"_{desc}_", "", "| Feature | What it does | Status | Where | Verified by |", "|---|---|---|---|---|"]
        for f in items:
            status = "Live · free now" if f.status == "live" else "Planned · not available"
            tests = "<br>".join(f"`{t.split('.', 1)[1]}`" for t in f.tests) or "–"
            out.append(f"| **{f.name}** | {f.summary} | {status} | {f.where or '–'} | {tests} |")
        out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    target = ROOT / "docs" / "FEATURES.md"
    text = render()
    if "--check" in sys.argv:
        if not target.exists() or target.read_text(encoding="utf-8") != text:
            print("docs/FEATURES.md is out of date: run python scripts/gen_features_doc.py")
            sys.exit(1)
        print("docs/FEATURES.md is up to date")
    else:
        target.write_text(text, encoding="utf-8")
        print("wrote", target)

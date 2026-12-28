# SPDX-License-Identifier: Apache-2.0
"""Write both plugins from plugins/source. One text, two rules: in Claude's directory the user runs everything.

python plugins/build.py          writes them
python plugins/build.py --check  fails if they are out of date
"""

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATE = "December 28, 2026"
TARGETS = {
    "claude": {"folder": "memora-checks", "product": "Claude", "assistant": "Claude", "publisher": "Anthropic"},
    "codex": {"folder": "memora-checks-codex", "product": "ChatGPT and Codex", "assistant": "the assistant", "publisher": "OpenAI"},
}


def text(source: str, target: str) -> str:
    for other in TARGETS:
        found = r"\[\[%s\]\]\n(.*?)\[\[/%s\]\]\n" % (other, other)
        source = re.sub(found, r"\1" if other == target else "", source, flags=re.S)
    for name, value in {**TARGETS[target], "date": DATE}.items():
        source = source.replace("{{%s}}" % name, value)
    if "[[" in source or "{{" in source:
        raise SystemExit("A block or a name was left open.")
    return re.sub(r"\n{3,}", "\n\n", source)


stale = []
for target, names in TARGETS.items():
    for path in sorted((HERE / "source").rglob("*.md")):
        out = HERE / names["folder"] / path.relative_to(HERE / "source")
        made = text(path.read_text(encoding="utf8"), target)
        if "--check" in sys.argv:
            if not out.exists() or out.read_text(encoding="utf8") != made:
                stale.append(str(out.relative_to(HERE)))
        else:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(made, encoding="utf8")
if stale:
    raise SystemExit("Out of date, run python plugins/build.py: " + ", ".join(stale))

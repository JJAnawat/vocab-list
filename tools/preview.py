#!/usr/bin/env python3
"""Render deck files as readable Markdown for review.

Usage: python3 tools/preview.py deck-00.json > preview.md
"""
import json
import re
import sys

CTX_NAMES = {"W1": "Task 1", "W2": "Task 2", "S3": "Speaking", "reading": "Reading",
             "news": "News", "form": "Word form", "pair": "Partner words",
             "S1": "Speaking 1", "S2": "Speaking 2", "chat": "Chat"}


def main(paths):
    out = []
    for path in paths:
        for w in json.load(open(path, encoding="utf-8"))["words"]:
            out.append(f"### {w['id']}. {w['word']}")
            out.append(f"*{w['sound']}* · {w['pos']} · {w['level']} · {w['topic']} · {w['register']}")
            out.append("")
            out.append(f"**Meaning:** {w['meaning']}  ")
            out.append(f"**Paraphrase prompt:** {w['plain']}  ")
            if w["family"]:
                out.append(f"**Family:** {', '.join(w['family'])}  ")
            out.append(f"**Partner words:** {' · '.join(w['pairs'])}")
            out.append("")
            for e in w["examples"]:
                text = re.sub(r"\{([^{}]+)\}", r"**\1**", e["text"])
                label = CTX_NAMES.get(e["ctx"], e["ctx"])
                if "pos" in e:
                    label += f", {e['pos']}"
                out.append(f"- *{label}:* {text}")
            out.append("")
    print("\n".join(out))


if __name__ == "__main__":
    main(sys.argv[1:])

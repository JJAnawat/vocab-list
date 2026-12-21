#!/usr/bin/env python3
"""Merge deck files into one, written in the deck's one-example-per-line layout.

Usage: python3 tools/merge.py OUT.json IN1.json [IN2.json ...]
"""
import json
import sys

HEAD = ("id", "word", "sound", "pos", "level", "topic", "register")


def dump(v):
    return json.dumps(v, ensure_ascii=False)


def entry(w):
    head = ", ".join(f'"{k}": {dump(w[k])}' for k in HEAD)
    lines = [
        "    {" + head + ",",
        f'     "meaning": {dump(w["meaning"])}, "plain": {dump(w["plain"])}, "family": {dump(w["family"])},',
        f'     "pairs": {dump(w["pairs"])},',
        '     "examples": [',
    ]
    ex = [f"      {dump(e)}" for e in w["examples"]]
    lines.append(",\n".join(ex))
    lines.append("     ]}")
    return "\n".join(lines)


def main(out, paths):
    words = []
    for p in paths:
        words += json.load(open(p, encoding="utf-8"))["words"]
    words.sort(key=lambda w: w["id"])
    text = '{\n  "words": [\n' + ",\n".join(entry(w) for w in words) + "\n  ]\n}\n"
    open(out, "w", encoding="utf-8").write(text)
    print(f"wrote {len(words)} words to {out}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])

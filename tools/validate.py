#!/usr/bin/env python3
"""Validate vocab deck files against the widget's schema.

Usage: python3 tools/validate.py deck-00.json [deck-01.json ...]
Exits 1 if any error is found. Warnings do not fail the run.
"""
import json
import re
import sys

POS = {"noun", "verb", "adjective", "adverb", "phrasal verb", "expression"}
LEVELS = {"C1", "C2"}
REGISTERS = {"formal", "neutral", "spoken"}
TOPICS = {"data", "general", "environment", "education", "technology", "health", "cities",
          "work", "crime", "globalisation", "media", "government", "science", "culture", "speaking"}
CTX = {"W1", "W2", "S3", "reading", "news", "form", "pair"}
SPOKEN_CTX = {"S1", "S2", "S3", "chat"}   # Speaking expressions: Speaking parts 1-3 and everyday talk
MAX_FILE = 400 * 1024   # bytes; the widget reads at most 512 KB per file

MAX_MEANING = 32      # 1 line at 15 pt semibold in the medium widget
MAX_PLAIN = 40        # paraphrase prompt, 2 lines on the card front
MAX_PAIR = 33         # 1 line at 15 pt
MAX_SENTENCE = 72     # 2 lines at 13 pt, plus the quote marks the widget adds
MAX_TAGS = 260        # estimated width in points of the syllable tags at 15 pt

MARK = re.compile(r"\{([^{}]+)\}")


def tag_width(sound):
    """Rough width of the syllable tags, as the widget checker measures text."""
    parts = sound.split("-")
    width = 0.0
    for p in parts:
        width += sum(10.5 if c.isupper() else 9.0 for c in p) + 12  # letters + padding
    return width + 4 * (len(parts) - 1)  # gaps


def check(paths):
    errors, warnings = [], []
    seen_ids, seen_words, seen_texts = {}, {}, {}
    total = 0

    for path in paths:
        with open(path, "rb") as f:
            raw = f.read()
        if len(raw) > MAX_FILE:
            errors.append(f"{path}: {len(raw) // 1024} KB (max {MAX_FILE // 1024} KB)")
        data = json.loads(raw)
        words = data.get("words")
        if not isinstance(words, list):
            errors.append(f"{path}: top level must be {{\"words\": [...]}}")
            continue
        last_id = 0
        for w in words:
            total += 1
            wid = w.get("id")
            name = w.get("word", "?")
            where = f"{path} #{wid} {name}"

            def err(msg):
                errors.append(f"{where}: {msg}")

            def warn(msg):
                warnings.append(f"{where}: {msg}")

            # ids and words
            if not isinstance(wid, int) or wid < 1:
                err("id must be a positive integer")
            elif wid in seen_ids:
                err(f"id already used by {seen_ids[wid]}")
            else:
                seen_ids[wid] = name
                if wid <= last_id:
                    warn("ids are not in ascending order")
                last_id = wid
            if not isinstance(name, str) or not name.strip():
                err("word is missing")
            elif name.lower() in seen_words:
                err(f"duplicate word (also id {seen_words[name.lower()]})")
            else:
                seen_words[name.lower()] = wid

            # simple fields
            for key in ("sound", "pos", "level", "topic", "register", "meaning", "plain"):
                if not isinstance(w.get(key), str) or not w[key].strip():
                    err(f"{key} is missing")
            if w.get("pos") not in POS:
                err(f"pos must be one of {sorted(POS)}")
            if w.get("level") not in LEVELS:
                err("level must be C1 or C2")
            if w.get("topic") not in TOPICS:
                err(f"topic '{w.get('topic')}' is not in the topic list")
            if w.get("register") not in REGISTERS:
                err("register must be formal, neutral or spoken")
            spoken = w.get("register") == "spoken"
            if spoken and w.get("topic") != "speaking":
                err("a spoken expression has topic 'speaking'")
            if not spoken and w.get("topic") == "speaking":
                err("topic 'speaking' is only for spoken expressions")
            if len(w.get("meaning", "")) > MAX_MEANING:
                err(f"meaning is {len(w['meaning'])} characters (max {MAX_MEANING})")
            if len(w.get("plain", "")) > MAX_PLAIN:
                err(f"plain is {len(w['plain'])} characters (max {MAX_PLAIN})")

            # sound: hyphen-split syllables, exactly one stressed syllable in capitals
            sound = w.get("sound", "")
            parts = sound.split("-")
            if any(not re.fullmatch(r"[a-zA-Z']+", p) for p in parts):
                err(f"sound '{sound}' has an empty or invalid syllable")
            stressed = [p for p in parts if p.isupper()]
            if len(parts) > 1 and len(stressed) != 1:
                err(f"sound '{sound}' needs exactly one stressed syllable in capitals")
            if tag_width(sound) > MAX_TAGS:
                warn(f"syllable tags about {tag_width(sound):.0f} pt wide (max {MAX_TAGS})")

            # family and pairs
            family = w.get("family")
            if not isinstance(family, list) or not all(isinstance(x, str) for x in family):
                err("family must be a list of strings")
                family = []
            pairs = w.get("pairs")
            if not isinstance(pairs, list) or not 2 <= len(pairs) <= 3:
                err("pairs must list 2 or 3 partner phrases")
                pairs = []
            for p in pairs:
                if len(p) > MAX_PAIR:
                    err(f"pair '{p}' is {len(p)} characters (max {MAX_PAIR})")

            # examples
            ex = w.get("examples")
            if not isinstance(ex, list) or len(ex) != 6:
                err("examples must have exactly 6 sentences")
                continue
            ctxs = [e.get("ctx") for e in ex]
            if spoken:
                # only 4 spoken contexts exist, so they repeat; at least 3 different ones
                if not set(ctxs) <= SPOKEN_CTX or len(set(ctxs)) < 3:
                    err(f"spoken examples need 3+ contexts, all from {sorted(SPOKEN_CTX)}, got {ctxs}")
            elif len(set(ctxs)) != 6 or not set(ctxs) <= CTX:
                err(f"examples need 6 different contexts from {sorted(CTX)}, got {ctxs}")
            if w.get("topic") == "data" and "W1" not in ctxs:
                warn("data word has no W1 (Task 1) sentence")
            stems = {name.lower()[:4]} | {f.lower()[:4] for f in family}
            for e in ex:
                text = e.get("text", "")
                # a sentence whose marked word is another part of speech carries its own pos,
                # which the gap-fill hint shows; word-form sentences always need one
                if "pos" in e and e["pos"] not in POS:
                    err(f"sentence pos '{e['pos']}' must be one of {sorted(POS)}: {text}")
                if e.get("ctx") == "form" and "pos" not in e:
                    err(f"form sentence needs its own pos: {text}")
                marks = MARK.findall(text)
                if len(marks) != 1:
                    err(f"sentence needs exactly one {{target}}: {text}")
                    continue
                token = marks[0].lower()
                if not any(token.startswith(s) for s in stems):
                    err(f"marked word '{marks[0]}' does not match the word or its family: {text}")
                plain = MARK.sub(r"\1", text)
                if len(plain) > MAX_SENTENCE:
                    err(f"sentence is {len(plain)} characters (max {MAX_SENTENCE}): {plain}")
                key = plain.lower()
                if key in seen_texts:
                    err(f"duplicate sentence (also in {seen_texts[key]}): {plain}")
                else:
                    seen_texts[key] = name
                if not re.search(r"[.!?]$", plain):
                    warn(f"sentence does not end with punctuation: {plain}")

    for line in warnings:
        print("warning:", line)
    for line in errors:
        print("error:", line)
    print(f"{total} words checked, {len(errors)} errors, {len(warnings)} warnings")
    return 1 if errors else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(check(sys.argv[1:]))

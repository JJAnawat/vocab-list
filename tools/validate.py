#!/usr/bin/env python3
"""Check vocab deck files against the widget's word format.

Usage: python3 tools/validate.py deck-00.json [deck-01.json ...]
Exits 1 if any error is found. Warnings do not fail the run.

A deck file is {"words": [...]}. manifest.json lists the deck files and a version number;
raise the version whenever a deck changes, so the widget rebuilds its cards. Each word has:
  id        positive integer, unique across all files, ascending
  word      the headword, unique (any case)
  sound     a respelling split into syllables by "-", the one stressed syllable in capitals: "uhn-PRES-i-den-tid"
  pos       noun | verb | adjective | adverb | phrasal verb | expression
  level     C1 | C2
  topic     one of TOPICS; "speaking" exactly when register is "spoken"
  register  formal | neutral | spoken
  meaning   up to MAX_MEANING characters
  plain     the paraphrase prompt, up to MAX_PLAIN characters, without the headword in it
  family    a list of related words
  pairs     2 or 3 partner phrases that use the headword itself, up to MAX_PAIR characters each
  examples  exactly 6 of {"ctx", "text"}; the text marks the headword once, as {word}, inflected
            if needed but never a relative or another part of speech, and has no "pos" of its own.
            Written words: 6 different contexts from CTX. Spoken expressions: 3 or more from SPOKEN_CTX.
"""
import json
import re
import sys

POS = {"noun", "verb", "adjective", "adverb", "phrasal verb", "expression"}
LEVELS = {"C1", "C2"}
REGISTERS = {"formal", "neutral", "spoken"}
TOPICS = {"data", "general", "environment", "education", "technology", "health", "cities",
          "work", "crime", "globalisation", "media", "government", "science", "culture", "speaking"}
CTX = {"W1", "W2", "S3", "reading", "news", "pair"}
SPOKEN_CTX = {"S1", "S2", "S3", "chat"}   # spoken expressions: speaking parts 1-3 and everyday talk
TEXT_FIELDS = ("sound", "pos", "level", "topic", "register", "meaning", "plain")

# sizes the widget can show without cutting
MAX_FILE = 400 * 1024   # bytes; the widget reads at most 512 KB per file
MAX_MEANING = 32        # 1 line at 15 pt semibold in the medium widget
MAX_PLAIN = 40          # paraphrase prompt, 2 lines on the card front
MAX_PAIR = 33           # 1 line at 15 pt
MAX_SENTENCE = 72       # 2 lines at 13 pt, plus the quote marks the widget adds
MAX_TAGS = 260          # estimated width in points of the syllable tags at 15 pt

MARK = re.compile(r"\{([^{}]+)\}")

# irregular verb forms; a headword that ends in one of these bases (overtake, undergo) gets them too
IRREGULAR = {
    "take": ["took", "taken"], "go": ["went", "gone"], "stand": ["stood"], "make": ["made"],
    "get": ["got", "gotten"], "ring": ["rang", "rung"], "come": ["came"], "give": ["gave", "given"],
    "rise": ["rose", "risen"], "fall": ["fell", "fallen"], "grow": ["grew", "grown"],
    "draw": ["drew", "drawn"], "drive": ["drove", "driven"], "break": ["broke", "broken"],
    "bring": ["brought"], "think": ["thought"], "seek": ["sought"], "hold": ["held"], "keep": ["kept"],
    "lead": ["led"], "leave": ["left"], "run": ["ran"], "see": ["saw", "seen"], "write": ["wrote", "written"],
    "shrink": ["shrank", "shrunk"], "strike": ["struck"], "teach": ["taught"], "tell": ["told"],
    "spend": ["spent"], "buy": ["bought"], "pay": ["paid"], "say": ["said"], "find": ["found"],
    "can't": ["couldn't"], "won't": ["wouldn't"], "is": ["are", "was", "were", "'s"],
}
# pronoun slots: a spoken expression or a partner phrase may swap one of these for another
SLOTS = {"my", "your", "his", "her", "its", "our", "their", "i", "you", "he", "she", "it", "we", "they",
         "that", "this", "i'm", "you're", "he's", "she's", "we're", "they're", "i'd", "someone", "something"}


# --- word matching -----------------------------------------------------------------------------

def forms(word):
    """The word and its inflections: plurals, verb forms, comparatives."""
    w = word.lower()
    out = {w, w + "s", w + "es", w + "d", w + "ed", w + "ing", w + "er", w + "est", w + "'s", w + "s'"}
    if w.endswith("e"):
        out |= {w[:-1] + "ing", w[:-1] + "er", w[:-1] + "est"}
    if w.endswith("y") and len(w) > 2 and w[-2] not in "aeiou":
        out |= {w[:-1] + "ies", w[:-1] + "ied", w[:-1] + "ier", w[:-1] + "iest"}
    if len(w) > 2 and w[-1] not in "aeiouwxy" and w[-2] in "aeiou":
        out |= {w + w[-1] + "ed", w + w[-1] + "ing", w + w[-1] + "er"}
    if w.endswith("is"):
        out.add(w[:-2] + "es")   # hypothesis -> hypotheses
    if w.endswith("on") or w.endswith("um"):
        out.add(w[:-2] + "a")    # phenomenon -> phenomena, curriculum -> curricula
    for base, extra in IRREGULAR.items():
        if w.endswith(base):
            out |= {w[:len(w) - len(base)] + x for x in extra}
    return out


def words_of(text):
    """Lower-case words, split on spaces and hyphens, with outer punctuation removed."""
    text = text.lower().replace("’", "'")
    return [t.strip(".,;:!?\"()") for t in re.split(r"[\s\-]+", text) if t.strip(".,;:!?\"()")]


def is_form(token, head):
    """The marked text is the headword itself, inflected, word for word."""
    t, h = words_of(token), words_of(head)
    return len(t) == len(h) and all(a == b or a in forms(b) for a, b in zip(t, h))


def holds(text, head, spare):
    """The headword's words appear in order in text, inflected; pronouns may change; at most spare extra words."""
    t, h = words_of(text), words_of(head)
    i = 0
    for b in h:
        while i < len(t) and not (t[i] == b or t[i] in forms(b) or (b in SLOTS and t[i] in SLOTS)):
            i += 1
        if i == len(t):
            return False
        i += 1
    return len(t) - len(h) <= spare


def tag_width(sound):
    """Rough width of the syllable tags, as the widget checker measures text."""
    parts = sound.split("-")
    width = 0.0
    for p in parts:
        width += sum(10.5 if c.isupper() else 9.0 for c in p) + 12  # letters + padding
    return width + 4 * (len(parts) - 1)  # gaps


# --- the checks, one part of a word each; err() fails the run, warn() only reports ---------------

def check_identity(w, wid, name, seen, err, warn):
    """A unique, ascending id and a unique headword."""
    if not isinstance(wid, int) or wid < 1:
        err("id must be a positive integer")
    elif wid in seen["ids"]:
        err(f"id already used by {seen['ids'][wid]}")
    else:
        seen["ids"][wid] = name
        if wid <= seen["last_id"]:
            warn("ids are not in ascending order")
        seen["last_id"] = wid
    if not isinstance(name, str) or not name.strip():
        err("word is missing")
    elif name.lower() in seen["words"]:
        err(f"duplicate word (also id {seen['words'][name.lower()]})")
    else:
        seen["words"][name.lower()] = wid


def check_fields(w, name, err):
    """The text fields: present, from their lists, short enough; the prompt doesn't give the word away."""
    for key in TEXT_FIELDS:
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
    # the paraphrase prompt is the question on the card: it must not give the word away
    plain_words = words_of(w.get("plain", ""))
    for part in words_of(name if isinstance(name, str) else ""):
        if len(part) >= 4 and part not in SLOTS and any(p.startswith(part[:5]) for p in plain_words):
            err(f"plain '{w['plain']}' gives away '{part}'")


def check_sound(sound, err, warn):
    """Hyphen-split syllables, exactly one stressed syllable in capitals, tags that fit."""
    parts = sound.split("-")
    if any(not re.fullmatch(r"[a-zA-Z']+", p) for p in parts):
        err(f"sound '{sound}' has an empty or invalid syllable")
    stressed = [p for p in parts if p.isupper()]
    if len(parts) > 1 and len(stressed) != 1:
        err(f"sound '{sound}' needs exactly one stressed syllable in capitals")
    if tag_width(sound) > MAX_TAGS:
        warn(f"syllable tags about {tag_width(sound):.0f} pt wide (max {MAX_TAGS})")


def check_family_and_pairs(w, name, err):
    """A list of related words; 2 or 3 partner phrases, each using the headword itself (pairing cards show them)."""
    family = w.get("family")
    if not isinstance(family, list) or not all(isinstance(x, str) for x in family):
        err("family must be a list of strings")
    pairs = w.get("pairs")
    if not isinstance(pairs, list) or not 2 <= len(pairs) <= 3:
        err("pairs must list 2 or 3 partner phrases")
        pairs = []
    for p in pairs:
        if len(p) > MAX_PAIR:
            err(f"pair '{p}' is {len(p)} characters (max {MAX_PAIR})")
        if not holds(p, name, spare=6):
            err(f"pair '{p}' does not use '{name}' itself")


def check_examples(w, name, seen_texts, err, warn):
    """6 sentences from the right contexts, each marking the headword itself once, short and not repeated anywhere."""
    ex = w.get("examples")
    if not isinstance(ex, list) or len(ex) != 6:
        err("examples must have exactly 6 sentences")
        return
    spoken = w.get("register") == "spoken"
    ctxs = [e.get("ctx") for e in ex]
    if spoken:
        # only 4 spoken contexts exist, so they repeat; at least 3 different ones
        if not set(ctxs) <= SPOKEN_CTX or len(set(ctxs)) < 3:
            err(f"spoken examples need 3+ contexts, all from {sorted(SPOKEN_CTX)}, got {ctxs}")
    elif len(set(ctxs)) != 6 or not set(ctxs) <= CTX:
        err(f"examples need 6 different contexts from {sorted(CTX)}, got {ctxs}")
    if w.get("topic") == "data" and "W1" not in ctxs:
        warn("data word has no W1 (Task 1) sentence")
    for e in ex:
        text = e.get("text", "")
        # the headword itself, in its own part of speech: no relatives ("precedent" for "unprecedented"),
        # no other part of speech ("consecutively" for "consecutive")
        if "pos" in e:
            err(f"sentence has its own pos '{e['pos']}'; use the word as its own part of speech ({w.get('pos')}): {text}")
        marks = MARK.findall(text)
        if len(marks) != 1:
            err(f"sentence needs exactly one {{target}}: {text}")
            continue
        token = marks[0]
        # spoken expressions may change a pronoun or take an object inside ("take it for granted")
        if not (holds(token, name, spare=3) if spoken else is_form(token, name)):
            err(f"marked '{token}' is not a form of '{name}': {text}")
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


# --- the run -----------------------------------------------------------------------------------

def check(paths):
    errors, warnings = [], []
    seen = {"ids": {}, "words": {}, "texts": {}, "last_id": 0}   # across all files; last_id restarts per file
    total = 0
    for path in paths:
        with open(path, "rb") as f:
            raw = f.read()
        if len(raw) > MAX_FILE:
            errors.append(f"{path}: {len(raw) // 1024} KB (max {MAX_FILE // 1024} KB)")
        words = json.loads(raw).get("words")
        if not isinstance(words, list):
            errors.append(f"{path}: top level must be {{\"words\": [...]}}")
            continue
        seen["last_id"] = 0
        for w in words:
            total += 1
            wid, name = w.get("id"), w.get("word", "?")
            where = f"{path} #{wid} {name}"
            err = lambda msg: errors.append(f"{where}: {msg}")
            warn = lambda msg: warnings.append(f"{where}: {msg}")
            check_identity(w, wid, name, seen, err, warn)
            check_fields(w, name, err)
            check_sound(w.get("sound", ""), err, warn)
            check_family_and_pairs(w, name, err)
            check_examples(w, name, seen["texts"], err, warn)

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

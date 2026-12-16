"""Prompt recall (ADR-0048): pointers to the ADRs, wiki entries and reuse rules a prompt touches.

Usage: python3 -I recall.py <repo-root> <shown-file|-> <max-lines> <max-chars> [<state-dir>|-]
(prompt JSON text on stdin; the state directory holds the machine-local Applies-to cache and
defaults to the shown file's directory)

stdin carries the payload from the `"prompt"` key onward, cut at a fixed size; the first JSON string
in it is the prompt. Matches it against the three retrieval indexes and prints at most <max-lines>
`[DEVTEAM:RECALL]` lines, best first, within <max-chars>. Each pointer is printed once per session:
<shown-file> lists the keys already delivered and receives the new ones. Pointers only, never a body.

An entry is shown when the prompt shares two of its keywords, or one keyword found in its title or
name, or, in any language (ADR-0109), when the prompt names it exactly: an ADR number, a repo path or
file name matching an Accepted ADR's `**Applies to:**` globs, or an identifier equal to a keyword.
When more entries pass than fit, the last line says how many were left out and where to look. Any
error prints nothing and exits 0.
"""

import json
import os
import re
import sys
import tempfile

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
import docs_root  # noqa: E402
import index_lint  # noqa: E402

PREFIX = "[DEVTEAM:RECALL]"
WORD_RE = re.compile(r"[a-z0-9]+")
READ_WHEN_MAX = 160
STOP = frozenset(
    "about after again also because before between being could every first from have into more most "
    "must never other should still than that their then there these they this those through under "
    "until when where which while with without would your".split()
)


def stem(word):
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 5 and word.endswith("ing"):
        return word[:-3]
    if len(word) > 4 and word.endswith("ed"):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def stems(text):
    return [stem(w) for w in WORD_RE.findall(text.lower())]


def prompt_text(raw):
    """The first JSON string in `raw`, decoded; best effort when the cut falls inside it."""
    start = raw.find('"')
    if start < 0:
        return ""
    i, n = start + 1, len(raw)
    while i < n:
        if raw[i] == "\\":
            i += 2
            continue
        if raw[i] == '"':
            break
        i += 1
    body = raw[start + 1 : i]
    try:
        return json.loads('"' + body + '"')
    except ValueError:
        return body.replace("\\n", " ").replace("\\t", " ").replace('\\"', '"')


def contains(seq, sub):
    size = len(sub)
    return size > 0 and any(seq[i : i + size] == sub for i in range(len(seq) - size + 1))


def score(prompt_stems, keywords, title_stems):
    """(matched keyword count, whether one of them is in the title) -> a rank, or 0 below the bar."""
    matched = strong = 0
    for kw in keywords:
        parts = stems(kw)
        if not parts or (len(parts) == 1 and len(parts[0]) < 3):
            continue
        if contains(prompt_stems, parts):
            matched += 1
            if all(p in title_stems for p in parts):
                strong += 1
    if matched >= 2 or strong >= 1:
        return matched * 2 + strong * 3
    return 0


def matched_terms(prompt_stems, keywords):
    """The keywords the prompt shares: the search terms the overflow line suggests."""
    found = []
    for kw in keywords:
        parts = stems(kw)
        if parts and not (len(parts) == 1 and len(parts[0]) < 3) and contains(prompt_stems, parts):
            found.append(kw)
    return found


# Language-neutral signals (ADR-0109): present in the prompt whatever language it is written in.
_TICKS = re.compile(r"`([^`\n]{2,200})`")
_PATH = re.compile(r"(?<![\w./-])(?:\./)?[\w.-]+(?:/[\w.-]+)+")
_FILE = re.compile(r"(?<![\w/.-])[\w-]+(?:\.[\w-]+)*\.[A-Za-z][A-Za-z0-9]{0,7}(?![\w/-])")
_ADR_NO = re.compile(r"\badr[-\s]?0*(\d{1,4})\b", re.I)
_BARE_NO = re.compile(r"(?<![\w.-])(0\d{3})(?![\w.-])")
_PLAIN = re.compile(r"[\w.-]+")
_TOKEN_MAX = 200
SIGNAL_NUMBER, SIGNAL_APPLIES, SIGNAL_KEYWORD = 12, 8, 6
CACHE_NAME = ".recall-applies-to.json"
_APPLIES_LINE = re.compile(r"^\*\*Applies to(?::\*\*|\*\*:)")
MAX_PATTERNS, MAX_PATTERN_LEN, HEADER_BYTES = 50, 200, 16384
TERM_RE = re.compile(r"[^\w .-]")
#: Hostile-index bounds: ADR globs come from repo text, so glob work is capped in total.
GLOB_STEP_BUDGET, MAX_PROMPT_PATHS = 150000, 20


def _norm(token):
    token = token.strip().lower().replace("\\", "/")
    while token.startswith("./"):
        token = token[2:]
    return token


def signals(prompt):
    """(ADR numbers, repo-style paths, file names, every identifier) the prompt names, lowercased."""
    text = prompt[:16384]
    numbers = {int(n) for n in _ADR_NO.findall(text)} | {int(n) for n in _BARE_NO.findall(text)}
    paths, names, idents = set(), set(), set()
    for span in _TICKS.findall(text):
        span = _norm(" ".join(span.split()))
        if len(span) < 4 or len(span) > _TOKEN_MAX:
            continue
        idents.add(span)
        if " " in span:
            continue
        if "/" in span:
            paths.add(span.rstrip("/"))
        elif _PLAIN.fullmatch(span) and (len(span) >= 5 or "." in span):
            names.add(span)
    for token in _PATH.findall(text):
        token = _norm(token).rstrip("/")
        if 3 <= len(token) <= _TOKEN_MAX:
            paths.add(token)
            idents.add(token)
    for token in _FILE.findall(text):
        token = _norm(token)
        if 3 <= len(token) <= _TOKEN_MAX:
            names.add(token)
            idents.add(token)
    for path in list(paths):
        base = path.rsplit("/", 1)[-1]
        if len(base) >= 3:
            names.add(base)
            idents.add(base)
    return numbers, paths, names, idents


def glob_match(pattern, text, budget=None):
    """`*` any run (also `/`), `?` one character, anything else literal.

    Greedy backtracking, worst case O(len(pattern) * len(text)). `budget` is a one-element list of
    remaining steps shared across calls; when it runs out the match fails closed (returns False).
    """
    p = t = 0
    star = mark = -1
    while t < len(text):
        if budget is not None:
            budget[0] -= 1
            if budget[0] < 0:
                return False
        if p < len(pattern) and pattern[p] == "*":
            star, mark = p, t
            p += 1
        elif p < len(pattern) and (pattern[p] == "?" or pattern[p] == text[t]):
            p += 1
            t += 1
        elif star >= 0:
            mark += 1
            t = mark
            p = star + 1
        else:
            return False
    while p < len(pattern) and pattern[p] == "*":
        p += 1
    return p == len(pattern)


def applies_globs(header_text):
    """The backticked globs of an ADR's `**Applies to:**` line, parsed as scripts/hooks/stop/03h does."""
    for line in header_text.splitlines():
        if _APPLIES_LINE.match(line):
            found = re.findall(r"`([^`\n]+)`", line[:2000])
            return [_norm(g) for g in found if 0 < len(g) <= MAX_PATTERN_LEN][:MAX_PATTERNS]
    return []


def _applies_key(readme, directory):
    stat = os.stat(readme)
    newest = count = 0
    with os.scandir(directory) as entries:
        for entry in entries:
            if entry.name.endswith(".md"):
                count += 1
                newest = max(newest, entry.stat().st_mtime_ns)
    return [stat.st_mtime_ns, stat.st_size, newest, count]


def applies_map(root, directory, accepted, state_dir):
    """{ADR file name: [globs]} for the Accepted ADRs, read from the machine-local cache when its key holds.

    The key is the index README's modification time and size plus the newest ADR file time and the
    file count, so an edit to a header line invalidates it as well. Written atomically (temp file in
    the same directory, then rename). This script runs standalone under `python3 -I`, so it does not
    import devteam.jsonio, and the cache is a dot-prefixed machine-local file, not a store record.
    """
    cache = os.path.join(state_dir, CACHE_NAME) if state_dir else ""
    try:
        key = _applies_key(os.path.join(directory, "README.md"), directory)
    except OSError:
        return {}
    if cache and index_lint.regular(cache):
        try:
            with open(cache, encoding="utf-8") as handle:
                data = json.load(handle)
            if data.get("key") == key and data.get("dir") == directory:
                return {n: g for n, g in data.get("map", {}).items() if isinstance(g, list)}
        except (OSError, ValueError, AttributeError):
            pass
    mapping = {}
    if index_lint.inside(root, directory):
        for name in accepted:
            path = os.path.join(directory, name)
            if not index_lint.plain_entry(name) or not index_lint.regular(path):
                continue
            try:
                with open(path, encoding="utf-8", errors="replace") as handle:
                    head = handle.read(HEADER_BYTES)
            except OSError:
                continue
            globs = applies_globs(head)
            if globs:
                mapping[name] = globs
    if cache and not os.path.islink(cache) and os.path.isdir(state_dir):
        try:
            fd, tmp = tempfile.mkstemp(prefix=CACHE_NAME + ".", suffix=".tmp", dir=state_dir)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump({"v": 1, "key": key, "dir": directory, "map": mapping}, handle)
                os.replace(tmp, cache)
            except OSError:
                os.unlink(tmp)
        except OSError:
            pass
    return mapping


def signal_rank(meta, keywords, sig, budget=None):
    """(rank, terms) from the exact, language-neutral signals; 0 when none applies."""
    numbers, paths, names, idents = sig
    if budget is None:
        budget = [GLOB_STEP_BUDGET]
    paths = sorted(paths)[:MAX_PROMPT_PATHS]
    rank, terms = 0, []
    if meta.get("number") is not None and meta["number"] in numbers:
        rank += SIGNAL_NUMBER
        terms.append("ADR-{:04d}".format(meta["number"]))
    for glob in meta.get("globs", ()):
        last = glob.rsplit("/", 1)[-1]
        literal = "*" not in last and "?" not in last
        if any(glob_match(glob, p, budget) for p in paths if budget[0] > 0) or (literal and last in names):
            rank += SIGNAL_APPLIES
            terms.append(glob)
            break
    hits = [k.strip().lower() for k in keywords if len(k.strip()) >= 4 and k.strip().lower() in idents]
    rank += SIGNAL_KEYWORD * min(len(hits), 2)
    terms.extend(hits[:2])
    return rank, terms


def clip(text, size):
    text = " ".join(text.split())
    return text if len(text) <= size else text[: size - 1].rstrip() + "…"


def adr_candidates(root, docs, state_dir=""):
    directory = index_lint.adr_dir(root, docs)
    text = index_lint.read(os.path.join(directory, "README.md")) if directory else None
    if text is None:
        return
    rel = os.path.relpath(directory, root).replace(os.sep, "/")
    rows = {n: c for n, c in index_lint.index_rows(text).items() if len(c) >= 3 and c[0].lower().startswith("accepted")}
    globs = applies_map(root, directory, list(rows), state_dir)
    for name, cells in rows.items():
        base = name[:-3] if name.endswith(".md") else name
        title = re.sub(r"^(?:adr-)?\d+-", "", base, flags=re.I)
        number = re.match(r"(?:adr-)?(\d+)-", base, re.I)
        meta = {"number": int(number.group(1)) if number else None, "globs": globs.get(name, ()), "index": rel + "/README.md"}
        yield "{}/{}".format(rel, name), "ADR", cells[1].split(","), stems(title.replace("-", " ")), cells[2], meta


def wiki_candidates(root, docs, state_dir=""):
    wiki = os.path.join(root, docs, "wiki")
    text = index_lint.read(os.path.join(wiki, "README.md")) if index_lint.inside(root, wiki) else None
    if text is None:
        return
    meta = {"index": "{}/wiki/README.md".format(docs)}
    for name, cells in index_lint.index_rows(text).items():
        if len(cells) < 2:
            continue
        slug = os.path.splitext(name)[0].replace("/", " ").replace("-", " ").replace("_", " ")
        yield "{}/wiki/{}".format(docs, name), "wiki", cells[0].split(","), stems(slug), cells[1], meta


def reuse_candidates(root, docs, state_dir=""):
    try:
        rel = docs_root.doc_path(root, "reuse-guidelines")
    except (KeyError, OSError, ValueError):
        rel = ""
    text = index_lint.read(os.path.join(root, rel)) if rel else None
    if text is None:
        return
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or not line.lstrip().startswith("|") or cells[0] in ("name", "") or set(cells[0]) <= {"-"}:
            continue
        name, rule = cells[0], cells[2]
        name_words = name.replace("_", " ").replace("-", " ").replace(".", " ")
        rule_words = [w for w in WORD_RE.findall(rule.lower()) if len(w) >= 7 and w not in STOP]
        keywords = [w for w in name_words.split() if len(w) >= 5] + rule_words
        yield "{}#{}".format(rel, name), "reuse rule", keywords, stems(name_words), clip(rule, READ_WHEN_MAX), {"index": rel}


#: Control and invisible format characters (bidi overrides, zero-width, line/paragraph separators, tag
#: characters, variation selectors); mirrors devteam.tasks._INVISIBLE, kept as escapes because this script
#: runs standalone and must stay free of raw bidi characters. Index text becomes model context, so it is
#: stripped from every emitted line.
INVISIBLE = re.compile(
    "[\u0000-\u001f\u007f-\u009f\u00ad\u061c\u180e\u200b-\u200f\u2028-\u202e"
    "\u2060-\u2064\u2066-\u206f\ufe00-\ufe0f\ufeff\U000e0000-\U000e007f]"
)


def overflow_line(left):
    """One line naming how many matches did not fit and the lookup that lists them."""
    terms = []
    for _kind, _index, found in left:
        for term in found:
            term = " ".join(TERM_RE.sub(" ", term).split())
            if term and term.lower() not in (t.lower() for t in terms):
                terms.append(term)
    terms = terms[:3]
    joined = " ".join(terms)
    lookups = []
    for _kind, index, _found in left:
        command = 'grep -i -e "{}" {}'.format(terms[0] if terms else "<terms>", index)
        if command not in lookups:
            lookups.append(command)
    return "{} +{} more matched, not shown: {}".format(PREFIX, len(left), " or ".join(lookups[:2]))


def main(argv):
    root, shown_path, max_lines, max_chars = argv[1], argv[2], int(argv[3]), int(argv[4])
    state_dir = argv[5] if len(argv) > 5 and argv[5] != "-" else ""
    if not state_dir and shown_path != "-":
        state_dir = os.path.dirname(os.path.abspath(shown_path))
    prompt = prompt_text(sys.stdin.read())
    if len(prompt.strip()) < 12:
        return
    docs = docs_root.write_root(root)
    shown = set()
    if shown_path != "-" and index_lint.regular(shown_path):
        with open(shown_path, encoding="utf-8", errors="replace") as handle:
            shown = {line.rstrip("\n") for line in handle}
    prompt_stems = stems(prompt)
    sig = signals(prompt)
    ranked = []
    budget = [GLOB_STEP_BUDGET]
    for source in (adr_candidates, wiki_candidates, reuse_candidates):
        for pointer, kind, keywords, title, read_when, meta in source(root, docs, state_dir):
            key = "recall:" + pointer
            if key in shown:
                continue
            keywords = [k.strip() for k in keywords if k.strip()]
            rank = score(prompt_stems, keywords, set(title))
            extra, extra_terms = signal_rank(meta, keywords, sig, budget)
            if rank or extra:
                found = matched_terms(prompt_stems, keywords) + extra_terms
                line = "{} {} ({}) — {}".format(PREFIX, pointer, kind, clip(read_when, READ_WHEN_MAX))
                ranked.append((-(rank + extra), len(ranked), key, line, (kind, meta.get("index", ""), found)))
    ranked.sort()
    out, used = [], 0
    for _neg, _pos, key, line, _info in ranked:
        line = INVISIBLE.sub("", line)
        if len(out) >= max_lines or used + len(line) + 1 > max_chars:
            break
        out.append((key, line))
        used += len(line) + 1
    extra_line = ""
    if len(out) < len(ranked):
        # The overflow line takes the place of the lowest-ranked pointer: drop pointers until it fits.
        while True:
            left = [info for _n, _p, _k, _l, info in ranked[len(out) :]]
            extra_line = INVISIBLE.sub("", overflow_line(left))
            if len(out) + 1 <= max_lines and used + len(extra_line) + 1 <= max_chars:
                break
            if not out:
                extra_line = ""
                break
            used -= len(out.pop()[1]) + 1
    if not out and not extra_line:
        return
    if out and shown_path != "-" and not os.path.islink(shown_path):
        try:
            fd = os.open(shown_path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write("".join(key + "\n" for key, _ in out))
        except OSError:
            pass
    sys.stdout.write("".join(line + "\n" for _, line in out) + (extra_line + "\n" if extra_line else ""))


if __name__ == "__main__":
    try:
        main(sys.argv)
    except Exception:  # noqa: BLE001 — recall never disturbs a prompt
        pass
    sys.exit(0)

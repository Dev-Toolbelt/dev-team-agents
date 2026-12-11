"""A linear shell word splitter shared by the hooks' command readers.

``shlex`` grows each word by string concatenation, which is quadratic on one long word, and a PreToolUse
hook that outruns its provider's timeout lets the call through (opencode refuses it). ``shell_words`` returns what ``shlex`` returns
on the two configurations the hooks use and is linear in the length of the text.
"""

from __future__ import annotations

import re

_WHITESPACE = " \t\r\n"
_PUNCTUATION = "();<>|&"
_PLAIN_RUN = re.compile(r"[^ \t\r\n'\"\\]+")
_PLAIN_RUN_PUNCT = re.compile(r"[^ \t\r\n'\"\\();<>|&]+")
_PUNCT_RUN = re.compile(r"[();<>|&]+")
_SINGLE_QUOTED = re.compile(r"[^']*'")
_DOUBLE_QUOTED_RUN = re.compile(r'[^"\\]*')


def shell_words(text, punctuation=False):
    """``text`` split into words, equal to ``shlex.split(text)`` or, with ``punctuation``, to a POSIX
    ``shlex.shlex(text, posix=True, punctuation_chars=True)`` with ``whitespace_split`` on and no comment
    character, but linear in the length of ``text``: ``shlex`` grows each word by string concatenation, which is
    quadratic on one long word. Raises ``ValueError`` on an unclosed quote or a trailing backslash."""
    plain = _PLAIN_RUN_PUNCT if punctuation else _PLAIN_RUN
    words, parts, open_word, i, n = [], [], False, 0, len(text)
    while i < n:
        ch = text[i]
        if ch in _WHITESPACE:
            if open_word:
                words.append("".join(parts))
                parts, open_word = [], False
            i += 1
        elif ch == "\\":
            if i + 1 >= n:
                raise ValueError("No escaped character")
            parts.append(text[i + 1])
            open_word, i = True, i + 2
        elif ch == "'":
            end = _SINGLE_QUOTED.match(text, i + 1)
            if end is None:
                raise ValueError("No closing quotation")
            parts.append(text[i + 1:end.end() - 1])
            open_word, i = True, end.end()
        elif ch == '"':
            i += 1
            while True:
                run = _DOUBLE_QUOTED_RUN.match(text, i)
                parts.append(run.group())
                i = run.end()
                if i >= n:
                    raise ValueError("No closing quotation")
                if text[i] == '"':
                    i += 1
                    break
                if i + 1 >= n:
                    raise ValueError("No escaped character")
                escaped = text[i + 1]
                parts.append(escaped if escaped in '\\"' else "\\" + escaped)
                i += 2
            open_word = True
        elif punctuation and ch in _PUNCTUATION:
            if open_word:
                words.append("".join(parts))
                parts, open_word = [], False
            run = _PUNCT_RUN.match(text, i)
            words.append(run.group())
            i = run.end()
        else:
            run = plain.match(text, i)
            parts.append(run.group())
            open_word, i = True, run.end()
    if open_word:
        words.append("".join(parts))
    return words

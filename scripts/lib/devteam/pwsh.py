"""PowerShell's reading of a shell command, for the autopilot guard (ADR-0089).

Claude Code on Windows has a ``PowerShell`` tool, and the ``bash`` tool of opencode and Codex runs PowerShell
there, so the guard reads every shell command this way too, on top of the POSIX reading. A coarse best-effort
split, not a parser: backslash is a plain character, a backtick escapes, ``{}``/``()`` end a statement, and a
quote with no closing one is a plain character (so an apostrophe in prose hides nothing after it). Linear in the
length of the text.
"""

from __future__ import annotations

import base64
import os
import re
import shlex

_SINGLE = "'\u2018\u2019\u201a\u201b"
_DOUBLE = '"\u201c\u201d\u201e'
_PLAIN = re.compile(r"[^ \t\r\n;|&(){}<>`#@'\"\u2018-\u201e]+")
_SINGLE_END = re.compile("[{}]".format(_SINGLE))
_DOUBLE_STOP = re.compile("[`{}]".format(_DOUBLE))
_HERE_OPEN = re.compile(r"@([\"'])[ \t\r]*\n")
#: ``{}`` or a brace list. The first class excludes the comma, so a long unclosed list is not backtracked.
_LITERAL_BRACES = re.compile(r"\{(?:\}|[^{}\s;|,]*,[^{}\s;|]*\})")
_NULL_REDIRECT = re.compile(r"(?:(?<![\w$])[\d*])?>>?[ \t]*\$null\b", re.I)
_BRACE = re.compile(r"([{}])")
#: Redirect targets that write nothing (``nul`` is a file name off Windows).
_NULL_TARGETS = ("/dev/null", "$null") + (("nul",) if os.name == "nt" else ())
_QUOTES = {ord(c): "'" for c in _SINGLE[1:]}
_QUOTES.update({ord(c): '"' for c in _DOUBLE[1:]})

#: Cmdlet aliases, to the cmdlet's name. ``cmd``'s own spellings (``del``, ``rd``) are aliases too.
ALIASES = {
    "sc": "set-content", "ac": "add-content", "clc": "clear-content",
    "ri": "remove-item", "rm": "remove-item", "del": "remove-item", "erase": "remove-item", "rd": "remove-item",
    "rmdir": "remove-item", "mi": "move-item", "mv": "move-item", "move": "move-item", "cpi": "copy-item",
    "cp": "copy-item", "copy": "copy-item", "ren": "rename-item", "rni": "rename-item", "ni": "new-item",
    "md": "new-item", "mkdir": "new-item", "tee": "tee-object", "si": "set-item", "cli": "clear-item",
    "sp": "set-itemproperty", "epcsv": "export-csv", "iwr": "invoke-webrequest", "wget": "invoke-webrequest",
    "curl": "invoke-webrequest", "irm": "invoke-restmethod", "iex": "invoke-expression", "sl": "set-location",
    "cd": "set-location", "chdir": "set-location", "gci": "get-childitem", "ls": "get-childitem",
    "dir": "get-childitem", "saps": "start-process", "start": "start-process",
}
WRITERS = frozenset((
    "set-content", "add-content", "clear-content", "out-file", "remove-item", "move-item", "copy-item",
    "rename-item", "new-item", "tee-object", "set-item", "clear-item", "set-itemproperty", "export-csv",
    "export-clixml", "start-transcript",
))
_DOWNLOADS = ("invoke-webrequest", "invoke-restmethod")
_SKIPPED_VALUES = ("erroraction", "errorvariable", "warningaction", "warningvariable", "include", "exclude", "filter")
_MAX_DEPTH = 3
#: Parameters of ``powershell``/``pwsh`` that take a value, so the word after one is not the script.
_SHELL_VALUES = ("executionpolicy", "ep", "version", "windowstyle", "w","inputformat", "outputformat", "workingdirectory",
                 "wd", "configurationname", "psconsolefile", "settingsfile", "custompipename")


#: Parameters of ``Start-Process`` whose value is neither the program nor an argument of it.
_STARTED_VALUES = ("verb", "windowstyle", "workingdirectory", "redirectstandardinput", "redirectstandardoutput",
                   "redirectstandarderror", "credential", "environment", "erroraction", "errorvariable", "warningaction",
                   "warningvariable", "informationaction", "informationvariable", "outvariable", "outbuffer",
                   "pipelinevariable", "ea", "ev", "wa", "wv", "infa", "iv", "ov", "ob", "pv")


def _list_parts(word):
    """``word`` split at the commas that separate list items, not those a ``}`` closes. Linear."""
    pieces = _BRACE.split(word)
    found, item = [], []
    for i in range(0, len(pieces), 2):
        brace = pieces[i + 1] if i + 1 < len(pieces) else ""
        parts = [pieces[i]] if brace == "}" else pieces[i].split(",")
        item.append(parts[0])
        for part in parts[1:]:
            found.append("".join(item))
            item = [part]
        item.append(brace)
    found.append("".join(item))
    return [part for part in found if part]


class Command:
    """One command of a line: ``name`` (the cmdlet, or the program without path and ``.exe``), ``typed`` (the name
    before the alias table), ``args``, the ``redirects`` it writes, its ``pipeline`` number and whether a ``(``
    cut it (``grouped``: an argument of it is an expression, not a word). ``raw`` are all the statement's words,
    with the ``&`` or ``$x =`` before the program. ``via`` is the command that handed this one to another shell."""

    def __init__(self, typed, args, redirects, pipeline, grouped=False, raw=()):
        self.raw = list(raw)
        self.via = None
        self.typed = typed
        self.name = ALIASES.get(typed.lower(), typed.lower())
        self.args = args
        self.redirects = redirects
        self.pipeline = pipeline
        self.grouped = grouped

    def unknown_target(self):
        """Whether what it writes to may not be among its words: an expression or a splat."""
        return self.grouped or any(a.startswith("@") for a in self.args)

    def values(self):
        """The arguments that can name a path: not a parameter name, ``-Path:x`` as ``x``, a comma list split."""
        found = []
        for arg in self.args:
            if arg.startswith("-"):
                arg = arg.partition(":")[2]
            found.extend(_list_parts(arg))
        return found

    def writes(self):
        if self.name in WRITERS:
            return True
        return self.name in _DOWNLOADS and any(a.lower().startswith("-o") for a in self.args)

    def recursive(self):
        for arg in self.args:
            flag = arg.lower().partition(":")[0]
            if flag == "--recursive" or (len(flag) > 1 and flag[0] == "-" and "recurse".startswith(flag[1:])):
                return True
            if self.typed.lower() == "rm" and re.match(r"^-[dfiv]*r[dfirv]*$", flag):
                return True
            if flag == "/s" and self.typed.lower() in ("del", "erase", "rd", "rmdir"):
                return True
        return False

    def targets(self):
        """What a ``Remove-Item`` call removes: its values without those of parameters that never name a target."""
        found, skip = [], False
        for arg in self.args:
            if skip:
                skip = False
                continue
            if arg.startswith("-"):
                flag, colon, value = arg[1:].lower().partition(":")
                if not colon:
                    skip = flag in ("ea", "ev", "wa", "wv") or (
                        len(flag) > 1 and any(p.startswith(flag) for p in _SKIPPED_VALUES))
                    continue
                if any(p.startswith(flag) for p in _SKIPPED_VALUES) or value.startswith("$"):
                    continue
                arg = value
            elif arg.lower() in ("/s", "/q", "/f") and self.typed.lower() in ("del", "erase", "rd", "rmdir"):
                continue
            found.extend(_list_parts(arg))
        return found


def as_posix(command):
    """A ``PowerShell`` tool's command spelled so the POSIX readers see the same words: a backslash is a path
    separator there, the typographic quotes are quotes, a backtick at a line end continues the line and a
    redirect to ``$null`` writes nothing."""
    text = command.replace("`\r\n", " ").replace("`\n", " ").translate(_QUOTES).replace("\\", "/")
    return _NULL_REDIRECT.sub(" ", text)


def _statements(text):
    """``[(words, redirects, pipeline, grouped)]`` of ``text``."""
    found, words, redirects, parts = [], [], [], []
    state = {"pipeline": 0, "open": False, "redirect": False}

    def end_word():
        if state["open"]:
            word = "".join(parts)
            if not (state["redirect"] and word.lower() in _NULL_TARGETS):
                (redirects if state["redirect"] else words).append(word)
            state["open"] = state["redirect"] = False
            del parts[:]

    def end_statement(new_pipeline, grouped=False):
        end_word()
        if words or redirects:
            found.append((list(words), list(redirects), state["pipeline"], grouped))
            del words[:], redirects[:]
        state["redirect"] = False
        if new_pipeline:
            state["pipeline"] += 1

    def add(chunk):
        parts.append(chunk)
        state["open"] = True

    i, n = 0, len(text)
    closable = {True: True, False: True}
    while i < n:
        ch = text[i]
        plain = _PLAIN.match(text, i)
        if plain:
            add(plain.group())
            i = plain.end()
            continue
        if ch in " \t\r":
            end_word()
        elif ch in "\n;":
            end_statement(True)
        elif ch == "|":
            double = text.startswith("||", i)
            end_statement(double)
            i += 1 if double else 0
        elif ch == "&":
            if text.startswith("&&", i):
                end_statement(True)
                i += 1
            elif words or state["open"]:
                end_statement(True)
        elif ch in "{}":
            literal = _LITERAL_BRACES.match(text, i) if ch == "{" else None
            if literal:
                add(literal.group())
                i = literal.end()
                continue
            end_statement(False)
        elif ch in "()":
            end_statement(False, grouped=ch == "(")
        elif ch == ">":
            if state["open"] and ("".join(parts) == "*" or "".join(parts).isdigit()):
                state["open"] = False
                del parts[:]
            end_word()
            i += 2 if text.startswith(">>", i) else 1
            descriptor = re.compile(r"&\d").match(text, i)
            if descriptor:
                i = descriptor.end()
            else:
                state["redirect"] = True
            continue
        elif ch == "<":
            end_word()
            if text.startswith("<#", i):
                close = text.find("#>", i + 2)
                i = n if close < 0 else close + 2
                continue
        elif ch == "#":
            if state["open"]:
                add(ch)
            else:
                close = text.find("\n", i)
                i = n if close < 0 else close
                continue
        elif ch == "`":
            if i + 1 < n:
                i += 1
                if text[i] not in "\r\n":
                    add(text[i])
        elif ch == "@":
            here = _HERE_OPEN.match(text, i)
            close = text.find("\n" + here.group(1) + "@", here.end() - 1) if here else -1
            if close >= 0:
                add(text[here.end():close])
                i = close + 3
                continue
            add(ch)
        else:
            double = ch in _DOUBLE
            end = _quoted(text, i + 1, double, parts) if closable[double] else None
            if end is None:
                closable[double] = False
                add(ch)
            else:
                state["open"] = True
                i = end
                continue
        i += 1
    end_statement(True)
    return found


def join_lists(text):
    """``text`` with each ``@( … )`` list on one line, its items separated by commas, and a line that ends in a
    comma joined to the next. Quotes, here-strings and comments are honoured. Linear."""
    out, stack, last = [], [], ""
    closable = {True: True, False: True}
    i, n = 0, len(text)
    while i < n:
        ch, end = text[i], i + 1
        if ch == "`":
            end = i + 2
        elif ch == "@" and _HERE_OPEN.match(text, i):
            here = _HERE_OPEN.match(text, i)
            close = text.find("\n" + here.group(1) + "@", here.end() - 1)
            end = close + 3 if close >= 0 else end
        elif ch in _SINGLE or ch in _DOUBLE:
            double = ch in _DOUBLE
            found = _quoted(text, i + 1, double, []) if closable[double] else None
            closable[double] = found is not None
            end = found or end
        elif ch == "<" and text.startswith("<#", i):
            close = text.find("#>", i + 2)
            i = n if close < 0 else close + 2
            continue
        elif ch == "#" and (i == 0 or text[i - 1] in " \t\r\n;|(){},"):
            close = text.find("\n", i)
            i = n if close < 0 else close
            continue
        elif ch in "({":
            stack.append(ch == "(" and text[i - 1:i] == "@")
        elif ch in ")}":
            if stack:
                stack.pop()
        elif ch in "\n;" and stack and stack[-1]:
            while out and out[-1] in (" ", "\t", "\r"):
                out.pop()
            out.append(" " if last in (",", "(") else ", ")
            last = last if last == "(" else ","
            i += 1
            continue
        elif ch == "\n" and last == ",":
            out.append(" ")
            i += 1
            continue
        out.append(text[i:end])
        if not ch.isspace():
            last = ch
        i = end
    return "".join(out)


def _quoted(text, at, double, parts):
    """Reads a quoted string from ``at`` into ``parts``; the index after it, or ``None`` when it never closes."""
    stop = _DOUBLE_STOP if double else _SINGLE_END
    quotes = _DOUBLE if double else _SINGLE
    mark = len(parts)
    while True:
        found = stop.search(text, at)
        if not found:
            del parts[mark:]
            return None
        k = found.start()
        parts.append(text[at:k])
        if text[k] == "`":
            parts.append(text[k + 1:k + 2])
            at = k + 2
        elif text[k + 1:k + 2] and text[k + 1] in quotes:
            parts.append(text[k])
            at = k + 2
        else:
            return k + 1


def _program(words):
    """``words`` from the program on: past the call operator and ``$x =`` assignments."""
    i = 0
    while i < len(words):
        word = words[i]
        if word in ("&", "."):
            i += 1
        elif word.startswith("$") and words[i + 1:i + 2] == ["="]:
            i += 2
        elif word.startswith("$") and "=" in word:
            rest = word.partition("=")[2]
            return ([rest] if rest else []) + words[i + 1:]
        else:
            break
    return words[i:]


def _name(word):
    base = word.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    return base[:-4] if base.lower().endswith(".exe") else base


def _shell_script(args):
    """The script ``powershell``/``pwsh`` runs: after ``-c``/``-enc`` wherever it is, else the first word no
    parameter takes."""
    for k, arg in enumerate(args):
        name, colon, value = arg[1:].partition(":") if len(arg) > 1 and arg[0] in "-/" else ("", "", "")
        name = name.lower()
        if not name:
            continue
        rest = ([value] if colon else []) + args[k + 1:]
        if "command".startswith(name):
            return " ".join(rest)
        if name == "ec" or "encodedcommand".startswith(name):
            try:
                return base64.b64decode("".join(rest[:1]), validate=True).decode("utf-16-le")
            except ValueError:
                return None
    k = 0
    while k < len(args):
        flag = args[k].lower()
        if len(flag) < 2 or flag[0] not in "-/" or "/" in flag[1:] or "\\" in flag:
            return " ".join(args[k:])
        name = flag[1:]
        if "file".startswith(name):
            return None
        k += 2 if name in _SHELL_VALUES or (len(name) > 1 and any(p.startswith(name) for p in _SHELL_VALUES)) else 1
    return None


def _started(args):
    """The command line ``Start-Process`` starts: its program followed by its ``-ArgumentList``."""
    program, listed, positional = [], [], []
    target = None
    for arg in args:
        # A quoted ``'-c','x'`` list starts with a dash and is the value, not a parameter: no parameter name has a comma.
        item = "," in arg.partition(":")[0] or (target is listed and (not listed or listed[-1].endswith(",")))
        if arg.startswith("-") and not item:
            flag, _colon, value = arg[1:].lower().partition(":")
            if flag and "filepath".startswith(flag):
                target = program
            elif flag == "args" or (flag and "argumentlist".startswith(flag)):
                target = listed
            elif flag and any(p.startswith(flag) for p in _STARTED_VALUES):
                target = []
            else:
                target = None
            if value and target is not None:
                target.append(arg.partition(":")[2])
                target = None
        elif arg != "@":
            if target is None:
                positional.append(arg)
            else:
                target.append(arg)
                # One value per parameter; only an argument list goes on, after a comma.
                if target is not listed or not arg.endswith(","):
                    target = None
    if not program and positional:
        program = positional[:1]
        positional = positional[1:]
    words = [part for arg in listed + positional for part in _list_parts(arg)]
    return " ".join(['"{}"'.format(program[0])] + words) if program else " ".join(words)


def _nested(command, following):
    """The script a command hands to another shell (``cmd /c``, ``pwsh``, ``iex``, ``Start-Process``), else ``None``.
    ``following`` are the words of the next statement, where ``-ArgumentList @(…)`` ends up."""
    name = command.typed.lower()
    args = command.args
    if command.name == "invoke-expression":
        return " ".join(command.values())
    if command.name == "start-process":
        return _started(args + following if command.grouped else args)
    if name in ("powershell", "pwsh"):
        return _shell_script(args)
    for k, arg in enumerate(args):
        flag = arg.lower()
        if name == "cmd" and flag in ("/c", "/k", "//c", "//k"):
            return " ".join(args[k + 1:])
        if name in ("bash", "sh") and re.match(r"^-[a-z]*c$", flag):
            return " ".join(args[k + 1:k + 2])
    return None


def commands(text, depth=0):
    """Every command ``text`` runs, including those handed to a nested shell."""
    found = []
    statements = _statements(text)
    for k, (raw, redirects, pipeline, grouped) in enumerate(statements):
        words = _program(raw)
        command = Command(_name(words[0]) if words else "", words[1:], redirects, (depth, pipeline), grouped, raw)
        found.append(command)
        following = statements[k + 1][0] if k + 1 < len(statements) else []
        script = _nested(command, following) if depth < _MAX_DEPTH else None
        if script:
            inner = commands(script, depth + 1)
            for nested in inner:
                nested.via = nested.via or command
            found.extend(inner)
    return found


def view(found):
    """The commands ``commands`` found as POSIX text, one a line: quoting and escapes resolved, paths with ``/``."""
    lines = []
    for command in found:
        words = [command.typed] + command.args if command.typed else []
        line = [shlex.quote(word.replace("\\", "/")) for word in words]
        line += ["> " + shlex.quote(target.replace("\\", "/")) for target in command.redirects]
        lines.append(" ".join(line))
    return "\n".join(lines)

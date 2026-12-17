"""Client files entering a workflow project (ADR-0073 § 5).

* ``inputs_dir(root)`` returns the ``pathlib.Path`` of ``client-inputs/`` beside the
  ``client-briefing`` document; the one place that directory is resolved.
* ``check(definition, inputs)`` validates ``inputs`` (``{key: [path, ...]}`` as the caller gave
  them) against the definition's ``inputs`` (minimum count and extension per key) and returns
  ``[{"id", "ok", "message", "fix"}]``, one check per input key. It writes nothing.
* ``intake(root, definition, inputs, emit)`` copies every file into ``client-inputs/<key>/`` (each
  write guarded by ``bind.require_inside``, names reduced to a safe basename), adds the directory to
  ``.gitignore``, extracts ``docx`` (and legacy ``doc`` on macOS) to a ``.txt`` sibling, and returns
  the project-relative paths of the copied originals per key: ``{key: [relative_path, ...]}``.
  ``emit`` receives ``activity`` events and never file content.
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from . import bind, gitignore, paths
from .errors import ConflictError, EnvError

_LIB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _LIB not in sys.path:
    sys.path.append(_LIB)
import docs_root  # noqa: E402

DIR_NAME = "client-inputs"
BRIEFING_KEY = "client-briefing"

#: Per file and per input key, in bytes.
MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_KEY_BYTES = 200 * 1024 * 1024
#: ``word/document.xml`` uncompressed, and the extracted text.
MAX_DOCX_XML_BYTES = 32 * 1024 * 1024
MAX_TEXT_BYTES = 8 * 1024 * 1024
MAX_STEM_CHARS = 80
MAX_EXT_CHARS = 8
TEXTUTIL = "/usr/bin/textutil"
TEXTUTIL_TIMEOUT = 60
GIT_TIMEOUT = 30

_DOCX_MEMBER = "word/document.xml"
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")
_DOCTYPE_MARKERS = tuple(
    marker.encode(codec)
    for marker in ("<!doctype", "<!entity")
    for codec in ("utf-8", "utf-16-le", "utf-16-be")
)


def _platform():
    return sys.platform


def _textutil_available():
    return _platform() == "darwin" and os.path.isfile(TEXTUTIL) and os.access(TEXTUTIL, os.X_OK)


def readable_extensions(extensions):
    """``extensions`` without the ones this machine cannot read: legacy ``.doc`` needs macOS's converter.

    `workflow list` answers with this, so a client never offers a file type `check` would refuse.
    """
    return [e for e in extensions if str(e).lower().lstrip(".") != "doc" or _textutil_available()]


def inputs_dir(root):
    rel = docs_root.doc_path(str(root), BRIEFING_KEY)
    if not rel:
        raise EnvError("this project's docs layout has no client-briefing document")
    return Path(root) / Path(rel).parent / DIR_NAME


def _relative(root, path):
    return Path(os.path.relpath(str(path), str(root))).as_posix()


def sanitise_name(name):
    """A safe basename: no separators, no leading dot or dash, conservative characters."""
    base = str(name).replace("\\", "/").rsplit("/", 1)[-1]
    base = unicodedata.normalize("NFKD", base)
    base = "".join(ch for ch in base if not unicodedata.combining(ch))
    stem, dot, ext = base.rpartition(".")
    if not dot:
        stem, ext = base, ""
    stem = _UNSAFE.sub("-", stem).strip("-._")[:MAX_STEM_CHARS].strip("-._")
    ext = _UNSAFE.sub("", ext).lower()[:MAX_EXT_CHARS]
    stem = stem or "file"
    return stem + ("." + ext if ext else "")


def _extension(name):
    return os.path.splitext(str(name))[1].lstrip(".").lower()


def _check(key, ok, message, fix=None):
    return {"id": "input:" + key, "ok": ok, "message": message, "fix": fix}


def _file_problem(path, allowed):
    """Why ``path`` cannot be taken as a client file, or ``None``; also its size."""
    name = os.path.basename(str(path))
    if os.path.islink(str(path)):
        return "{} is a symbolic link".format(name), "Pass the real file, not a link.", 0
    if not os.path.exists(str(path)):
        return "{} does not exist".format(name), "Check the path and choose the file again.", 0
    if not os.path.isfile(str(path)):
        return "{} is not a regular file".format(name), "Choose a file, not a folder.", 0
    ext = _extension(name)
    if allowed and ext not in allowed:
        return (
            "{} has the extension .{}, which is not accepted".format(name, ext),
            "Use one of: {}.".format(", ".join(allowed)),
            0,
        )
    if ext == "doc" and not _textutil_available():
        return (
            "{} is a legacy .doc file that cannot be converted on this machine".format(name),
            "Save the file as .docx or PDF and choose it again.",
            0,
        )
    size = os.path.getsize(str(path))
    if size > MAX_FILE_BYTES:
        return (
            "{} is larger than {} MB".format(name, MAX_FILE_BYTES // (1024 * 1024)),
            "Choose a smaller file or export it at a lower size.",
            size,
        )
    return None, None, size


def check(definition, inputs):
    inputs = inputs or {}
    results = []
    declared = set()
    for spec in definition.get("inputs") or []:
        key = spec["key"]
        declared.add(key)
        allowed = [str(e).lower().lstrip(".") for e in spec.get("extensions") or []]
        files = list(inputs.get(key) or [])
        label = spec.get("label") or key
        minimum = int(spec.get("min", 0))
        if len(files) < minimum:
            results.append(_check(key, False, "{}: {} file(s) needed, {} given".format(label, minimum, len(files)),
                                  "Add at least {} file(s).".format(minimum)))
            continue
        problem = None
        total = 0
        seen = {}
        for path in files:
            why, fix, size = _file_problem(path, allowed)
            if why:
                problem = (why, fix)
                break
            total += size
            clean = sanitise_name(os.path.basename(str(path))).lower()
            # A Word document is also saved as text under its own name with `.txt`, which is where
            # the agent looks for it: a text file of that name would push the extraction aside.
            stem, extension = os.path.splitext(clean)
            names = [clean] + ([stem + ".txt"] if extension in (".docx", ".doc") else [])
            taken = next((name for name in names if name in seen), None)
            if taken is not None:
                problem = (
                    "{} and {} would be saved under the same name".format(seen[taken], os.path.basename(str(path))),
                    "Rename one of them and choose it again.",
                )
                break
            for name in names:
                seen[name] = os.path.basename(str(path))
        if problem is None and total > MAX_KEY_BYTES:
            problem = ("{}: the files add up to more than {} MB".format(label, MAX_KEY_BYTES // (1024 * 1024)),
                       "Choose fewer or smaller files.")
        if problem:
            results.append(_check(key, False, "{}: {}".format(label, problem[0]), problem[1]))
        else:
            results.append(_check(key, True, "{}: {} file(s) ready".format(label, len(files))))
    for key in inputs:
        if key not in declared:
            results.append(_check(str(key), False, "{!r} is not an input of this workflow".format(key),
                                  "Remove it, or use one of: {}.".format(", ".join(sorted(declared)) or "none")))
    return results


def _activity(emit, message, level="info"):
    if emit:
        emit({"event": "activity", "message": message, "level": level})


def _mkdir_within(directory, root):
    """Create ``directory`` one component at a time, never through a symlink."""
    directory = Path(directory)
    root = Path(os.path.realpath(str(root)))
    bind.require_inside(directory, root, what="client input directory")
    relative = Path(os.path.realpath(str(directory.parent))) / directory.name
    try:
        parts = relative.relative_to(root).parts
    except ValueError as exc:
        raise ConflictError("cannot create {} outside the project".format(directory)) from exc
    current = root
    for part in parts:
        current = current / part
        bind.require_inside(current, root, what="client input directory")
        if paths.is_link(current):
            raise ConflictError("{} is a symlink; refusing to write client inputs through it".format(current))
        if not current.exists():
            current.mkdir()
        elif not current.is_dir():
            raise ConflictError("{} is not a directory".format(current))
    return current


def _read_source(path):
    """The bytes of a client file, after re-checking it is a regular, unlinked, small file."""
    if os.path.islink(str(path)) or not os.path.isfile(str(path)):
        raise ConflictError("{} is not a regular file".format(os.path.basename(str(path))))
    with open(str(path), "rb") as handle:
        data = handle.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise ConflictError("{} is larger than {} MB".format(os.path.basename(str(path)), MAX_FILE_BYTES // (1024 * 1024)))
    return data


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _same_content(path, digest):
    try:
        if paths.is_link(path) or not path.is_file():
            return False
        return _digest(path.read_bytes()) == digest
    except OSError:
        return False


def _place(directory, root, name, data):
    """Write ``data`` into ``directory`` under ``name`` or a numbered variant; return the path."""
    digest = _digest(data)
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    suffix = ("." + ext) if ext else ""
    number = 1
    while True:
        candidate = directory / (name if number == 1 else "{}-{}{}".format(stem, number, suffix))
        if not os.path.lexists(str(candidate)):
            break
        if _same_content(candidate, digest):
            return candidate
        number += 1
    bind.require_inside(candidate, root, what="client input file")
    handle, tmp = tempfile.mkstemp(prefix=".intake-", dir=str(directory))
    try:
        bind.require_inside(Path(tmp), root, what="client input file")
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        os.chmod(tmp, 0o644)
        os.replace(tmp, str(candidate))
    except BaseException:
        if os.path.lexists(tmp):
            os.unlink(tmp)
        raise
    return candidate


class _Rejecting(ElementTree.TreeBuilder):
    def doctype(self, name, pubid, system):
        raise ValueError("the document declares a DOCTYPE")


def extract_docx_text(data, name="the document"):
    """Plain text of a ``.docx`` held in memory; reads only ``word/document.xml``, never touches disk."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ConflictError("{} is not a valid .docx file".format(name)) from exc
    with archive:
        try:
            info = archive.getinfo(_DOCX_MEMBER)
        except KeyError as exc:
            raise ConflictError("{} has no document body".format(name)) from exc
        if info.file_size > MAX_DOCX_XML_BYTES:
            raise ConflictError("{} is too large to extract text from".format(name))
        with archive.open(info) as member:
            xml = member.read(MAX_DOCX_XML_BYTES + 1)
    if len(xml) > MAX_DOCX_XML_BYTES:
        raise ConflictError("{} is too large to extract text from".format(name))
    lowered = xml.lower()
    if any(marker in lowered for marker in _DOCTYPE_MARKERS):
        raise ConflictError("{} declares a DOCTYPE and is refused".format(name))
    try:
        parser = ElementTree.XMLParser(target=_Rejecting())
        parser.feed(xml)
        root = parser.close()
    except (ElementTree.ParseError, ValueError) as exc:
        raise ConflictError("{} could not be read as a Word document".format(name)) from exc
    return _walk(root, name)


def _walk(root, name):
    pieces = []
    size = 0
    cell_depth = 0
    stack = [(root, False)]

    def add(text):
        nonlocal size
        size += len(text.encode("utf-8"))
        if size > MAX_TEXT_BYTES:
            raise ConflictError("the text of {} is too large to extract".format(name))
        pieces.append(text)

    while stack:
        element, leaving = stack.pop()
        tag = element.tag
        if leaving:
            if tag == _W + "p":
                add(" " if cell_depth else "\n")
            elif tag == _W + "tc":
                cell_depth -= 1
                if pieces and pieces[-1] == " ":
                    pieces.pop()
                add("\t")
            elif tag == _W + "tr":
                if pieces and pieces[-1] == "\t":
                    pieces.pop()
                add("\n")
            continue
        if tag == _W + "t":
            add(element.text or "")
        elif tag == _W + "tab":
            add("\t")
        elif tag in (_W + "br", _W + "cr"):
            add("\n")
        elif tag == _W + "tc":
            cell_depth += 1
        stack.append((element, True))
        stack.extend((child, False) for child in reversed(list(element)))
    lines = [line.rstrip(" ") for line in "".join(pieces).split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip() + "\n"


def _convert_doc(path, name):
    try:
        done = subprocess.run(
            [TEXTUTIL, "-format", "doc", "-noload", "-convert", "txt", "-stdout", str(path)],
            capture_output=True, timeout=TEXTUTIL_TIMEOUT, shell=False, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ConflictError("{} could not be converted to text: {}".format(name, type(exc).__name__)) from exc
    if done.returncode != 0:
        raise ConflictError("{} could not be converted to text".format(name))
    if len(done.stdout) > MAX_TEXT_BYTES:
        raise ConflictError("the text of {} is too large to extract".format(name))
    return done.stdout.decode("utf-8", errors="replace")


def _git(root, *args):
    # The same switches as every other git child of a workflow (ADR-0073 § 4): no hook, no
    # fsmonitor program and no credential helper of the project's or the user's runs.
    hardening = ["-c", "core.hooksPath={}".format(os.devnull), "-c", "core.fsmonitor=false", "-c", "credential.helper="]
    return subprocess.run(["git", "-C", str(root)] + hardening + list(args), capture_output=True,
                          timeout=GIT_TIMEOUT, shell=False, check=False)


def still_ignored(root):
    """Whether git still ignores the inputs directory: True, False, or None when git cannot say.

    The workflow engine asks before and after each unattended step. A session that removed the
    line `_ensure_ignored` wrote would have the client's files published by the next `git add`.
    """
    try:
        rel = _relative(root, inputs_dir(root))
        inside = _git(root, "rev-parse", "--is-inside-work-tree")
        if inside.returncode != 0 or inside.stdout.strip() != b"true":
            return None
        if _git(root, "check-ignore", "-q", "--", rel + "/.probe").returncode != 0:
            return False
        # A rewritten line can keep one made-up name ignored and let the real files show, so the
        # files themselves are asked about: none tracked, and none git would offer to add.
        for listing in (("ls-files", "--", rel), ("ls-files", "--others", "--exclude-standard", "--", rel)):
            listed = _git(root, *listing)
            if listed.returncode != 0:
                return None
            if listed.stdout.strip():
                return False
        return True
    except (OSError, subprocess.SubprocessError, EnvError):
        return None


def _ensure_ignored(root, directory, emit):
    rel = _relative(root, directory)
    line = rel + "/"
    try:
        inside = _git(root, "rev-parse", "--is-inside-work-tree")
        if inside.returncode != 0 or inside.stdout.strip() != b"true":
            _activity(emit, "The project folder is not a git repository, so {} was not added to .gitignore".format(line),
                      "warn")
            return
        if _git(root, "check-ignore", "-q", "--", rel + "/.probe").returncode == 0:
            return
    except (OSError, subprocess.SubprocessError):
        _activity(emit, "git could not be run, so {} was not added to .gitignore".format(line), "warn")
        return
    target = Path(root) / ".gitignore"
    bind.require_inside(target, root, what=".gitignore")
    if paths.is_link(target):
        _activity(emit, ".gitignore is a symlink, so {} was not added to it".format(line), "warn")
        return
    original = gitignore._read_raw(target) if target.exists() else ""
    newline = gitignore.detect_newline(original)
    lines = original.splitlines(keepends=True)
    if any(item.strip() == line for item in lines):
        return
    end = next((i for i, item in enumerate(lines) if item.strip() == gitignore.END), None)
    at = len(lines) if end is None else end + 1
    if at and not lines[at - 1].endswith(("\n", "\r")):
        lines[at - 1] += newline
    lines.insert(at, line + newline)
    handle, tmp = tempfile.mkstemp(prefix=".gitignore-", dir=str(root))
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as out:
            out.write("".join(lines))
        if target.exists():
            os.chmod(tmp, target.stat().st_mode & 0o777)
        else:
            os.chmod(tmp, 0o644)
        os.replace(tmp, str(target))
    except BaseException:
        if os.path.lexists(tmp):
            os.unlink(tmp)
        raise
    _activity(emit, "Added {} to .gitignore".format(line))


def intake(root, definition, inputs, emit, scratch=False):
    """Copy the client's files into ``root``; ``scratch`` is a pre-run check's throwaway folder (ADR-0120),
    which is, like a run folder, never a repository."""
    root = Path(os.path.realpath(str(root)))
    base = inputs_dir(root)
    _mkdir_within(base, root)
    from . import workflow

    if not scratch and not workflow.is_workspace(root):
        # A run folder is never a repository: there is no `.gitignore` to protect and nothing to warn about.
        _ensure_ignored(root, base, emit)
    result = {}
    for spec in definition.get("inputs") or []:
        key = spec["key"]
        files = list((inputs or {}).get(key) or [])
        if not files:
            result[key] = []
            continue
        target = _mkdir_within(base / key, root)
        copied = []
        for source in files:
            original = os.path.basename(str(source))
            data = _read_source(source)
            placed = _place(target, root, sanitise_name(original), data)
            ext = _extension(placed.name)
            text = None
            if ext == "docx":
                text = extract_docx_text(data, placed.name)
            elif ext == "doc":
                text = _convert_doc(placed, placed.name)
            if text is not None:
                _place(target, root, placed.stem + ".txt", text.encode("utf-8"))
            copied.append(_relative(root, placed))
            _activity(emit, "Copied {} to {}/{}/".format(placed.name, _relative(root, base), key))
        result[key] = copied
    return result

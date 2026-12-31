# The docs layout answers without Python (ADR-0045): the same rules as lib/docs_root.py,
# for a shell whose sandbox cannot run an interpreter. Run by lib/docs-root.sh only.
# POSIX awk (BSD, mawk, gawk); run with LC_ALL=C.
#
# Input, all through the environment (awk -v would rewrite backslashes in a Windows path):
#   DTA_MODE     root | layout | path | readonly | writable
#   DTA_KEY      the doc key, for `path`
#   DTA_MAP      doc-layouts.json
#   DTA_PROJECT  .dev-team-agents/project.json, or empty when the project has none
# Exit: 0 answered, 2 unknown key, 3 cannot tell (a file that cannot be read or parsed, or a
# project.json that devteam/project.py would refuse). Nothing is printed unless it exits 0.

function fail() { exit 3 }

# A \uXXXX escape: the printable ASCII character it names, else "?" (no path may hold one).
function uchar(hex,    i, code) {
    for (i = 1; i <= 4; i++) code = code * 16 + index("0123456789abcdef", tolower(substr(hex, i, 1))) - 1
    if (code >= 32 && code < 127) return sprintf("%c", code)
    return "?"
}

# One line into tokens; a JSON string never spans lines.
function tokenize(s,    i, n, c, e, out, closed, rest) {
    n = length(s)
    i = 1
    while (i <= n) {
        c = substr(s, i, 1)
        if (c == " " || c == "\t" || c == "\r") {
            i++
        } else if (index("{}[]:,", c)) {
            TYPE[++count] = c
            i++
        } else if (c == "\"") {
            i++
            out = ""
            closed = 0
            while (i <= n) {
                c = substr(s, i, 1)
                if (c == "\"") { closed = 1; i++; break }
                if (c == "\\") {
                    e = substr(s, i + 1, 1)
                    if (e == "\"" || e == "\\" || e == "/") { out = out e; i += 2 }
                    else if (e != "" && index("bfnrt", e)) { out = out "?"; i += 2 }
                    else if (e == "u" && length(substr(s, i + 2, 4)) == 4 && substr(s, i + 2, 4) !~ /[^0-9A-Fa-f]/) {
                        out = out uchar(substr(s, i + 2, 4))
                        i += 6
                    } else fail()
                } else {
                    if (c == "\t" || c == "\r") fail()
                    out = out c
                    i++
                }
            }
            if (!closed) fail()
            TYPE[++count] = "s"
            TEXT[count] = out
        } else {
            rest = substr(s, i)
            if (match(rest, /^-?[0-9]+(\.[0-9]+)?([eE][+-]?[0-9]+)?/)) TYPE[++count] = "n"
            else if (match(rest, /^(true|false|null)/)) TYPE[++count] = "l"
            else fail()
            TEXT[count] = substr(rest, 1, RLENGTH)
            i += RLENGTH
        }
    }
}

# The value at the next token, stored under `path` (parts joined by SUBSEP).
function value(path,    t, key, items) {
    if (++at > count) fail()
    t = TYPE[at]
    KIND[path] = t
    if (t == "s" || t == "n" || t == "l") { VALUE[path] = TEXT[at]; return }
    if (t == "{") {
        if (TYPE[at + 1] == "}") { at++; return }
        while (1) {
            if (TYPE[++at] != "s") fail()
            key = TEXT[at]
            if (TYPE[++at] != ":") fail()
            if (path == "map" SUBSEP "docs" && !(key in SEEN)) { SEEN[key] = 1; ORDER[++docs] = key }
            value(path SUBSEP key)
            t = TYPE[++at]
            if (t == "}") return
            if (t != ",") fail()
        }
    }
    if (t == "[") {
        items = 0
        if (TYPE[at + 1] == "]") { at++; SIZE[path] = 0; return }
        while (1) {
            value(path SUBSEP (++items))
            SIZE[path] = items
            t = TYPE[++at]
            if (t == "]") return
            if (t != ",") fail()
        }
    }
    fail()
}

# tokenize is quadratic in a line: a file far beyond any real project.json or map is not read.
function load(file, name,    line, got, size) {
    count = 0
    at = 0
    while ((got = (getline line < file)) > 0) {
        size += length(line) + 1
        if (size > 65536) fail()
        tokenize(line)
    }
    if (got < 0) fail()
    close(file)
    value(name)
    if (at != count || KIND[name] != "{") fail()
}

# What devteam/project.py:validate refuses in one context path.
function refused_path(item,    n, i, parts) {
    if (item !~ /[^ \t]/) return 1
    if (item ~ /^[\/\\]/ || item ~ /^[A-Za-z]:/) return 1
    n = split(item, parts, /[\/\\]/)
    for (i = 1; i <= n; i++) if (parts[i] == "..") return 1
    return 0
}

# docs_root.py:_safe — the normalised folder, or `docs`.
function safe(item,    n, i, parts, out) {
    if (length(item) > 200) return "docs"
    n = split(item, parts, "/")
    for (i = 1; i <= n; i++) {
        if (parts[i] == "" || parts[i] == ".") continue
        if (parts[i] ~ /[^A-Za-z0-9._-]/ || parts[i] ~ /^-/ || parts[i] == "..") return "docs"
        out = out (out == "" ? "" : "/") parts[i]
    }
    return out == "" ? "docs" : out
}

function read_project(file,    p, i, id, parts) {
    load(file, "project")
    p = "project" SUBSEP
    # The two limits are devteam/project.py's SCHEMA and CURRENT_LAYOUT; a test fails on drift.
    if (KIND[p "schema"] != "n" || VALUE[p "schema"] !~ /^1$/) fail()
    if ((p "layout") in KIND && (KIND[p "layout"] != "n" || VALUE[p "layout"] !~ /^[12]$/)) fail()
    id = VALUE[p "project_id"]
    if (KIND[p "project_id"] != "s" || length(id) != 36 || split(id, parts, "-") != 5) fail()
    if (id ~ /[^0-9a-f-]/ || length(parts[1]) != 8 || length(parts[2]) != 4 || length(parts[3]) != 4 ||
        length(parts[4]) != 4) fail()
    if ((p "context_paths") in KIND) {
        if (KIND[p "context_paths"] != "[" || SIZE[p "context_paths"] < 1) fail()
        for (i = 1; i <= SIZE[p "context_paths"]; i++) {
            if (KIND[p "context_paths" SUBSEP i] != "s" || refused_path(VALUE[p "context_paths" SUBSEP i])) fail()
        }
        root = safe(VALUE[p "context_paths" SUBSEP 1])
    }
    if (KIND[p "docs_layout"] == "s") {
        for (i = 1; i <= SIZE["map" SUBSEP "layouts"]; i++)
            if (VALUE[p "docs_layout"] == VALUE["map" SUBSEP "layouts" SUBSEP i]) layout = VALUE[p "docs_layout"]
    }
}

# `<write-root>/<path>` of one doc under the layout, "" when the layout has none.
function doc(key,    p) {
    p = "map" SUBSEP "docs" SUBSEP key SUBSEP layout
    if (KIND[p] == "l" && VALUE[p] == "null") return ""
    if (KIND[p] != "s") fail()
    return VALUE[p] == "" ? "" : root "/" VALUE[p]
}

BEGIN {
    mode = ENVIRON["DTA_MODE"]
    load(ENVIRON["DTA_MAP"], "map")
    if (KIND["map" SUBSEP "docs"] != "{" || KIND["map" SUBSEP "default_layout"] != "s") fail()
    root = "docs"
    layout = VALUE["map" SUBSEP "default_layout"]
    if (ENVIRON["DTA_PROJECT"] != "") read_project(ENVIRON["DTA_PROJECT"])

    if (mode == "root") print root
    else if (mode == "layout") print layout
    else if (mode == "path") {
        if (!(ENVIRON["DTA_KEY"] in SEEN)) exit 2
        print doc(ENVIRON["DTA_KEY"])
    } else if (mode == "readonly" || mode == "writable") {
        for (i = 1; i <= docs; i++) {
            flag = "map" SUBSEP "docs" SUBSEP ORDER[i] SUBSEP "readonly"
            if ((VALUE[flag] == "true") != (mode == "readonly")) continue
            path = doc(ORDER[i])
            if (path == "" || (mode == "writable" && (path in listed))) continue
            listed[path] = 1
            print path
        }
    } else fail()
}

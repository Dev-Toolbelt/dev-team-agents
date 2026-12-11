#!/usr/bin/env bash
# shell-text.sh — text rewrites for PreToolUse hooks that read a long command.
#
# Not a hook. Source it, then (the result is in DT_TEXT, never printed, so a short text forks nothing):
#   devteam_unescape_json <full|lines|shell> <text>
#       \" -> ", \n -> newline, \t -> space, in that order. `full` then turns \\ into \. `shell` (the
#       credential guard) parks \\ first, so a typed `\n` stays two characters, then turns backslash-newline,
#       backslash-space, TAB and CR into spaces.
#   devteam_blank_metachars <tok|seg|split> <text>
#       tok: newline and the shell metacharacters (" ' \ | & ; ( ) < > { } ` $) -> space; seg: the same
#       without newline, | & ;; split: | ; & -> newline.
#   devteam_shell_command_text <payload>      what a hook matches a shell call against (see its comment)
#
# Why a stream. On bash 3.2 (macOS /bin/bash) `${VAR//[class]/x}` costs almost nothing when nothing matches
# (2 ms on 5,000 characters), but ONE match near the end of a long text is enough to make it slow (1.0 s in the
# C locale and 6.9 s in UTF-8 on 5,000 characters), and doubling the length multiplies the time by 5 to 7. A
# PreToolUse hook that runs past its provider's timeout lets the tool call through on every provider but
# opencode, which refuses it. Below _DT_STREAM_MIN
# characters the bash form is used (no process for a short command); from there the same rewrite runs in the
# stream, with LC_ALL=C so every byte passes through untouched. A trailing sentinel keeps `$(...)` from eating a
# trailing newline and shows that the stream ran to its end: when awk or tr is missing or fails, the pass is
# not trusted (an empty text would let the call through) and the bash form runs instead, slower but the same.

# shellcheck disable=SC2034  # DT_TEXT is read by the scripts that source this file
_DT_STREAM_MIN=300
DT_TEXT=""

# `join` merges the records pairwise, so a text of many lines costs n log n, not the n squared of `s = s $0`.
# The one copy: every awk program here (and the credential guard's heredoc pass) starts with it.
_DT_JOIN_AWK='
    function join(a, n,    i, j) {
        while (n > 1) {
            j = 0
            for (i = 1; i <= n; i += 2) a[++j] = (i < n ? a[i] "\n" a[i + 1] : a[i])
            n = j
        }
        return a[1]
    }
'

# shellcheck disable=SC2016 # awk program text, single-quoted on purpose so the shell never expands it
_DT_UNESCAPE_AWK='
    { rec[NR] = $0 }
    END {
        s = join(rec, NR)
        p = sprintf("%c", 1)
        if (mode == "shell") gsub(/\\\\/, p, s)
        gsub(/\\"/, "\"", s)
        gsub(/\\n/, "\n", s)
        gsub(/\\t/, " ", s)
        if (mode == "full") gsub(/\\\\/, "\\", s)
        if (mode == "shell") {
            gsub(p, "\\", s)
            gsub(/\\\n/, " ", s)
            gsub(/\\ /, " ", s)
        }
        printf "%s", s
    }'

# _dt_take <output> <status>: DT_TEXT = <output> without its sentinel; returns 1 when the pass did not run to
# its end (a non-zero status, or no sentinel), and the caller then uses the bash form.
_dt_take() {
    [ "$2" -eq 0 ] && [ "${1%x}" != "$1" ] || return 1
    DT_TEXT="${1%x}"
}

devteam_unescape_json() {
    local mode="$1" text="$2" bs=$'\001' out rc=0
    if [ "${#text}" -ge "$_DT_STREAM_MIN" ]; then
        if [ "$mode" = shell ]; then
            out="$(printf '%sx' "$text" 2>/dev/null | LC_ALL=C awk -v mode="$mode" "$_DT_JOIN_AWK$_DT_UNESCAPE_AWK" 2>/dev/null | LC_ALL=C tr '\t\r' '  ' 2>/dev/null)" || rc=$?
        else
            out="$(printf '%sx' "$text" 2>/dev/null | LC_ALL=C awk -v mode="$mode" "$_DT_JOIN_AWK$_DT_UNESCAPE_AWK" 2>/dev/null)" || rc=$?
        fi
        _dt_take "$out" "$rc" && return 0
    fi
    if [ "$mode" = shell ]; then
        text="${text//\\\\/$bs}"
        text="${text//\\\"/\"}"
        text="${text//\\n/$'\n'}"
        text="${text//\\t/ }"
        text="${text//$bs/\\}"
        text="${text//\\$'\n'/ }"
        text="${text//\\ / }"
        text="${text//$'\t'/ }"
        text="${text//$'\r'/ }"
    else
        text="${text//\\\"/\"}"
        text="${text//\\n/$'\n'}"
        text="${text//\\t/ }"
        [ "$mode" = full ] && text="${text//\\\\/\\}"
    fi
    DT_TEXT="$text"
    return 0
}

devteam_blank_metachars() {
    local mode="$1" text="$2" out rc=0
    if [ "${#text}" -ge "$_DT_STREAM_MIN" ]; then
        # shellcheck disable=SC2020 # the last branch is intentional: each of | ; & maps to a newline
        case "$mode" in
            tok) out="$(printf '%sx' "$text" 2>/dev/null | LC_ALL=C tr "\n\"'\\\\|&;()<>{}\`\$" '               ' 2>/dev/null)" || rc=$? ;;
            seg) out="$(printf '%sx' "$text" 2>/dev/null | LC_ALL=C tr "\"'\\\\()<>{}\`\$" '           ' 2>/dev/null)" || rc=$? ;;
            *) out="$(printf '%sx' "$text" 2>/dev/null | LC_ALL=C tr '|;&' '\n\n\n' 2>/dev/null)" || rc=$? ;;
        esac
        _dt_take "$out" "$rc" && return 0
    fi
    case "$mode" in
        tok)
            text="${text//$'\n'/ }"
            DT_TEXT="${text//[\"\'\\|\&\;\(\)\<\>\{\}\`\$]/ }" ;;
        seg) DT_TEXT="${text//[\"\'\\\(\)\<\>\{\}\`\$]/ }" ;;
        *)
            text="${text//\|/$'\n'}"
            text="${text//;/$'\n'}"
            DT_TEXT="${text//&/$'\n'}" ;;
    esac
}

# devteam_shell_command_text <payload>   DT_TEXT = the JSON value after the first "command", "cmd" and "chars"
# keys of <payload>, each cut at its own end (a string at its closing quote, an array at its closing `"]`; an
# escaped quote or backslash never ends it, and a sibling `description` is never read), joined by spaces, with
# every quote and backslash removed so `git 'pu'sh` and `auto"pilot"` are seen whole. A key is a `"name"` whose
# next non-space character is `:` (a VALUE equal to the name is not one) and is matched in this case.
# shellcheck disable=SC2016 # awk program text, single-quoted on purpose so the shell never expands it
_DT_COMMAND_AWK='
    function mask(t) { gsub(/\\\\/, "__", t); gsub(/\\"/, "__", t); return t }
    function value(key,    rest, m, e, ws) {
        ws = sprintf("[ \t\n\r%c%c]*", 11, 12)
        if (!match(s, "\"" key "\"" ws ":")) return
        rest = substr(s, RSTART + RLENGTH)
        sub(/^[ \t\n\r\v\f]+/, "", rest)
        if (substr(rest, 1, 1) == "\"") {
            m = substr(mask(rest), 2); e = index(m, "\""); if (e == 0) e = length(m) + 1
            out = out " " substr(rest, 2, e - 1)
        } else if (substr(rest, 1, 1) == "[") {
            m = mask(rest); e = index(m, "\"]"); if (e == 0) e = length(m) + 1
            out = out " " substr(rest, 1, e - 1)
        }
    }
    { rec[NR] = $0 }
    END {
        s = join(rec, NR)
        s = substr(s, 1, length(s) - 1)
        value("command"); value("cmd"); value("chars")
        printf "%sx", out
    }'

devteam_shell_command_text() {
    local payload="$1" key rest after masked joined="" out rc=0
    if [ "${#payload}" -ge "$_DT_STREAM_MIN" ]; then
        out="$(printf '%sx' "$payload" 2>/dev/null | LC_ALL=C awk "$_DT_JOIN_AWK$_DT_COMMAND_AWK" 2>/dev/null | LC_ALL=C tr -d "\"'\\\\" 2>/dev/null)" || rc=$?
        _dt_take "$out" "$rc" && return 0
    fi
    for key in command cmd chars; do
        rest="$payload"
        while :; do
            after="${rest#*\""$key"\"}"
            [ "$after" = "$rest" ] && continue 2
            rest="\"$after"
            after="${after#"${after%%[![:space:]]*}"}"
            case "$after" in :*) rest="${after#:}"; break ;; esac
        done
        rest="${rest#"${rest%%[![:space:]]*}"}"
        masked="${rest//\\\\/__}"
        masked="${masked//\\\"/__}"
        case "$rest" in
            \"*) masked="${masked:1}"; masked="${masked%%\"*}"; joined="${joined} ${rest:1:${#masked}}" ;;
            \[*) masked="${masked%%\"]*}"; joined="${joined} ${rest:0:${#masked}}" ;;
        esac
    done
    DT_TEXT="${joined//[\"\'\\]/}"
}

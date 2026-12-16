#!/usr/bin/env python3
"""Output and readability metrics (plan step 16c), scored from stored runs and their transcripts.

  prose.py <before arm> <after arm>      # e.g. prose.py abd plain; spends nothing

Readability proxies are English-only heuristics over subagent final reports, with code, tables
and HTML comments removed. They compare two arms scored the same way; they are not grades.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import bench  # noqa: E402
from tokenbench import metrics, stats  # noqa: E402

REVIEW_KINDS = ("01-", "02-", "03-", "04-", "07-")


def prose_of(text):
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    text = re.sub(r"`[^`\n]*`", " code ", text)
    kept = []
    for line in text.splitlines():
        if line.lstrip().startswith(("|", "#")):
            continue
        kept.append(re.sub(r"^\s*(?:[-*>]|\d+[.)])\s+", "", line))
    return "\n".join(kept)


def syllables(word):
    word = word.lower()
    groups = len(re.findall(r"[aeiouy]+", word))
    if word.endswith("e") and not word.endswith("le") and groups > 1:
        groups -= 1
    return max(groups, 1)


def readability(text):
    prose = prose_of(text)
    sentences = [s for s in re.split(r"(?<=[.!?])\s+|\n+", prose) if re.search(r"[A-Za-z]", s)]
    words = re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", prose)
    if not sentences or not words:
        return {}
    joins = len(re.findall(
        r"[;:]|,\s+(?:and|but|so|or|which)\b|\b(?:because|although|while|whereas|unless)\b", prose, re.I))
    return {
        "words_per_sentence": len(words) / len(sentences),
        "long_word_share": sum(syllables(w) >= 4 for w in words) / len(words),
        "clauses_per_sentence": 1 + joins / len(sentences),
    }


def score(record):
    mains = sorted(bench.claude_projects_root().glob("*/{}.jsonl".format(record["session_id"])))
    if not mains:
        raise ValueError("no transcript for {}".format(record["session_id"]))
    main_rows = metrics.read_jsonl(mains[0])
    paths = sorted((mains[0].parent / record["session_id"]).glob("**/agent-*.jsonl"))
    out = {"report_output_tokens": 0, "work_output_tokens": 0, "report_words": 0}
    finals = []
    for rows in [metrics.read_jsonl(path) for path in paths]:
        requests = metrics.requests_of(rows)
        if requests:
            out["report_output_tokens"] += requests[-1]["output"]
            out["work_output_tokens"] += sum(r["output"] for r in requests[:-1])
        finals.append(metrics.final_text(rows))
    out["report_words"] = sum(len(t.split()) for t in finals)
    out["main_reply_words"] = len(metrics.final_text(main_rows).split())
    out["main_output_tokens"] = sum(r["output"] for r in metrics.requests_of(main_rows))
    out["subagent_output_tokens"] = out["report_output_tokens"] + out["work_output_tokens"]
    out.update(readability("\n\n".join(finals)))
    out["format"] = {}
    if record["task"].startswith(REVIEW_KINDS):
        out["format"] = {
            "marker": [bool(re.search(r"<!--\s*review-result:\s*findings=\d+", t)) for t in finals],
            "table": [bool(re.search(r"^\s*\|.*\|\s*\n\s*\|[\s:|-]+\|", t, re.M)) for t in finals],
        }
    return out


def main(before, after):
    records = bench.load_records(bench.DEFAULT_OUT, "claude")
    scored = {}
    for name in (before, after):
        runs = [r for r in bench.select_arm(records, name) if r["status"] == "ok"]
        scored[name] = [(r["task"], score(r)) for r in runs]
        print("{}: {} ok runs".format(name, len(runs)))
    keys = ("subagent_output_tokens", "work_output_tokens", "report_output_tokens", "main_output_tokens",
            "report_words", "main_reply_words", "words_per_sentence", "long_word_share", "clauses_per_sentence")
    print("{:<24} {:>9} {:>9} {:>6} {:>16} {:>6}".format("metric", before, after, "ratio", "95% CI", "sign p"))
    for key in keys:
        series = {}
        for name, runs in scored.items():
            series[name] = {}
            for task, values in runs:
                if key in values:
                    series[name].setdefault(task, []).append(values[key])
        summary = stats.ratio_summary(series[before], series[after])
        means = [sum(sum(v) / len(v) for v in series[n].values()) / max(len(series[n]), 1) for n in (before, after)]
        if summary["geomean_ratio"] is None:
            print("{:<24} {:>9.3f} {:>9.3f}    n/a (skipped {})".format(key, means[0], means[1], summary["skipped"]))
            continue
        ci = "[{:.3f}, {:.3f}]".format(*summary["ci95"])
        note = "  tasks={}".format(summary["tasks"]) if summary["skipped"] else ""
        print("{:<24} {:>9.3f} {:>9.3f} {:>6.3f} {:>16} {:>6.3f}{}".format(
            key, means[0], means[1], summary["geomean_ratio"], ci, summary["sign"]["p"], note))
    for kind in ("marker", "table"):
        for name in (before, after):
            flags = [f for _, v in scored[name] for f in v["format"].get(kind, [])]
            print("{:<7} {:<6} {}/{} subagent finals on review and QA tasks".format(kind, name, sum(flags), len(flags)))


if __name__ == "__main__":
    main(*sys.argv[1:3])

#!/usr/bin/env python3
"""Replace HatEval tweets quoted in published files with their record ids.

HatEval is available from its organisers on request, so results/ and tasks/ must
not carry its text. A quoted tweet becomes "[tweet <id>]", where <id> is the
record's id in the splits that prepare_tasks.py builds. The originals stay in runs/.

    python tools/redact_tweets.py [--check]

--check changes nothing and exits with status 1 if any quote is left.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from common import ROOT, private_dir, read_jsonl

TASKS = ("tweet_hate_testsplit", "tweet_hate", "tweet_hate_fullpool")
WORD = re.compile(r"\w+")
QUOTES = "'\"‘“"
SEED = 4  # shortest run of words matched after an opening quote
PROSE = 6  # shortest run matched elsewhere, so ordinary phrases are kept
WHOLE = 0.6  # share of a string's words from one tweet at which all of it is replaced


class Redactor:
    def __init__(self) -> None:
        self.records: dict[str, list[str]] = {}
        self.seeds: dict[tuple[str, ...], list[tuple[str, int]]] = {}
        self.exact: dict[tuple[str, ...], str] = {}
        for task in TASKS:
            for split in ("pool", "val", "test"):
                for r in read_jsonl(private_dir(task) / f"{split}.jsonl"):
                    words = WORD.findall(r["text"].lower())
                    self.records[r["id"]] = words
                    self.exact.setdefault(tuple(words), r["id"])
                    for i in range(len(words) - SEED + 1):
                        self.seeds.setdefault(tuple(words[i:i + SEED]), []).append((r["id"], i))

    def _longest(self, words: list[str], start: int) -> tuple[int, str]:
        best, best_id = 0, ""
        for rid, at in self.seeds.get(tuple(words[start:start + SEED]), ()):
            record, n = self.records[rid], SEED
            while start + n < len(words) and at + n < len(record) and words[start + n] == record[at + n]:
                n += 1
            if n > best:
                best, best_id = n, rid
        return best, best_id

    def text(self, s: str) -> str:
        tokens = list(WORD.finditer(s))
        words = [t.group().lower() for t in tokens]
        if len(words) >= 3 and tuple(words) in self.exact:
            return f"[tweet {self.exact[tuple(words)]}]"
        runs, i = [], 0
        while i < len(words):
            n, rid = self._longest(words, i)
            before = s[:tokens[i].start()].rstrip("@#. ")
            if n >= PROSE or (n >= SEED and before[-1:] in QUOTES and before):
                runs.append((i, i + n, rid))
                i += n
            else:
                i += 1
        if not runs:
            return s
        covered: dict[str, int] = {}
        for a, b, rid in runs:
            covered[rid] = covered.get(rid, 0) + b - a
        top = max(covered, key=covered.get)
        if covered[top] >= WHOLE * len(words):
            return f"[tweet {top}]"
        for a, b, rid in reversed(runs):
            start = tokens[a].start()
            while start and s[start - 1] in "@#":
                start -= 1
            s = f"{s[:start]}[tweet {rid}]{s[tokens[b - 1].end():]}"
        return s

    def value(self, v):
        if isinstance(v, dict):
            return {k: self.value(x) for k, x in v.items()}
        if isinstance(v, list):
            return [self.value(x) for x in v]
        return self.text(v) if isinstance(v, str) else v

    def file(self, path: Path, write: bool = True) -> bool:
        """Redact one file; return whether it held a quote."""
        raw = path.read_text()
        if path.suffix == ".json":
            data = json.loads(raw)
            new = self.value(data)
            if new == data:
                return False
            out = json.dumps(new, indent=2, ensure_ascii=False) + "\n"
        else:
            out = "\n".join(self.text(line) for line in raw.split("\n"))
            if out == raw:
                return False
        if write:
            path.write_text(out)
        return True


def published_files() -> list[Path]:
    files = [p for d in (ROOT / "results").iterdir() if (d / "run.json").exists()
             and str(json.loads((d / "run.json").read_text()).get("task", "")).startswith("tweet_hate")
             for p in d.glob("*.json")]
    for task in TASKS:
        files += [p for p in (ROOT / "tasks" / task).rglob("*") if p.suffix in (".json", ".md")]
    return sorted(files)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    redactor = Redactor()
    hits = [p for p in published_files() if redactor.file(p, write=not args.check)]
    for p in hits:
        print(p.relative_to(ROOT))
    print(f"{len(hits)} files {'still quote' if args.check else 'redacted for'} HatEval tweets")
    return 1 if args.check and hits else 0


if __name__ == "__main__":
    sys.exit(main())

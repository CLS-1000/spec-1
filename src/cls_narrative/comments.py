# @domain:   intelligence
# @module:   cls_narrative_comments
# @status:   testing
# @depends:  cls_narrative/stage3

"""Public-comment template clustering. A text match is required for any output.

Matching form letters are ordinary advocacy: a cluster is not evidence of
astroturfing. Filer names are never written out. No clock, network or model.

Input JSONL, one comment per line:
    {"doc_id", "docket_id", "body", "submitted_at" (ISO 8601 with offset),
     "filer_name" (optional), "copies" (optional, default 1)}
"copies" covers agencies that post one exemplar with a duplicate count.

Usage: python -m cls_narrative.comments comments.jsonl ledger.jsonl
"""

from __future__ import annotations

import hashlib
import json
import sys
import unicodedata
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

from cls_narrative.stage3 import append_ledger, canonical, cosine_bp, vectorise

SCHEMA = "cls_narrative.comments/1"


@dataclass(frozen=True)
class Params:
    threshold_bp: int = 7500   # UNCALIBRATED: set from labelled pairs
    min_comments: int = 3
    min_tokens: int = 20


@dataclass(frozen=True)
class Comment:
    doc_id: str
    docket_id: str
    body: str
    submitted_at: datetime
    filer_name: str = ""
    copies: int = 1

    @classmethod
    def from_dict(cls, d: dict) -> "Comment":
        ts = datetime.fromisoformat(d["submitted_at"].replace("Z", "+00:00"))
        if ts.tzinfo is None:
            raise ValueError(f"{d['doc_id']}: submitted_at has no UTC offset")
        copies = d.get("copies", 1)
        if type(copies) is not int or copies < 1:
            raise ValueError(f"{d['doc_id']}: copies must be a positive integer")
        nfc = lambda s: unicodedata.normalize("NFC", s)
        return cls(nfc(d["doc_id"]), nfc(d["docket_id"]), nfc(d["body"]),
                   ts.astimezone(timezone.utc), nfc(d.get("filer_name") or ""), copies)


def _fold(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _iso(ts: datetime) -> str:
    return ts.strftime("%Y-%m-%dT%H:%M:%SZ")


def _peak_24h(members: list[Comment]) -> int:
    """Most comments (counting copies) inside any 24 hours."""
    ordered = sorted(members, key=lambda c: c.submitted_at)
    best = total = start = 0
    for c in ordered:
        total += c.copies
        while c.submitted_at - ordered[start].submitted_at >= timedelta(hours=24):
            total -= ordered[start].copies
            start += 1
        best = max(best, total)
    return best


def run(comments: Iterable[Comment], params: Params = Params()) -> list[dict]:
    comments = sorted(comments, key=lambda c: (c.docket_id, c.submitted_at, c.doc_id))
    if len({c.doc_id for c in comments}) != len(comments):
        raise ValueError("duplicate doc_id")

    dockets: dict[str, list[Comment]] = defaultdict(list)
    names: dict[str, set[str]] = defaultdict(set)
    for c in comments:
        dockets[c.docket_id].append(c)
        if c.filer_name:
            names[_fold(c.filer_name)].add(c.docket_id)

    records = []
    for docket_id, rows in sorted(dockets.items()):
        # Identical texts collapse first, so a flood costs one comparison.
        texts: dict[str, list[Comment]] = defaultdict(list)
        short = 0
        for c in rows:
            if len(_fold(c.body).split()) < params.min_tokens:
                short += c.copies
            else:
                texts[_sha(_fold(c.body).encode())].append(c)
        keys = sorted(texts)
        vectors = vectorise([Comment(k, docket_id, texts[k][0].body, texts[k][0].submitted_at)
                             for k in keys])

        # All-pairs clustering, seeded by the most copied texts.
        groups: list[list[str]] = []
        for k in sorted(keys, key=lambda k: (-sum(c.copies for c in texts[k]), k)):
            for group in groups:
                if all(cosine_bp(vectors[k], vectors[o]) >= params.threshold_bp for o in group):
                    group.append(k)
                    break
            else:
                groups.append([k])

        base = {"schema": SCHEMA, "docket_id": docket_id, "params": asdict(params),
                "corpus_sha256": _sha(canonical([[c.doc_id, _sha(c.body.encode()), _iso(c.submitted_at),
                                                  c.copies] for c in rows]))}
        records.append(base | {"record_type": "docket_summary",
                               "comments": sum(c.copies for c in rows), "too_short_to_compare": short})
        for group in groups:
            members = sorted((c for k in group for c in texts[k]), key=lambda c: c.doc_id)
            total = sum(c.copies for c in members)
            if total < params.min_comments:
                continue
            records.append(base | {
                "record_type": "comment_template_cluster",
                "comments": total,
                "distinct_texts": len(group),
                "member_ids": [c.doc_id for c in members],
                "first_submitted_at": _iso(min(c.submitted_at for c in members)),
                "last_submitted_at": _iso(max(c.submitted_at for c in members)),
                "peak_24h_comments": _peak_24h(members),
                # A name match is not an identity match.
                "names_also_in_other_dockets": len(
                    {_fold(c.filer_name) for c in members
                     if c.filer_name and len(names[_fold(c.filer_name)]) > 1}),
                "interpretation": "Shared text only. Form letters are ordinary advocacy.",
            })

    for r in records:
        r["record_id"] = _sha(canonical(r))
    return records


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python -m cls_narrative.comments comments.jsonl ledger.jsonl", file=sys.stderr)
        return 2
    with open(argv[0], encoding="utf-8", newline="\n") as fh:
        comments = [Comment.from_dict(json.loads(line)) for line in fh if line.strip()]
    records = run(comments)
    written = append_ledger(Path(argv[1]), records)
    found = sum(r["record_type"] == "comment_template_cluster" for r in records)
    print(f"{len(comments)} comments, {found} clusters, {written} records written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

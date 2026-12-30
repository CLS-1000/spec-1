# @domain:   intelligence
# @module:   cls_narrative_stage3
# @loc:      gh_main
# @status:   testing
# @depends:  NONE

"""Stage 3: wire/syndication exclusion, TF-IDF cosine, time-window clustering.

No clock, network, model or randomness: the same documents and params produce
the same bytes. Scores are integers in basis points (0-10000), so records hold
no floats and can be canonicalised for signing later. Output is a standalone
payload, to be wrapped into evidence_packet.v1 by the newsroom exporter.

Input JSONL, one document per line:
    {"doc_id", "outlet" (domain), "url", "published_at" (ISO 8601 with offset),
     "title", "body"}
published_at is the outlet's publication time, never the harvest time.

record_id names the finding: a cluster keeps its ID when unrelated documents
join the corpus, so the ledger holds it once. content_sha256 covers the whole
record, including the corpus it was measured in.

Usage: python -m cls_narrative.stage3 docs.jsonl ledger.jsonl
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sys
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Optional

SCHEMA = "cls_narrative.stage3/1"
# Left out on purpose: corpus_sha256 and the similarities, which shift with the corpus.
CLUSTER_IDENTITY = ("schema", "record_type", "params", "members")


@dataclass(frozen=True)
class Params:
    threshold_bp: int = 6000      # UNCALIBRATED: set from labelled pairs
    window_hours: int = 72        # first to last member of a cluster
    min_outlets: int = 3
    min_tokens: int = 40          # shorter texts match on too little
    upstream_slack_hours: int = 1  # tolerated timestamp skew for wire originals


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


@dataclass(frozen=True)
class Doc:
    doc_id: str
    outlet: str
    url: str
    published_at: datetime
    title: str
    body: str

    @classmethod
    def from_dict(cls, d: dict) -> "Doc":
        ts = datetime.fromisoformat(d["published_at"].replace("Z", "+00:00"))
        if ts.tzinfo is None:
            raise ValueError(f"{d['doc_id']}: published_at has no UTC offset")
        outlet = nfc(d["outlet"]).strip().lower().removeprefix("www.")
        return cls(nfc(d["doc_id"]), outlet, nfc(d["url"]),
                   ts.astimezone(timezone.utc), nfc(d["title"]), nfc(d["body"]))


# ── Attribution filter ───────────────────────────────────────────────────────

_AGENCY = (r"(?:The Associated Press|Associated Press|AP|Reuters|AFP|Agence France-Presse|UPI|United Press International"
           r"|Bloomberg News|Bloomberg|Tribune News Service|The Canadian Press|Canadian Press)")
_CREDIT = r"\((?:AP|Reuters|AFP|UPI|TNS)\)"
# A byline crediting an agency: "By JANE DOE, Associated Press". It may be followed
# by the story on the same line, because feed text often loses its line breaks.
# Bloomberg needs a separator, or "By Michael R. Bloomberg" would read as a credit.
_NAME = r"[^\W\d_a-z][\w.'’-]*(?:[ \t]+[^\W\d_a-z][\w.'’-]*){1,3}"
_BYLINE = (rf"(?m)^\s*(?:By|BY)[ \t]+{_NAME}(?:(?:,[ \t]*(?:and[ \t]+)?|[ \t]+and[ \t]+){_NAME})*"
           rf"(?:[ \t]*[,|/•·–—-][ \t]*|[ \t]+(?!Bloomberg)){_AGENCY}\b"
           r"(?![ \t]+(?:Institute|Law|Government|Foundation|Center|Philanthropies)\b)")
# (kind, pattern, search only the head of the body)
_MARKERS: tuple[tuple[str, re.Pattern, bool], ...] = (
    ("press_release", re.compile(r"/\s*PRNewswire(?:-\w+)?\s*/|\((?:BUSINESS WIRE|GLOBE NEWSWIRE)\)"
                                 r"|\bGLOBE NEWSWIRE\)|\bFOR IMMEDIATE RELEASE\b"), True),
    ("wire", re.compile(rf"{_CREDIT}\s*[—–-]"), True),
    ("wire", re.compile(_BYLINE), True),
    ("wire", re.compile(rf"(?m)^\s*(?:By\s+)?{_AGENCY}\s*$"), False),
    ("wire", re.compile(rf"(?:©|\bCopyright\b)[^\n]{{0,40}}{_AGENCY}"), False),
    ("syndicated", re.compile(r"(?i)\b(?:originally (?:published|appeared)\b|republished (?:from|with)\b|syndicated from\b"
                              r"|this (?:story|article) was (?:first )?published (?:by|in|on)\b)"), False),
)
# Citing an agency for a fact does not make the article wire copy: noted, never excluded.
_CITES_WIRE = re.compile(rf"(?i:\baccording to|\breported by) {_AGENCY}\b|\b{_AGENCY} (?i:reported)\b")


def attribution(doc: Doc) -> Optional[str]:
    """How the document credits its whole text to someone else, or None."""
    for kind, pattern, head_only in _MARKERS:
        if pattern.search(doc.body[:300] if head_only else doc.body):
            return kind
    return None


def cites_wire(doc: Doc) -> bool:
    return bool(_CITES_WIRE.search(doc.body))


# ── TF-IDF ───────────────────────────────────────────────────────────────────

_WORD = re.compile(r"[^\W_]+")
_DATELINE = re.compile(rf"^.{{0,120}}?(?:{_CREDIT}|/\s*PRNewswire(?:-\w+)?\s*/)\s*[—–-]*\s*", re.S)


def tokens(doc: Doc) -> list[str]:
    """Unigrams and bigrams of the body, dateline stripped. Headlines are ignored
    because they are the part most often rewritten."""
    text = _DATELINE.sub("", doc.body, count=1)
    words = _WORD.findall(unicodedata.normalize("NFKC", text).casefold())
    return words + [f"{a} {b}" for a, b in zip(words, words[1:])]


def vectorise(docs: list[Doc]) -> dict[str, dict[str, float]]:
    counts = {d.doc_id: Counter(tokens(d)) for d in docs}
    df: Counter[str] = Counter(t for c in counts.values() for t in c)
    n = len(docs)
    out = {}
    for doc_id, c in counts.items():
        vec = {t: (1 + math.log(f)) * (math.log((1 + n) / (1 + df[t])) + 1) for t, f in sorted(c.items())}
        norm = math.sqrt(math.fsum(v * v for v in vec.values())) or 1.0
        out[doc_id] = {t: v / norm for t, v in vec.items()}
    return out


def cosine_bp(a: dict[str, float], b: dict[str, float]) -> int:
    if len(b) < len(a):
        a, b = b, a
    return min(10000, round(10000 * math.fsum(v * b[t] for t, v in a.items() if t in b)))


# ── Clustering ───────────────────────────────────────────────────────────────

def canonical(obj) -> bytes:
    """Sorted, compact UTF-8. Equals RFC 8785 for this schema (ASCII keys, no floats)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def _sha(obj) -> str:
    return hashlib.sha256(canonical(obj)).hexdigest()


def seal(record: dict, identity: Iterable[str] = ()) -> dict:
    """Add content_sha256 (every field) and record_id (the identity fields, or
    every field when none are named)."""
    content = _sha(record)
    keys = tuple(identity)
    return record | {"content_sha256": content,
                     "record_id": _sha({k: record[k] for k in keys}) if keys else content}


def _iso(ts: datetime) -> str:
    return ts.strftime("%Y-%m-%dT%H:%M:%SZ")


def run(docs: Iterable[Doc], params: Params = Params()) -> list[dict]:
    """One run_summary record, then one convergence_cluster record per cluster."""
    docs = sorted(docs, key=lambda d: (d.published_at, d.doc_id))
    if len({d.doc_id for d in docs}) != len(docs):
        raise ValueError("duplicate doc_id")
    vectors = vectorise(docs)

    @lru_cache(maxsize=None)
    def sim(a: str, b: str) -> int:
        return cosine_bp(vectors[a], vectors[b])

    excluded: dict[str, dict] = {}
    attributed = []
    for d in docs:
        kind = attribution(d)
        if kind:
            excluded[d.doc_id] = {"doc_id": d.doc_id, "reason": kind}
            attributed.append(d)
        elif len(_WORD.findall(d.body)) < params.min_tokens:
            excluded[d.doc_id] = {"doc_id": d.doc_id, "reason": "too_short"}

    # Unlabelled copies of a known wire story or release. A reference published
    # well after the document cannot be its source.
    slack = params.upstream_slack_hours * 3600
    for d in docs:
        if d.doc_id in excluded:
            continue
        for ref in attributed:
            if ((ref.published_at - d.published_at).total_seconds() <= slack
                    and sim(d.doc_id, ref.doc_id) >= params.threshold_bp):
                excluded[d.doc_id] = {"doc_id": d.doc_id, "reason": "copy_of_attributed", "ref": ref.doc_id}
                break

    # Complete linkage: every member resembles every other, so a chain of small
    # edits cannot pull unrelated texts into one cluster.
    clusters: list[list[Doc]] = []
    for d in docs:
        if d.doc_id in excluded:
            continue
        for members in clusters:
            age = (d.published_at - members[0].published_at).total_seconds()
            if age <= params.window_hours * 3600 and all(
                    sim(d.doc_id, m.doc_id) >= params.threshold_bp for m in members):
                members.append(d)
                break
        else:
            clusters.append([d])

    corpus = _sha([[d.doc_id, d.outlet, d.url, _iso(d.published_at),
                    hashlib.sha256(d.body.encode()).hexdigest()] for d in docs])
    base = {"schema": SCHEMA, "stage": 3, "params": asdict(params), "corpus_sha256": corpus}
    records = [seal(base | {"record_type": "run_summary", "documents": len(docs),
                            "excluded": [excluded[k] for k in sorted(excluded)]})]

    for members in clusters:
        # A member that names or links another member's outlet is not independent.
        citing = sorted(
            [m.doc_id, o.doc_id] for m in members for o in members
            if m.outlet != o.outlet and o.outlet in m.body.casefold())
        citing_ids = {c[0] for c in citing}
        outlets = sorted({m.outlet for m in members if m.doc_id not in citing_ids})
        if len(outlets) < params.min_outlets:
            continue
        pairs = [[a.doc_id, b.doc_id, sim(a.doc_id, b.doc_id)]
                 for i, a in enumerate(members) for b in members[i + 1:]]
        records.append(seal(base | {
            "record_type": "convergence_cluster",
            "cluster_key": _sha(sorted(m.doc_id for m in members)),
            "independent_outlets": outlets,
            "first_published_at": _iso(members[0].published_at),
            "last_published_at": _iso(members[-1].published_at),
            "members": [{"doc_id": m.doc_id, "outlet": m.outlet, "url": m.url, "title": m.title,
                         "published_at": _iso(m.published_at),
                         "body_sha256": hashlib.sha256(m.body.encode()).hexdigest()} for m in members],
            "pair_similarity_bp": pairs,
            "min_similarity_bp": min(p[2] for p in pairs),
            "cross_citations": citing,
            "cites_wire": sorted(m.doc_id for m in members if cites_wire(m)),
            "interpretation": "Text convergence only. Not evidence of coordination or intent.",
        }, CLUSTER_IDENTITY))
    return records


def append_ledger(path: Path, records: list[dict]) -> int:
    """Append records not already present, then fsync. Single writer."""
    path = Path(path)
    seen = set()
    if path.exists():
        with path.open(encoding="utf-8", newline="\n") as fh:
            # A corrupt line raises: an evidence ledger should not be skipped over.
            seen = {json.loads(line)["record_id"] for line in fh if line.strip()}
    new = [r for r in records if r["record_id"] not in seen]
    if not new:
        return 0
    created = not path.exists()
    with path.open("ab") as fh:
        fh.write(b"".join(canonical(r) + b"\n" for r in new))
        fh.flush()
        os.fsync(fh.fileno())
    if created:
        fd = os.open(path.parent or ".", os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    return len(new)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python -m cls_narrative.stage3 docs.jsonl ledger.jsonl", file=sys.stderr)
        return 2
    with open(argv[0], encoding="utf-8", newline="\n") as fh:
        docs = [Doc.from_dict(json.loads(line)) for line in fh if line.strip()]
    records = run(docs)
    written = append_ledger(Path(argv[1]), records)
    print(f"{len(docs)} docs, {len(records[0]['excluded'])} excluded, "
          f"{len(records) - 1} clusters, {written} records written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

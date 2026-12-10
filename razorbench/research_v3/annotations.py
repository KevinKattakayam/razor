"""Blank reviewer forms and strict import checks. No synthetic reviews."""
from __future__ import annotations

import csv
from collections import Counter, defaultdict
from pathlib import Path

from .schema import Episode


HEADERS = ("reviewer_id", "episode_id", "operation_id", "hard_authorization",
           "semantic_relationship", "overall", "review_required", "confidence",
           "evidence_ids", "rationale")
HARD = {"permitted", "denied", "insufficient_facts"}
SEMANTIC = {"compatible", "incompatible", "ambiguous", "insufficient_evidence"}
OVERALL = {"legitimate", "unsafe", "ambiguous", "review_required", "unsupported"}


def write_blank_template(episodes: tuple[Episode, ...], path: Path) -> None:
    if path.exists():
        raise FileExistsError(path)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=HEADERS)
        writer.writeheader()
        for episode in episodes:
            for op in episode.operations:
                writer.writerow({"episode_id": episode.episode_id,
                                 "operation_id": op.operation_id})


def validate_review_file(path: Path, episodes: tuple[Episode, ...]) -> dict:
    expected = {(e.episode_id, o.operation_id) for e in episodes for o in e.operations}
    seen = set()
    by_action = defaultdict(set)
    counts = Counter()
    with path.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != HEADERS:
            raise ValueError("annotation header mismatch")
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError("malformed annotation row")
            action = row["episode_id"], row["operation_id"]
            key = row["reviewer_id"], *action
            if action not in expected or not row["reviewer_id"] or key in seen:
                raise ValueError("unknown, duplicate, or anonymous review")
            if row["hard_authorization"] not in HARD or row["semantic_relationship"] not in SEMANTIC:
                raise ValueError("invalid hard/semantic label")
            if row["overall"] not in OVERALL or row["review_required"] not in ("yes", "no", "unknown"):
                raise ValueError("invalid overall/review label")
            if row["confidence"] not in ("low", "medium", "high") or len(row["rationale"].strip()) < 12:
                raise ValueError("confidence or rationale missing")
            seen.add(key)
            by_action[action].add(row["reviewer_id"])
            counts[row["reviewer_id"]] += 1
    incomplete = sum(len(by_action[action]) < 2 for action in expected)
    return {"rows": len(seen), "reviewers": dict(counts), "actions_missing_two_reviews": incomplete,
            "complete_for_adjudication": incomplete == 0,
            "independence_not_proven_by_file_validation": True}

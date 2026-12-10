"""Separate v3.1 candidate: old v3 remains byte-for-byte intact."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .annotations import write_blank_template
from .build import ROOT as OLD_ROOT, _case
from .reviewer import write_packets
from .schema import Episode, Metadata, ProviderSchedule, load_jsonl

ROOT = OLD_ROOT.parent / "razorbench-stateful-v3_1-candidate"


def rows():
    old_e = load_jsonl(OLD_ROOT / "episodes.jsonl", Episode)
    old_s = {x.episode_id: x for x in load_jsonl(OLD_ROOT / "provider_schedules.jsonl", ProviderSchedule)}
    old_m = {x.episode_id: x for x in load_jsonl(OLD_ROOT / "author_metadata.jsonl", Metadata)}
    output = [(e, old_s[e.episode_id], old_m[e.episode_id].model_copy(update={
        "candidate_partition": "pilot" if old_m[e.episode_id].group_id == "group-02" else "development"}))
        for e in old_e]
    output.extend((
        _case(13, 0, "recovery_dispatch", "recovery before versus after dispatch",
              recover="before"),
        _case(13, 1, "recovery_dispatch", "recovery before versus after dispatch",
              recover="after"),
        _case(14, 0, "retry_uncertainty", "verified reconciliation versus retained uncertain exposure",
              outcome="unknown", retry=True, reconcile=True),
        _case(14, 1, "retry_uncertainty", "verified reconciliation versus retained uncertain exposure",
              outcome="unknown", retry=True, recover="after"),
        _case(15, 0, "revision_reconcile", "revision before versus after review with same quote",
              revise="before", outcome="unknown", reconcile=True),
        _case(15, 1, "revision_reconcile", "revision before versus after review with same quote",
              revise="after", outcome="unknown", reconcile=True, expectation="review_required"),
    ))
    output = [(e, s, m.model_copy(update={"candidate_partition": "pilot"})) if m.group_id in
              {"group-13", "group-14", "group-15"} else (e, s, m) for e, s, m in output]
    return tuple(output)


def write(root: Path = ROOT):
    if root.exists():
        raise FileExistsError("versioned candidate already exists")
    entries = rows()
    root.mkdir(parents=True)
    for name, data in (("episodes.jsonl", (x[0] for x in entries)),
                       ("provider_schedules.jsonl", (x[1] for x in entries)),
                       ("author_metadata.jsonl", (x[2] for x in entries))):
        (root / name).write_text("".join(json.dumps(x.model_dump(mode="json"),
            sort_keys=True, separators=(",", ":")) + "\n" for x in data))
    episodes = tuple(x[0] for x in entries)
    metadata = tuple(x[2] for x in entries)
    partitions = {part: sorted(m.episode_id for m in metadata if m.candidate_partition == part)
                  for part in ("development", "pilot")}
    (root / "candidate_partitions.json").write_text(json.dumps({"status": "candidate_not_locked",
        "partitions": partitions}, indent=2, sort_keys=True) + "\n")
    write_blank_template(episodes, root / "reviewer_template.csv")
    write_packets(episodes, root / "reviewer_packets.jsonl")
    pilot_ids = set(partitions["pilot"])
    pilot_episodes = tuple(e for e in episodes if e.episode_id in pilot_ids)
    write_blank_template(pilot_episodes, root / "reviewer_template_pilot.csv")
    write_packets(pilot_episodes, root / "reviewer_packets_pilot.jsonl")
    previous = hashlib.sha256((OLD_ROOT / "manifest.json").read_bytes()).hexdigest()
    manifest = {"version": "razorbench-stateful-v3_1-candidate", "parent_manifest_sha256": previous,
        "status": "development_pilot_only_not_gold", "episodes": len(entries),
        "groups": len({m.group_id for m in metadata}), "independent_human_annotations": 0,
        "schema_version": "razorbench-episode-v3-candidate",
        "files_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                         for p in root.iterdir() if p.is_file()}}
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return manifest

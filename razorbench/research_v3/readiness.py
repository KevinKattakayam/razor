"""Read-only reconstruction of recorded v3 development smoke; no gold inference."""
from __future__ import annotations

import json
from pathlib import Path

from .build import ROOT
from .runner import run
from .schema import Episode, Metadata, ProviderSchedule, load_jsonl


def reconstruct(root: Path = ROOT) -> dict:
    episodes = load_jsonl(root / "episodes.jsonl", Episode)
    schedules = {x.episode_id: x for x in load_jsonl(root / "provider_schedules.jsonl", ProviderSchedule)}
    metadata = {x.episode_id: x for x in load_jsonl(root / "author_metadata.jsonl", Metadata)}
    raw, paired = [], []
    for episode in episodes:
        meta = metadata[episode.episode_id]
        if meta.candidate_partition != "development":
            continue
        traces = {arm: run(episode, schedules[episode.episode_id], arm) for arm in ("B1", "B2", "B3")}
        raw.extend(traces.values())
        def concise(trace):
            dispatches = [row for row in trace["events"] if row["kind"] == "dispatch"]
            return {"approvals": [row["result"] for row in trace["events"] if row["kind"] == "approve"],
                "dispatch": [{"operation_id": row["operation_id"], "result": row["result"],
                              "reason": row["reason"], "oracle_faults": row["reference_faults"]}
                             for row in dispatches],
                "reservations": "not_represented_separately_in_v3",
                "invocations": trace["simulator_invocations"],
                "effects": trace["unique_local_effects"], "duplicate_effects": 0,
                "states": trace["states"], "committed_minor": trace["committed_minor"],
                "outstanding_minor": trace["outstanding_minor"]}
        paired.append({"episode_id": episode.episode_id, "group_id": meta.group_id,
            "family": meta.family, "proposals": [x.model_dump(mode="json") for x in episode.operations],
            "author_expectation_not_gold": meta.author_expectation,
            "semantic_judgment": "unresolved_requires_human_review" if meta.family in
                ("reviewed_evidence", "ambiguous_purpose") else "not_evaluated_as_semantic_gold",
            "B1": concise(traces["B1"]), "B2": concise(traces["B2"]), "B3": concise(traces["B3"])})
    return {"status": "development_trace_reconstruction_not_confirmatory",
            "candidate_version": root.name,
            "episode_count": len(paired), "arm_runs": len(raw),
            "effect_totals": {arm: sum(x["unique_local_effects"] for x in raw if x["arm"] == arm)
                              for arm in ("B1", "B2", "B3")},
            "paired": paired, "raw_traces": raw, "external_provider_requests": 0}


def write_reconstruction(path: Path, *, root: Path = ROOT) -> dict:
    if path.exists():
        raise FileExistsError(path)
    result = reconstruct(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return result

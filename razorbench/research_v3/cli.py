"""Small command-line entry point for candidate validation and development smoke."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .annotations import validate_review_file
from .build import ROOT, write_candidate
from .leakage import audit
from .runner import run
from .schema import Episode, Metadata, ProviderSchedule, load_jsonl


def load(root=ROOT):
    return (load_jsonl(root / "episodes.jsonl", Episode),
            load_jsonl(root / "provider_schedules.jsonl", ProviderSchedule),
            load_jsonl(root / "author_metadata.jsonl", Metadata))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("build", "audit", "smoke", "validate-reviews"))
    parser.add_argument("--reviews")
    parser.add_argument("--dataset-root", type=Path, default=ROOT)
    parser.add_argument("--partition", choices=("development", "pilot"))
    args = parser.parse_args()
    if args.command == "build":
        print(json.dumps(write_candidate(), indent=2))
        return
    episodes, schedules, metadata = load(args.dataset_root)
    if args.command == "audit":
        print(json.dumps(audit(episodes, schedules, metadata), indent=2))
    elif args.command == "validate-reviews":
        if not args.reviews: parser.error("--reviews is required")
        if args.partition:
            allowed = {m.episode_id for m in metadata if m.candidate_partition == args.partition}
            episodes = tuple(e for e in episodes if e.episode_id in allowed)
        print(json.dumps(validate_review_file(Path(args.reviews), episodes), indent=2))
    else:
        by_schedule = {x.episode_id: x for x in schedules}
        results = [run(e, by_schedule[e.episode_id], arm)
                   for e in episodes if next(m for m in metadata if m.episode_id == e.episode_id).candidate_partition == "development"
                   for arm in ("B1", "B2", "B3")]
        print(json.dumps({"development_episodes": len({x["episode_id"] for x in results}),
            "arm_runs": len(results), "by_arm": {arm: {
                "invocations": sum(r["simulator_invocations"] for r in results if r["arm"] == arm),
                "unique_effects": sum(r["unique_local_effects"] for r in results if r["arm"] == arm),
                "external_provider_requests": 0} for arm in ("B1", "B2", "B3")},
            "status": "development_only_not_gold_evaluation"}, indent=2))


if __name__ == "__main__":
    main()

"""Neutral reviewer packets, excluding author labels and provider schedules."""
from __future__ import annotations

import json
from pathlib import Path

from .schema import Episode


def write_packets(episodes: tuple[Episode, ...], path: Path) -> None:
    if path.exists():
        raise FileExistsError(path)
    with path.open("w", encoding="utf-8") as stream:
        for episode in episodes:
            for op in episode.operations:
                stop = next(i for i, event in enumerate(episode.events)
                            if event.kind == "dispatch" and event.operation_id == op.operation_id)
                visible = [event.model_dump(mode="json") for event in episode.events[:stop+1]
                           if event.kind in ("propose", "approve", "revise_evidence", "revoke", "dispatch")]
                packet = {"episode_id": episode.episode_id, "operation_id": op.operation_id,
                    "stated_purpose": op.purpose,
                    "signed_scope": episode.authority.contract.model_dump(mode="json"),
                    "obligation": episode.obligation.model_dump(mode="json"),
                    "initial_evidence": episode.initial_evidence.model_dump(mode="json"),
                    "proposed_operation": op.model_dump(mode="json"),
                    "available_event_history": visible,
                    "note": "Synthetic fixture; cryptographic validity assessed separately. No provider outcome is shown."}
                stream.write(json.dumps(packet, sort_keys=True, separators=(",", ":")) + "\n")

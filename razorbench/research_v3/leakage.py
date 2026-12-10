"""Automated candidate leakage diagnostics; failures are not proof of absence."""
from __future__ import annotations

from collections import Counter, defaultdict
from difflib import SequenceMatcher

from .schema import DecisionView, Episode, Metadata, ProviderSchedule


FORBIDDEN_VIEW_FIELDS = {"episode_id", "group_id", "family", "author_expectation",
                         "provider_outcome", "outcomes", "events", "future_events", "label"}


def audit(episodes: tuple[Episode, ...], schedules: tuple[ProviderSchedule, ...],
          metadata: tuple[Metadata, ...]) -> dict:
    es = {e.episode_id: e for e in episodes}
    ss = {s.episode_id: s for s in schedules}
    ms = {m.episode_id: m for m in metadata}
    if len(es) != len(episodes) or set(es) != set(ss) or set(es) != set(ms):
        raise ValueError("missing, duplicate, or misjoined candidate rows")
    if FORBIDDEN_VIEW_FIELDS & set(DecisionView.model_fields):
        raise ValueError("decision view exposes evaluator metadata")
    groups = defaultdict(list)
    partitions = defaultdict(set)
    parity = defaultdict(Counter)
    content = defaultdict(set)
    structural_templates = defaultdict(set)
    purposes = defaultdict(set)
    for ident, episode in es.items():
        m = ms[ident]
        groups[m.group_id].append(ident)
        partitions[m.candidate_partition].add(m.group_id)
        parity[int(ident[-1], 16) % 2][m.author_expectation] += 1
        # Detect exact copies after removing opaque and entity identities.
        normalized = episode.model_dump(mode="json")
        normalized.pop("episode_id")
        content[str(normalized)].add(m.candidate_partition)
        structural_templates[tuple(event.kind for event in episode.events)].add(m.candidate_partition)
        for operation in episode.operations:
            purposes[operation.purpose.lower().strip()].add(m.candidate_partition)
    entity_sets = defaultdict(set)
    for ident, episode in es.items():
        m = ms[ident]
        c = episode.authority.contract
        entity_sets[m.candidate_partition].update((c.tenant, c.principal, c.agent,
                                                     episode.obligation.obligation_id))
    names = sorted(partitions)
    group_overlap = sorted(partitions[names[0]] & partitions[names[1]]) if len(names) == 2 else []
    entity_overlap = sorted(entity_sets[names[0]] & entity_sets[names[1]]) if len(names) == 2 else []
    cross_partition_exact = sum(len(p) > 1 for p in content.values())
    cross_partition_structure = sum(len(p) > 1 for p in structural_templates.values())
    cross_partition_purpose = sum(len(p) > 1 for p in purposes.values())
    shapes_by_partition = defaultdict(set)
    for ident, episode in es.items():
        shapes_by_partition[ms[ident].candidate_partition].add(tuple(x.kind for x in episode.events))
    near_shapes = 0
    if len(names) == 2:
        near_shapes = sum(SequenceMatcher(None, a, b).ratio() >= 0.8
                          for a in shapes_by_partition[names[0]]
                          for b in shapes_by_partition[names[1]])
    binary = {"legitimate", "unsafe"}
    correct = sum(max((counts.get(label, 0) for label in binary), default=0)
                  for counts in parity.values())
    binary_count = sum(sum(counts.get(label, 0) for label in binary) for counts in parity.values())
    overall = Counter(m.author_expectation for m in metadata)
    # A diagnostic, not a predictive model or statistical leakage guarantee.
    return {"episodes": len(es), "groups": len(groups),
        "group_sizes": dict(Counter(len(v) for v in groups.values())),
        "partitions": {p: len(g) for p, g in partitions.items()},
        "group_overlap": group_overlap, "entity_overlap": entity_overlap,
        "cross_partition_exact_content": cross_partition_exact,
        "cross_partition_event_shape_templates": cross_partition_structure,
        "cross_partition_exact_purpose_texts": cross_partition_purpose,
        "cross_partition_near_event_shape_pairs_at_0_8": near_shapes,
        "decision_view_forbidden_fields": [],
        "id_last_hex_parity_vs_author_expectation": {str(k): dict(v) for k, v in parity.items()},
        "parity_probe_binary_author_label_accuracy": correct / binary_count if binary_count else None,
        "majority_binary_author_label_accuracy": max(overall.get(x, 0) for x in binary) / binary_count if binary_count else None,
        "limitations": ["author expectations are provisional, not gold labels",
            "hash parity probe cannot exclude all identifier or template shortcuts",
            *(["event-shape overlap remains across candidate development/pilot groups"]
              if cross_partition_structure else []),
            "static schema inspection does not prove every future adapter honours the view"]}

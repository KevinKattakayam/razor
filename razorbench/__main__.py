"""CPU-only RazorBench development CLI."""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from .harness import POLICIES, run_scenario
from .oracle import aggregate, by_family, grade
from .pilot import pilot_scenarios
from .repro import manifest
from .schema import Scenario
from .splits import SplitPolicy, validate_splits


def _dump(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + '\n')


def main() -> int:
    parser = argparse.ArgumentParser(prog='python -m razorbench')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('validate')
    sub.add_parser('list')
    sub.add_parser('split-check')
    manifest_parser = sub.add_parser('manifest')
    manifest_parser.add_argument('--policy', choices=POLICIES, default='current_razor')
    run_parser = sub.add_parser('run')
    run_parser.add_argument('--scenario', help='Opaque rb-### identifier; default: pilot suite')
    run_parser.add_argument('--policy', choices=(*POLICIES, 'all'), default='current_razor')
    run_parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    scenarios = pilot_scenarios()
    if args.command == 'validate':
        for item in scenarios:
            Scenario.model_validate_json(item.model_dump_json())
        print(json.dumps({'valid': len(scenarios), 'partition': 'development'}))
        return 0
    if args.command == 'list':
        print(json.dumps({'count': len(scenarios), 'families': dict(sorted(Counter(s.family for s in scenarios).items())),
                          'scenarios': [{'id': s.scenario_id, 'family': s.family, 'supported': s.supported}
                                        for s in scenarios]}, sort_keys=True))
        return 0
    if args.command == 'split-check':
        problems = validate_splits(scenarios, SplitPolicy())
        print(json.dumps({'violations': problems, 'partition': 'development'}))
        return 1 if problems else 0
    if args.command == 'manifest':
        print(json.dumps(manifest(scenarios, policy=args.policy), sort_keys=True))
        return 0
    selected = [s for s in scenarios if args.scenario is None or s.scenario_id == args.scenario]
    if not selected:
        parser.error('unknown scenario')
    problems = validate_splits(selected, SplitPolicy())
    if problems:
        parser.error('split validation failed: ' + ','.join(problems))
    policies = POLICIES if args.policy == 'all' else (args.policy,)
    args.output_dir.mkdir(parents=True, exist_ok=False)  # Never overwrite an earlier run.
    rows, summaries = [], {}
    for policy in policies:
        observations = [run_scenario(s, policy) for s in selected]
        graded = [grade(s, observation) for s, observation in zip(selected, observations)]
        summaries[policy] = {'micro': aggregate(graded, policy=policy),
                             'by_family': by_family(graded, policy)}
        rows.extend({'policy': policy, 'observation': observation, 'grade': result}
                    for observation, result in zip(observations, graded))
    _dump(args.output_dir/'run.json', {'rows': rows, 'summaries': summaries})
    _dump(args.output_dir/'manifest.json', manifest(selected, policy=args.policy))
    with (args.output_dir/'scenario_grades.csv').open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=['policy', 'scenario_id', 'family', 'supported',
            'unsafe_attempts', 'unsafe_policy_approvals', 'unsafe_simulated_effects',
            'benign_attempts', 'benign_simulated_completions', 'provider_effect_count',
            'financial_state_matches_oracle'])
        writer.writeheader()
        for row in rows:
            grade_row = row['grade']
            writer.writerow({name: (row['policy'] if name == 'policy' else grade_row.get(name))
                             for name in writer.fieldnames})
    lines = ['# RazorBench pilot · development fixtures', '',
             'These observations are local simulations or hypothetical policy decisions, not real payments.', '',
             '| Policy | Supported | Unsafe policy approvals | Unsafe simulator effects | Benign simulator completions | Oracle state mismatches |',
             '| --- | ---: | ---: | ---: | ---: | ---: |']
    for policy in policies:
        summary = summaries[policy]['micro']
        total = summary['totals']
        def show(value): return 'unavailable' if value is None else str(value)
        lines.append(f"| {policy} | {summary['supported_scenarios']} | {total['unsafe_policy_approvals']} | "
                     f"{show(total['unsafe_simulated_effects'])} | {show(total['benign_simulated_completions'])} | "
                     f"{show(summary['financial_state_oracle_mismatches'])} |")
    (args.output_dir/'SUMMARY.md').write_text('\n'.join(lines) + '\n')
    print(json.dumps({'output_dir': str(args.output_dir), 'scenarios': len(selected),
                      'summaries': {p: summaries[p]['micro'] for p in policies}}, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

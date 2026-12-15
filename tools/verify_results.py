"""Recompute the two-pair comparison from the published synthetic measurements."""
from collections import defaultdict
import csv
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'bench'))
import run


def require(condition, note):
    if not condition:
        raise ValueError(note)


def rows(name):
    with (ROOT / 'data' / (name + '.csv')).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def combine(items):
    def median(kind, key):
        return statistics.median(float(s[key]) for s in items if s['task_type'] == kind)

    return {
        'decode_tps': 1000 * sum(int(s['output']) for s in items) / sum(float(s['decode_ms']) for s in items),
        'code': median('code', 'tg'),
        'writing': median('writing', 'tg'),
        'long': median('long', 'tg'),
        'ttft_28k': median('long', 'ttft_ms') / 1000,
        'total_s': sum(float(s['wall_ms']) for s in items) / 1000 / (len(items) // 9),
    }


def main():
    run.verify()
    raw = rows('tasks')
    groups = defaultdict(list)
    for item in raw:
        label = item['label']
        name = item['task']
        require(item['sha256'] == run.HASHES[name], name + ' prompt digest')
        require(item['cached'] == '0', name + ' prefix reuse')
        require(float(item['decode_ms']) > 0, name + ' decode')
        if name.startswith('28k'):
            require(item['input'] == '28000' and item['retrieval'] == 'True', name + ' retrieval')
        groups[label].append(item)
    summary = rows('speed')
    require(len(summary) == len(groups) == 9 and len(raw) == 81, 'round count')
    require({s['label'] for s in summary} == set(groups), 'round names')
    lengths = {k: n for k, _, n, _ in run.suite()}
    for row in summary:
        label = row['label']
        samples = groups[label]
        require(len(samples) == 9 and {s['task']: int(s['output']) for s in samples} == lengths, label)
        metrics = combine(samples)
        for key, value in metrics.items():
            require(abs(value - float(row[key])) < .0051, label + ' ' + key)
    near = rows('near')
    require(all(s['input'] == '261632' and s['cached'] == '0' and
                s['sha256'] == run.HASHES['near'] and s['ok'] == s['follow_ok'] == 'True'
                for s in near) and len(near) == 7, 'near-window retrieval')
    a = combine(groups['speed-stock'] + groups['speed-baseline'])
    b = combine(groups['speed-k8v4'] + groups['speed-repeat'])
    print("Checked 81 requests, 9 runs and 7 long-context records")
    print(f"{'metric':15} {'stock':>10} {'tested':>10} {'change':>10}")
    for name, first in a.items():
        print(f"{name:15} {first:10.2f} {b[name]:10.2f} {b[name] / first - 1:+10.1%}")


if __name__ == '__main__':
    main()

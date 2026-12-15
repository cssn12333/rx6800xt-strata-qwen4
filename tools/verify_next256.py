"""Offline checks for the second 256K experiment. No server or model required."""
import csv
from math import isfinite
from pathlib import Path
from statistics import median

DATA = Path(__file__).resolve().parents[1] / "data" / "next256"
MODELS = ("original", "heretic")
PROFILES = ("old", "new")
EFFORTS = ("off", "low")


def require(condition, note):
    if not condition:
        raise ValueError(note)


def read(name, *index):
    records = {}
    with (DATA / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
        for line, row in enumerate(csv.DictReader(f), 2):
            key = tuple(row[k] for k in index)
            require(key not in records, f"{name} line {line}: duplicate {key}")
            for field in row.keys() - {"model", "effort", "profile"}:
                value = float(row[field])
                require(isfinite(value) and value >= 0, f"{name} line {line}: {field}")
                row[field] = value
            records[key] = row
    return records


def speed():
    runs = read("runs", "model", "run")
    require(len(runs) == 8, "expected eight speed runs")
    print("model profile combined_tps first_tps rest_tps median_28k_ttft_s mean_wall_s")
    for model in MODELS:
        order = ("new", "old", "old", "new") if model == "original" else ("old", "new", "new", "old")
        rows = [runs[model, str(i)] for i in range(1, 5)]
        for r, profile in zip(rows, order):
            require(r["profile"] == profile and r["effort"] == "off", model + " order")
            require(r["requests"] == 9 and r["output"] == 2688 and r["retrieval"] == 3
                    and r["cached"] == 0, model + " workload")
            require(0 < r["first_decode_ms"] < r["decode_ms"] < r["wall_ms"], model + " timing")
        rates = []
        for profile in PROFILES:
            pair = [r for r in rows if r["profile"] == profile]
            output = sum(r["output"] for r in pair)
            first = 256 * len(pair)
            decode = sum(r["decode_ms"] for r in pair) / 1000
            initial = sum(r["first_decode_ms"] for r in pair) / 1000
            ttft = median(r[f"ttft{i}_ms"] for r in pair for i in (1, 2, 3)) / 1000
            wall = sum(r["wall_ms"] for r in pair) / len(pair) / 1000
            rates.append(output / decode)
            print(model, profile, f"{rates[-1]:.3f} {first / initial:.3f}",
                  f"{(output - first) / (decode - initial):.3f} {ttft:.3f} {wall:.3f}")
        print(f"  combined change {rates[1] / rates[0] - 1:+.1%}")


def dialogs():
    dialogs = read("dialog", "effort", "profile")
    require(len(dialogs) == 4, "expected four dialog runs")
    print("heretic profile wall_s long_tps branch_s deepbranch_s return_s correct")
    for effort in EFFORTS:
        for profile in PROFILES:
            r = dialogs[effort, profile]
            require(r["requests"] == 8 and 0 <= r["correct"] <= r["checks"] == 4,
                    "dialog workload")
            require(r["long_output"] == 4 * (384 if effort == "off" else 640)
                    and r["output"] >= r["long_output"], "dialog output")
            require(0 < r["long_decode_ms"] < r["wall_ms"], "dialog timing")
            tps = r["long_output"] * 1000 / r["long_decode_ms"]
            print(effort, profile, f"{r['wall_ms'] / 1000:.3f} {tps:.2f}",
                  *(f"{r[k + '_ttft_ms'] / 1000:.3f}" for k in ("branch", "deepbranch", "return")),
                  f"{r['correct']:.0f}/4")
        change = dialogs[effort, "new"]["wall_ms"] / dialogs[effort, "old"]["wall_ms"] - 1
        print(f"  wall time change {change:+.1%}")


def checks():
    qa = read("qa", "model", "profile", "effort")
    near = read("near", "model")
    require(len(qa) == 8 and len(near) == 2, "QA and near-window groups")
    for model in MODELS:
        for effort in EFFORTS:
            for profile in PROFILES:
                r = qa[model, profile, effort]
                require(0 <= r["correct"] <= r["questions"] == 16, "QA workload")
                print(model, effort, profile, f"{r['correct']:.0f}/16",
                      f"median visible {r['median_ttft_ms'] / 1000:.3f} s")
        r = near[model,]
        require(r["effort"] == "off" and r["profile"] == "new" and r["checks_ok"] == 2
                and r["input"] == 261632 and r["output"] == 192
                and r["follow_cached"] == 261823, "near-window retrieval")
        print(model, f"near {r['ttft_ms'] / 1000:.3f} s {r['decode_tps']:.1f} tok/s",
              f"follow {r['follow_ttft_ms'] / 1000:.3f} s")


if __name__ == "__main__":
    speed()
    dialogs()
    checks()

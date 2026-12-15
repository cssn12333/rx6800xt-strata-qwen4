"""Choose a preset for the next launch. No model startup or network access."""
import argparse
import hashlib
import json
from pathlib import Path
import os
import struct
import tuning256 as tuning

BASE = Path(__file__).resolve().parent


def build_table(variant):
    """Reconstruct STRP v1 from a permutation of layer * 256 + expert IDs."""
    source = BASE.parent / 'profiles' / f'{variant}-iq4-v1.txt'
    order = [int(x) for x in source.read_text('ascii').split()]
    n = 40 * 256
    if sorted(order) != list(range(n)):
        raise ValueError(f'{source.name} 应包含每个专家编号各一次。')
    raw = bytearray(struct.pack('<4s5I', b'STRP', 1, 40, 256, n, n))
    ranks = [0] * n
    for rank, index in enumerate(order):
        raw.extend(struct.pack('<HH', *divmod(index, 256)))
        ranks[index] = rank
    raw.extend(struct.pack(f'<{n}I', *ranks))
    if hashlib.sha256(raw).hexdigest() != tuning.RANKINGS[variant]:
        raise ValueError(f'{source.name} 与实测排序不符。')
    return bytes(raw)


def ranked_files():
    folder = BASE / 'profiles-256k'
    missing = {}
    for variant, digest in tuning.RANKINGS.items():
        raw = build_table(variant)
        dest = folder / f'{variant}-iq4-v1.bin'
        if not dest.exists():
            missing[dest] = raw
        elif not dest.is_file() or tuning.sha(dest) != digest:
            raise ValueError(f'请先备份并移开现有的 {dest.name}，脚本不会覆盖它。')
    return missing


def select(name, *, check=False):
    preset = BASE.parent / "profiles" / (name + ".json")
    settings = BASE / "settings.json"
    raw = preset.read_bytes()
    values = json.loads(raw.decode("utf-8-sig"))
    if name != "start":
        engine = BASE / "engine/strata.exe"
        if not engine.is_file() or tuning.sha(engine) != tuning.STOCK_SHA:
            raise ValueError("未找到指定版本的原版程序，请参阅 SETUP.md。")
        if values["rx6800xt_patch"]:
            if not tuning.PATCH.is_file() or tuning.sha(tuning.PATCH) != tuning.TRIAL_SHA:
                raise ValueError("未找到匹配的实验副本，请参阅 docs/PATCH.md。")
        print("本配置使用 0 MiB 预留并关闭引擎显存预算限制。显存紧张可能导致卡顿或请求失败。")
    tables = ranked_files() if values.get("fast_256k") else {}
    print("方案", name, "| 256K 显存预留", values["reserve_256k"], "MiB | 生成配置", values["decode_256k"], "| 推理", values["effort"])
    if check:
        return
    previous = settings.read_bytes() if settings.exists() else None
    if previous == raw and not tables:
        print("已是所选配置。")
        return
    if input("这会更新 launch/settings.json，下次启动生效。输入 Y 确认  ").strip().lower() != "y":
        print("已取消。")
        return
    if previous != (settings.read_bytes() if settings.exists() else None):
        raise ValueError("设置已变动，请重新选择。")
    for dest, data in tables.items():
        dest.parent.mkdir(exist_ok=True)
        with dest.open("xb") as file:
            file.write(data)
        if dest.read_bytes() != data:
            raise OSError(f"{dest.name} 写入校验失败。")
    if previous == raw:
        print("已补齐排序表。下次启动生效。")
        return
    if previous is not None:
        backup = BASE / "state" / "settings-before-profile.json"
        backup.parent.mkdir(exist_ok=True)
        backup.write_bytes(previous)
    temp = BASE / f"settings.{os.getpid()}.tmp"
    with temp.open("xb") as f:
        f.write(raw)
    temp.replace(settings)
    print("已更新。请重新启动服务。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=["start", "benchmark-stock", "tested", "daily"])
    parser.add_argument("--check", action="store_true", help="inspect preset, engines and any required rankings without saving")
    args = parser.parse_args()
    try:
        select(args.name, check=args.check)
    except (OSError, ValueError, EOFError) as error:
        raise SystemExit(str(error)) from None

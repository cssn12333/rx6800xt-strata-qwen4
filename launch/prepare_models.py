"""Offline UD-IQ4_XS preparation for the pinned Strata Windows bundle."""
import argparse
import hashlib
import json
import math
import msvcrt
import os
from pathlib import Path
import shutil
import subprocess
import sys

BASE = Path(__file__).resolve().parent
CTL = BASE / "control"
PYTHON = CTL / "python/python.exe"
MODELS = BASE / "models"
V3 = BASE / "models-heretic-v3"
QUANT = "UD-IQ4_XS"
HERETIC = ("Qwen4-35B-A3B-Uncensored-Heretic-v3-UD-IQ4_XS-00001-of-00002.gguf",
           20516282464, "40c7bdd2fd62becb73f69e1a2b921892047deff976376091ceba6419f8064e01")
NOTICE_SHA = "ff356a1e85364e59ec5228c02cd6a082934e5016bfc8d02ea65981ae64b3f09f"


def require(condition, reason):
    if not condition:
        raise SystemExit(reason)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def verify(folder, spec):
    name, size, expected = spec
    path = folder / name
    require(path.is_file() and path.stat().st_size == size, f"缺失或长度不符：{path}")
    print("正在校验", name, flush=True)
    require(sha(path) == expected, f"SHA-256 不符：{name}")
    return path


def tool(name, *args):
    subprocess.run([str(PYTHON), "-B", "-X", "utf8", "-u", "tools/" + name + ".py", *args],
                   cwd=CTL, check=True)


def room(folder, n):
    require(shutil.disk_usage(folder).free >= n, f"需要至少 {n / 1e9:.1f} GB 可用空间")


def check_heretic(source, stage):
    """Verify each modified tensor against the source GGUF and the original trunk."""
    from _paths import gguf_lib
    lib = gguf_lib()
    old = MODELS / QUANT
    names = {s.strip() for s in (V3 / "NOTICE.txt").read_text("utf-8").splitlines()
             if s.startswith("blk.")}
    require(len(names) == 44, "NOTICE.txt 中的变更清单不符")
    for item in (old / "pack/tokenizer").iterdir():
        if item.is_file():
            require(sha(item) == sha(stage / "pack/tokenizer" / item.name), "分词器不符")

    def offsets(path):
        reader = lib.GGUFReader(str(path))
        return {t.name: (int(t.data_offset), int(t.n_bytes), int(t.tensor_type),
                         tuple(map(int, t.shape))) for t in reader.tensors}

    before = old / "trunk40.gguf"
    after = stage / "trunk40.gguf"
    layout = offsets(after)
    src = offsets(source)
    require(layout == offsets(before) and names <= layout.keys() and names <= src.keys(),
            "两版张量布局不兼容")
    index = {row[0]: row[1:5] for line in (stage / "pack/index.txt").read_text().splitlines()
             if (row := line.split())}
    with before.open("rb") as a, after.open("rb") as b, source.open("rb") as c:
        for name in sorted(names):
            off, length, *_ = layout[name]
            require(layout[name][1:] == src[name][1:] and index.get(name) == ["0"] * 4,
                    f"来源或索引不符：{name}")
            a.seek(off)
            b.seek(off)
            c.seek(src[name][0])
            data = b.read(length)
            require(len(data) == length and data == c.read(length) and data != a.read(length),
                    f"张量核对失败：{name}")
    files = {(Path(QUANT) / path.relative_to(stage)).as_posix():
             {"size": path.stat().st_size, "sha256": sha(path)}
             for path in stage.rglob("*") if path.is_file()}
    return {"src": HERETIC[2], "tensors": len(layout), "changes_checked": len(names), "files": files}


def prepare_weights(alternate):
    from strata_control import qwen4_family as q
    files = q.gguf_files(QUANT)
    folder = V3 if alternate else MODELS
    spec = HERETIC if alternate else files["shard1"]
    dest = folder / QUANT
    stage = folder / (QUANT + ".building")
    require(not dest.exists() and not stage.exists(), f"已有成品或临时目录，请先核对：{folder}")
    if alternate:
        require((MODELS / QUANT / "done").read_text("ascii").strip() == files["shard1"][2],
                "请先准备原版")
        require(sha(V3 / "NOTICE.txt") == NOTICE_SHA, "Heretic v3 清单校验失败")
        require(not (V3 / "prepared.json").exists(), "已有 prepared.json，请先核对")
    verify(MODELS, files["shard2"])
    source = verify(folder, spec)
    room(folder, 21_000_000_000)
    stage.mkdir()
    trunk = stage / "trunk40.gguf"
    tool("qwen4_split_gguf", "--gguf", source, "--out", trunk)
    tool("iq_pack", "--gguf", trunk, "--out", stage / "pack", "--compat-bf16")
    q.write_uniform_profile(stage / q.GGUF_PROFILE_FILE, backend="hip")
    require(trunk.stat().st_size == 19922402432, "主干长度不符")
    for item in ("pack/tokenizer/vocab.json", "pack/native_experts.txt", "pack/index.txt",
                 "pack/dense.bin", q.GGUF_PROFILE_FILE):
        require((stage / item).stat().st_size > 0, f"转换不完整：{item}")
    if alternate:
        report = check_heretic(source, stage)
        with (V3 / "prepared.json").open("x", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
    (stage / "done").write_text(spec[2], "ascii")
    stage.rename(dest)


def verify_mtp(source):
    from mtp_fetch import SHA256_QWEN4
    rows = json.loads((source / "mtp-manifest.json").read_text("utf-8"))
    require(len(rows) == 31 and {r["name"] for r in rows} == set(SHA256_QWEN4),
            "需要此版本 Qwen4 的完整 MTP 清单")
    for row in rows:
        name = row["name"]
        path = Path("tensors") / (name + ".bin")
        require(Path(row["file"]) == path and row["dtype"] == "BF16" and
                math.prod(row["shape"]) * 2 == row["bytes"] and
                row["sha256"] == SHA256_QWEN4[name], f"MTP 清单项不匹配：{name}")
        verify(source, (path, row["bytes"], SHA256_QWEN4[name]))


def prepare_mtp():
    from strata_control import drafter_source, prepared_files, qwen4_family as q
    source = MODELS / "mtp-bf16"
    packed = source / "mtp-q8_0.gguf"
    stage, dest = MODELS / "mtp-rt.building", MODELS / "mtp-rt"
    require(not dest.exists() and not stage.exists() and not packed.exists(),
            "已有 MTP 成品或临时文件，请先核对")
    verify_mtp(source)
    room(MODELS, 2_100_000_000)
    tool("mtp_pack", "--src", source, "--experts", "q8_0", "--out", packed)
    tool("mtp_rt", "--gguf", packed, "--out", stage)
    shutil.copyfile(CTL / "data/draft_vocab.bin", stage / "draft_vocab.bin")
    for name, size in [("experts.bin", 855638016), ("dense.bin", 69106688),
                       ("draft_vocab.bin", 425196)]:
        require((stage / name).stat().st_size == size, f"MTP 长度不符：{name}")
    prepared_files.stamp(stage, "mtp_rt")
    drafter_source.stamp(stage, "qwen4-bf16:" + q.HF_REVISION)
    stage.rename(dest)


def main():
    parser = argparse.ArgumentParser(description="使用 Strata Control 离线准备 Qwen4 GGUF")
    parser.add_argument("task", choices=["original", "mtp", "heretic", "vision"])
    args = parser.parse_args()
    require(PYTHON.is_file() and Path(sys.executable).samefile(PYTHON),
            "请使用 launch/control/python/python.exe 执行")
    version = json.loads((CTL / "BUNDLE.json").read_text("utf-8"))["version"]
    require(version == "0.1.80", "请按 SETUP.md 使用对应版本的 Control")
    state = BASE / "state"
    state.mkdir(exist_ok=True)
    os.environ.update(STRATA_HOME=str(state), STRATA_DATA_DIR=str(state))
    sys.path[:0] = [str(CTL), str(CTL / "tools")]
    with (state / "launcher.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise SystemExit("服务或转换工具正在运行，请先停止并释放内存。") from None
        if args.task == "mtp":
            prepare_mtp()
        elif args.task == "vision":
            from strata_control import qwen4_family as q
            verify(MODELS, q.gguf_files(QUANT)["mmproj"])
        else:
            prepare_weights(args.task == "heretic")
    print("完成", args.task)


if __name__ == "__main__":
    main()

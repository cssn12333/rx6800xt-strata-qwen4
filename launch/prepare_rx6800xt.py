"""Optional one-card experiment for the exact Strata HIP RDNA2 0.1.79 build.

Run with no options to check the reproduction in memory. --write creates a new
copy only. The stock executable, DLLs, kernels and runtime settings stay intact.
See docs/PATCH.md and upstream Strata PR 9544.
"""
import argparse
import hashlib
import struct
from pathlib import Path

from tuning256 import STOCK_SHA, TRIAL_SHA

BASE = Path(__file__).resolve().parent
SOURCE = BASE / "engine" / "strata.exe"
TARGET = BASE / "engine-rx6800xt" / "strata.exe"


def reproduce(original: bytes) -> bytes:
    if hashlib.sha256(original).hexdigest() != STOCK_SHA:
        raise ValueError("Unsupported build. No output written. See docs/PATCH.md.")
    result = bytearray(original)
    # One existing RDNA2 device record, identified in the build above.
    # Keep all matching predicates. Substitute only the card-specific constants.
    arch = 0x9B3120
    if result[arch:arch + 8] != b"gfx1030\0" or result[0x9AC3A0:0x9AC3A8] != b"6700 XT\0":
        raise ValueError("Unexpected RDNA2 identifier table")
    # Reference the existing gfx1030 string, preserving the other architecture entries.
    displacement = (arch + 0x1800) - (0x1451F1 + 0xC00)
    struct.pack_into("<i", result, 0x1451ED, displacement)
    result[0x1452D6] = 36  # HIP reporting in WGPs
    result[0x1452DB] = 72  # HIP reporting in CUs
    struct.pack_into("<q", result, 0x1452E4, -(14 << 30))  # original span is 4 GiB
    struct.pack_into("<H", result, 0x145353, 0x73BF)
    result[0x9AC3A0:0x9AC3A8] = b"6800 XT\0"
    if hashlib.sha256(result).hexdigest() != TRIAL_SHA:
        raise ValueError("Unexpected output hash. Nothing written.")
    return bytes(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="create the optional copy; never overwrite")
    args = parser.parse_args()
    data = reproduce(SOURCE.read_bytes())
    print("Verified stock and RX 6800 XT copy hashes:", STOCK_SHA, TRIAL_SHA, sep="\n")
    if args.write:
        TARGET.parent.mkdir(exist_ok=True)
        with TARGET.open("xb") as handle:
            handle.write(data)
        if hashlib.sha256(TARGET.read_bytes()).hexdigest() != TRIAL_SHA:
            raise OSError("Copy failed verification. Do not use it.")
        print("Created", TARGET.name, "in", TARGET.parent.name, "(not enabled)")
    else:
        print("Dry run only. See docs/PATCH.md before choosing --write.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from None

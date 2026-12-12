"""Deterministically partition pytest test files across CI shards.

Used by `.github/workflows/ci.yml` to run the full pytest suite in parallel across
isolated runner jobs (each with its own MySQL container) without dropping or
duplicating any test file.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEST_ROOTS = (ROOT / "tests", ROOT / "scripts" / "tests")


def discover_test_files(root: Path = ROOT) -> list[str]:
    """Return sorted repo-relative POSIX paths for all pytest test files."""
    files: list[str] = []
    for base in (root / "tests", root / "scripts" / "tests"):
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("test_*.py")):
            if "__pycache__" in path.parts:
                continue
            files.append(path.relative_to(root).as_posix())
    return sorted(set(files))


def partition_files(files: list[str], total: int, root: Path = ROOT) -> list[list[str]]:
    """Greedily balance test files across `total` shards by file size (LPT heuristic).

    Deterministic: ties break by repo-relative path so every shard computes the exact
    same assignment independently without coordination.
    """
    if total < 1:
        raise ValueError("total must be >= 1")
    shards: list[list[str]] = [[] for _ in range(total)]
    weights = [0] * total

    weighted = sorted(
        files,
        key=lambda rel: (-((root / rel).stat().st_size if (root / rel).is_file() else 0), rel),
    )
    for rel in weighted:
        target = min(range(total), key=lambda idx: (weights[idx], idx))
        shards[target].append(rel)
        size = (root / rel).stat().st_size if (root / rel).is_file() else 1
        weights[target] += size

    return [sorted(bucket) for bucket in shards]


def select_shard(shard: int, total: int, root: Path = ROOT) -> list[str]:
    if not 1 <= shard <= total:
        raise ValueError(f"shard must be between 1 and {total}, got {shard}")
    files = discover_test_files(root)
    return partition_files(files, total, root)[shard - 1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print pytest test files for a CI shard")
    parser.add_argument("--shard", type=int, required=True, help="1-based shard index")
    parser.add_argument("--total", type=int, required=True, help="Total number of shards")
    args = parser.parse_args(argv)

    selected = select_shard(args.shard, args.total)
    if not selected:
        print(f"Shard {args.shard}/{args.total} has no test files.", file=sys.stderr)
        return 1
    for path in selected:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Verify deterministic pytest shard partitioning covers every test file exactly once."""

from __future__ import annotations

import unittest

from scripts.select_pytest_shard import discover_test_files, partition_files, select_shard


class SelectPytestShardTest(unittest.TestCase):
    def test_three_shards_cover_all_files_without_overlap_or_omission(self) -> None:
        all_files = discover_test_files()
        self.assertGreater(len(all_files), 10)
        self.assertIn("tests/test_migrations.py", all_files)
        self.assertIn("scripts/tests/test_design_tokens.py", all_files)

        shards = [select_shard(idx, 3) for idx in (1, 2, 3)]
        for bucket in shards:
            self.assertTrue(bucket, "every shard must be non-empty")

        flattened = [item for bucket in shards for item in bucket]
        self.assertEqual(len(flattened), len(set(flattened)), "shards must not overlap")
        self.assertEqual(sorted(flattened), all_files, "union of shards must equal all test files")

    def test_partition_is_deterministic(self) -> None:
        all_files = discover_test_files()
        first = partition_files(all_files, 3)
        second = partition_files(all_files, 3)
        self.assertEqual(first, second)

    def test_invalid_shard_bounds_raise(self) -> None:
        with self.assertRaises(ValueError):
            select_shard(0, 3)
        with self.assertRaises(ValueError):
            select_shard(4, 3)


if __name__ == "__main__":
    unittest.main()

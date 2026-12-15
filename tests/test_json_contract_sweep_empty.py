"""Sweep of every leaf command against an empty store.

The sweep itself lives in `json_contract_support.ContractSweepBase`; this module exists so a CI
shard can run the three store states at once (ADR-0108).
"""

from __future__ import annotations

import unittest

from json_contract_support import ContractSweepBase


class ContractSweepEmptyTest(ContractSweepBase):
    def test_sweep_against_an_empty_store(self):
        """Nothing installed, nothing bound -- the state most commands hit first."""
        self._sweep("empty-store", self._fresh_dir)


if __name__ == "__main__":
    unittest.main()

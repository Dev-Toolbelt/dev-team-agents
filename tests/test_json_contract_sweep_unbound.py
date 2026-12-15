"""Sweep against an installed but unbound store.

The sweep itself lives in `json_contract_support.ContractSweepBase`; this module exists so a CI
shard can run the three store states at once (ADR-0108).
"""

from __future__ import annotations

import unittest

from json_contract_support import ContractSweepBase


class ContractSweepUnboundTest(ContractSweepBase):
    def test_sweep_against_an_installed_but_unbound_store(self):
        """A version is active, but the working directory is not a bound project."""
        self.install_version("3.0.0", activate=True)
        self._sweep("installed-unbound", self._fresh_dir)


if __name__ == "__main__":
    unittest.main()

"""Sweep inside an installed and bound project.

The sweep itself lives in `json_contract_support.ContractSweepBase`; this module exists so a CI
shard can run the three store states at once (ADR-0108).
"""

from __future__ import annotations

import unittest

from json_contract_support import ContractSweepBase


class ContractSweepBoundTest(ContractSweepBase):
    def test_sweep_against_an_installed_and_bound_project(self):
        """A version is active and the command runs inside an actual bound project.

        Each command gets its OWN freshly bound project (via `_fresh_bound_project`)
        rather than one shared across the state: `unbind`, reached early in
        discovery order, would otherwise remove the binding out from under every
        command that runs after it in the same sweep.
        """
        self.install_version("3.0.0", activate=True)
        self._sweep("installed-bound", self._fresh_bound_project)


if __name__ == "__main__":
    unittest.main()

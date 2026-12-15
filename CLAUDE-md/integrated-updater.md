# Integrated Updater

> Companion to [`CLAUDE.md`](../CLAUDE.md) § Versioning. The text below is moved verbatim from the root file; `CLAUDE.md` keeps the rule summary and the links here.

The desktop app's integrated updater coordinates independent App, CLI, and core identities. Its
machine-local `automaticUpdates` opt-in is separate from project `auto_update`; signed release
manifests and build-injected trust keys are required, and unsigned/source builds fail closed. See
[`docs/development/integrated-updater-contract.md`](../docs/development/integrated-updater-contract.md)
for the state, IPC, ordering, and release-channel contract. The updater UI uses the existing App
brand assets and semantic theme tokens through `app/src/components/AppDialog.tsx`, the reusable
modal for new dialogs and gradual migrations inside the main App. Background trust-only
restrictions stay quiet; explicit checks show localized guidance and collapsed diagnostics without
an ineffective retry. Dismissing the modal does not cancel the main-owned update attempt.

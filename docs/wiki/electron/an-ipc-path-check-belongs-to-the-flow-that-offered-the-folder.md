# An IPC path check belongs to the flow that offered the folder

**Origin:** Workflow intake screen called `detectProject` for a folder picked in the workflow's own picker | 2026-11-29
**Tags:** electron, IPC, detectProject, workflowDetect, chooseProjectDirectory, offered folder, workflow flow, bind flow, security.ts

> An IPC operation that checks "a folder this flow offered" cannot be reused from another flow: add an operation to the flow that owns the folder.

---

## What it is

The main process accepts a folder path only when its own flow handed that path out. The renderer never holds a path it was not given. Each flow keeps its own set of offered folders, so a check in one flow does not see the folders of another.

## How it works

1. The bind flow hands out a folder through `chooseProjectDirectory`. `detectProject` and `startProject` in `app/src/main/ipc.ts` accept only folders in that flow's set.
2. The workflow flow has its own folder picker, which records folders in `app/src/main/workflowIpc.ts`.
3. The intake screen called `detectProject` with a folder from the workflow picker. The bind flow's set does not contain it, so the call was refused with "this app never offered that directory; call chooseProjectDirectory first".
4. The fix is a `workflowDetect` operation in `workflowIpc.ts` that checks the workflow flow's own offered folders. It reports the same detection data (`DetectReport`).

## Gotchas

- Renderer tests did not catch this. The fake bridge answers any path, so every test passed while the real app refused the call. Test the main-process check, or the real IPC wiring, not only the renderer.
- Do not widen the bind flow's set to include workflow folders. That gives one flow's folders to another flow's operations.
- Look up the flow's own operation by name before calling a shared one (`CHANNELS.workflowDetect`, not `CHANNELS.detectProject`).

## References

- `app/src/main/ipc.ts` (`detectProject`, "never offered that directory")
- `app/src/main/workflowIpc.ts` (`workflowDetect`)
- `app/src/main/security.ts` (`trustedHandler`, see [ipc-channels-need-the-trusted-sender-check](ipc-channels-need-the-trusted-sender-check.md))

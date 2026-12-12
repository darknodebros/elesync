# Project Brain

Open **Projects → Project briefing** for the current project view on the desktop or PWA. **Project health** checks that view for missing instructions, overdue SOP and job reviews, possible memory conflicts, pending approvals, and stale or unfinished handoffs. It checks up to 250 recent fact memories and 25 recent visible active checkpoints. Lookup failure counts cover recent calls in the current connection and do not include search text.

Use **Refresh briefing** to apply current changes. The dashboard puts active handoffs, proposals and open tasks first. Expand **Revisions and access** for revision IDs. Open a finding in **Project health** to inspect the associated handoff, proposal or definition.

## Connecting an MCP client

| Operation | Purpose |
| --- | --- |
| `project_bootstrap` | Read the authorized project briefing and its context revision. |
| `context_delta` | Start without a cursor and retain the returned snapshot and cursor. Apply upserts, removals, ordering, and omission counts on later calls. If the response says `reset`, replace the snapshot. A removed row left the visible briefing, which can happen when permissions, record status, or the briefing window changes. |
| `context_health` | Read the same project health checks under the client's permissions. |
| `decision_propose` | Submit a decision with rationale and evidence for a dashboard admin. |
| `handoff_create` / `handoff_resume` | Save and resume progress. Pass the current `context_revision` to catch concurrent edits and a unique request ID for safe retries. |
| `project_definition_propose` / `project_definition` | Submit or read a structured operating procedure or recurring job. |
| `job_run_propose` | Record a run against a specific approved job and send its outcome to the named dashboard reviewer. |

The briefing delta covers the bounded briefing projection. Use project search and `project_definition` for full records. Cursors stay in memory for up to 15 minutes and apply to one project view and authenticated reader. They can expire earlier if the cache fills. Keep one cursor per server connection and project.

### Claude Desktop on Windows

Open the project in **Projects → AI Access**, select **Claude Desktop**, set its
permissions and click **Save access**. Choose **Generate project connection**.
Quit Claude Desktop completely and run the generated command in PowerShell.
Keep the vault, project ID and server name together. Restart Claude and use
the named `elesync-project-…` connection to call `list_projects`, then
`project_bootstrap`. A separate `elesync` entry can have broader access.

If the command starts with bare `ele`, PowerShell can select an older copy.
For the default Windows installation verify the version with
`& "$env:LOCALAPPDATA\Programs\EleSync\command\ele.exe" --version`.
Replace only the initial `ele` with `& "$env:LOCALAPPDATA\Programs\EleSync\command\ele.exe"`
and run the rest of the generated command unchanged. If the project is
missing, verify that the command came from the dashboard showing the intended
project before retrying. Keep the existing vault and both hidden markers intact.

## Approving a procedure or job

An SOP needs an owner, numbered steps, checks, and a review date. A recurring job also needs a cadence, trigger, tools, and the sign-off reviewer's dashboard admin username. An AI client with project read and write access can propose either. A signed-in dashboard admin can inspect the complete definition and approve or reject it. To change an approved record, propose a replacement with its current approved record ID. The previous record remains in history.

A readable job definition gives the operator a checklist. EleSync does not schedule or execute the job. Use `job_run_propose` to attach the outcome and evidence to the current approved job. Approval checks that the named reviewer is an active dashboard admin. Only that account can sign off the run. Use one run ID per outcome and job definition. An identical retry returns the original record. Submit corrections under a new ID, even after rejection. If the named account loses admin rights, restore the intended access or propose a replacement job with an eligible reviewer. A pending run against a replaced job cannot be approved.

## Upgrading a shared vault

The first format 3 candidate is 1.24.93. Stop all clients, back up the whole folder and upgrade every writer before opening a vault with this build. Opening a format 1 or 2 manifest with review or checkpoint data upgrades it automatically. Other vaults stay compatible until the first managed proposal, checkpoint or import. The project manifest then uses format 3, including in portable backups. Restore with a compatible build. To roll back, restore a separate pre-upgrade copy. Metadata already discarded by an older build cannot be inferred.

Keep **both** hidden files `.project-write.json` and `.project-write.enc` with the vault, including through sync and encryption changes. These permanent version markers contain no project data. Versions 1.24.91 and 1.24.92 check those paths before writing and may report a recovery error or show incomplete data. Close the old process and upgrade it. Removing a marker can let an old writer overwrite the manifest. See [vault recovery](vault-recovery.md) for interrupted saves.

This protection depends on the older writer checking the journal under the shared vault lock. It does not cover tools that bypass the store, older software without that check, or independent folder copies racing through a sync service. It does not prevent someone with filesystem access from modifying the vault.

### Verify a recovery on a separate copy

Keep the stopped pre-upgrade folder untouched. Restore a portable backup with `ele --vault NEW_EMPTY_FOLDER restore BACKUP.eleb` using the compatible CLI. Check project status, linked evidence, approvals, task state and handoff history. An encrypted archive protects the file in transit. A fresh restore target is plaintext unless you provide an already encrypted vault. Restore only on protected storage. Dashboard accounts and OAuth sessions are separate from portable project data.

An intact backup can repair missing review and checkpoint fields on matching records. If a local placeholder has been edited, restore to a fresh folder and reconcile the difference before switching. Project restoration can fail after memory import. For rollback, stop every writer, duplicate the untouched pre-upgrade folder into another location and open that duplicate with the old version. Verify its contents before resuming. Keep the upgraded folder separately for any work done after the backup.

## Resuming work

Use the writer's own `context_revision` for `handoff_create.base_revision`. The separate briefing revision includes checkpoint listings, so saving a checkpoint changes that revision. Retry with the same request ID and content. In another authorized client, discover the checkpoint in the briefing and call `handoff_resume`. Compare its stale flag before acting. A broader reader checks the original view. A reader missing the original scope, conversation access or evidence cannot resume it. A checkpoint is retained as history within its project.

In the dashboard, open **Resume checkpoint → Continue in a connected assistant** for a prompt containing project and checkpoint IDs. The other assistant must have its own access. Review the saved work and any changes. When no further follow-up is needed, a signed-in dashboard admin can confirm **Mark handled**. This records the reviewer and time in project activity. It leaves tasks unchanged and removes the reminder from the active briefing and health checks. There is no undo. Save a new checkpoint if work reopens.

Use **Knowledge → Resume checkpoint** or call `handoff_resume` with the original ID to inspect retained history. A non-null `handled` object records `by` and `at`. A delta removal can mean that the reminder was handled. It does not imply deletion.

## Local pilot — release readiness

1. Create a test project and describe its purpose as qualifying a local release candidate.
2. Propose an SOP for reviewing a candidate. Assign a release operator, set a review date, and record how to read the test results, verify the project briefing, and inspect open blockers.
3. Propose a job named **Release readiness check**. Set its cadence to each release candidate, use a completed build as the trigger, and enter the release reviewer's dashboard username for sign-off. The tools are the local EleSync dashboard and the test runner.
4. Sign in as a dashboard admin. Approve both definitions after checking the rationale, evidence, and checklist.
5. Produce the report in the test project. Record the test run and briefing revision, then submit the run with `job_run_propose` for the release reviewer. The report stays local.
6. Open the project in another MCP client and in the PWA. Check that the approved definitions, report decision, and evidence agree. Change an open task and use a saved cursor to confirm that the briefing update contains the change.

## Reproducing the checks

From the repository root with Python 3.11+ and the project dependencies installed, run the following in a disposable development environment. The qualification scripts create their own temporary vaults. The compatibility script runs trusted source from the two release tags, waits for a legacy process before or after upgrade, attempts a project write and checks the manifest bytes, snapshot and checkpoint after reopening. It removes only the synthetic plaintext index.

```sh
python -m unittest discover -s tests
for tag in v1.24.91 v1.24.92; do
    checkout=$(mktemp -d)
    git archive "$tag" elesync | tar -x -C "$checkout"
    python -m scripts.qualify_project_writers "$checkout" || exit 1
done
python -m scripts.qualify_remote_mcp
python -m pip install playwright
# If chromium is not on PATH, install the Playwright browser.
python -m playwright install chromium
python -m scripts.qualify_project_brain
```

Expect four passes per tag. Legacy recovery warnings are expected. The browser pilot uses a temporary loopback dashboard, two real MCP stdio sessions with synthetic provider grants, and headless Chromium at 1280 and 390 pixels. It checks human approvals and run sign-off, checkpoint retries, task completion, stale resume, deltas, revocation, project health, service worker control and offline API exclusion. The remote pilot uses local TLS with client certificates, synthetic OAuth grants, separate project sessions and live revocation. It never uses an external account. Native client applications, public reverse proxies, physical phones and home-screen installation still need separate qualification.

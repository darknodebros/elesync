# Project Brain

Open **Projects → Project briefing** for the current project view on the desktop or PWA. **Project health** checks that view for missing instructions, overdue SOP and job reviews, possible memory conflicts, pending approvals, and stale or unfinished handoffs. It checks up to 250 recent fact memories and 25 recent visible checkpoints. Lookup failure counts cover recent calls in the current connection and do not include search text.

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

## Approving a procedure or job

An SOP needs an owner, numbered steps, checks, and a review date. A recurring job also needs a cadence, trigger, tools, and the sign-off reviewer's dashboard admin username. An AI client with project read and write access can propose either. A signed-in dashboard admin can inspect the complete definition and approve or reject it. To change an approved record, propose a replacement with its current approved record ID. The previous record remains in history.

A readable job definition gives the operator a checklist. EleSync does not schedule or execute the job. Use `job_run_propose` to attach the outcome and evidence to the current approved job. Only its named dashboard admin can sign off the run. Keep using this build on a vault with governed records, since older releases can drop review metadata when they rewrite the project manifest.

## Local pilot — release readiness

1. Create a test project and describe its purpose as qualifying a local release candidate.
2. Propose an SOP for reviewing a candidate. Assign a release operator, set a review date, and record how to read the test results, verify the project briefing, and inspect open blockers.
3. Propose a job named **Release readiness check**. Set its cadence to each release candidate, use a completed build as the trigger, and enter the release reviewer's dashboard username for sign-off. The tools are the local EleSync dashboard and the test runner.
4. Sign in as a dashboard admin. Approve both definitions after checking the rationale, evidence, and checklist.
5. Produce the report in the test project. Record the test run and briefing revision, then submit the run with `job_run_propose` for the release reviewer. The report stays local.
6. Open the project in another MCP client and in the PWA. Check that the approved definitions, report decision, and evidence agree. Change an open task and use a saved cursor to confirm that the briefing update contains the change.

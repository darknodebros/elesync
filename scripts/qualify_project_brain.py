"""Loopback-only release readiness pilot. Requires Playwright and Chromium."""

import asyncio
import json
import shutil
import sys
import tempfile
import threading
from contextlib import asynccontextmanager, contextmanager
from http.server import ThreadingHTTPServer

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from playwright.async_api import async_playwright, expect

from elesync import web, web_auth
from elesync.store import MemoryStore


@asynccontextmanager
async def client(vault, project, provider):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "elesync.mcp_server"],
        env={
            "ELESYNC_DIR": vault,
            "ELESYNC_PROJECT_ID": project,
            "ELESYNC_PROJECT_PROVIDER": provider,
        },
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()

        async def call(tool, *, denied=False, **kwargs):
            result = await session.call_tool(tool, {"project_id": project, **kwargs})
            if denied:
                assert result.isError, result.content
                return
            assert not result.isError, result.content
            return json.loads(result.content[0].text)

        yield call


@contextmanager
def dashboard(store):
    auth = web.web_auth_dir(store.vault_dir)
    web._state.store = store
    web._state.vault_dir = str(store.vault_dir)
    web._state.user_mgr = web_auth.UserManager(auth)
    web._state.user_mgr.add_user("reviewer", "pilot-test-only", role="admin")
    web._state.session_mgr = web_auth.SessionManager(auth, require_existing_user=True)
    with ThreadingHTTPServer(("127.0.0.1", 0), web._Handler) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


async def briefing(browser, url, project, width):
    page = await browser.new_page(viewport={"width": width, "height": 820}, is_mobile=width < 500)
    page.set_default_timeout(6000)
    await page.goto(url)
    await page.fill("#username", "reviewer")
    await page.fill("#password", "pilot-test-only")
    await page.click("#submit-btn")
    await page.click("#nav-projects")
    await page.click(f'[data-project="{project}"]')
    await page.get_by_role("button", name="Project briefing", exact=True).click()
    await expect(page.locator("#project-briefing-title")).to_be_visible()
    await page.wait_for_function("navigator.serviceWorker.controller !== null")
    return page


async def approve(page, record):
    await page.click(f'[data-review-proposal="{record}"]')
    await expect(page.locator("#decision-review-title").locator("..")).to_contain_text("Report A")
    await page.click('[data-decision-action="approve"]')
    await expect(page.locator("#decision-review-title")).to_have_count(0)
    await expect(page.get_by_role("dialog", name="Project briefing")).to_contain_text(
        "Approved by reviewer"
    )


async def pilot(store, url, browser):
    project = store.create_project("Release readiness", "Synthetic candidate")["id"]
    task = store.save_project_document(project, "Check mobile", "Inspect report", "task")["id"]
    for provider in ("claude", "chatgpt"):
        store.set_project_access(project, provider, can_write=provider == "claude")
    vault = str(store.vault_dir)
    async with (
        client(vault, project, "claude") as writer,
        client(vault, project, "chatgpt") as reader,
    ):
        definition = dict(
            owner="Operator",
            steps=["Inspect candidate"],
            checks=["Verify report"],
            review_by="2031-02-01",
        )
        for kind in ("sop", "job"):
            if kind == "job":
                definition.update(
                    cadence="Per candidate",
                    trigger="Build complete",
                    tools=["Dashboard"],
                    signoff_by="reviewer",
                )
            record = await writer(
                "project_definition_propose",
                kind=kind,
                key=kind,
                title="Readiness " + kind,
                rationale="Inspect results",
                evidence="Report A",
                definition=definition,
            )
            if kind == "sop":
                desktop = await briefing(browser, url, project, 1280)
            else:
                await (
                    desktop.get_by_role("dialog", name="Project briefing")
                    .get_by_text("Close")
                    .click()
                )
                await desktop.get_by_role("button", name="Project briefing", exact=True).click()
            await approve(desktop, record["id"])
            await expect(desktop.locator(f'[data-review-proposal="{record["id"]}"]')).to_have_text(
                "View definition"
            )
        run = await writer(
            "job_run_propose",
            job_id=record["id"],
            run_id="rc1",
            summary="Checks passed",
            evidence="Report A",
        )
        mobile = await briefing(browser, url, project, 390)
        await approve(mobile, run["id"])
        await expect(mobile.locator(f'[data-review-proposal="{run["id"]}"]')).to_have_text(
            "View run"
        )
        baseline = await reader("context_delta")
        snapshot = baseline["snapshot"]
        assert snapshot["sections"]["decisions"]["items"][0]["reviewed_by"] == "reviewer"
        assert snapshot["sections"]["jobs"]["items"] and snapshot["sections"]["procedures"]["items"]
        args = dict(
            title="Review candidate",
            completed=["Read results"],
            remaining=["Check viewport"],
            blockers=[],
            evidence_ids=[run["id"]],
            task_id=task,
            request_id="retry",
            base_revision=snapshot["context_revision"],
        )
        await reader("handoff_create", denied=True, **args)
        checkpoint = await writer("handoff_create", **args)
        assert await writer("handoff_create", **args) == checkpoint
        resume = dict(checkpoint_id=checkpoint["id"])
        assert not (await reader("handoff_resume", **resume))["stale"]
        assert (await writer("context_delta", cursor=baseline["cursor"]))["reset"]
        await desktop.get_by_role("dialog", name="Project briefing").get_by_text("Close").click()
        await desktop.click('[data-project-tab="knowledge"]')
        await desktop.click(f'[data-complete-task="{task}"]')
        await expect(desktop.locator(f'[data-complete-task="{task}"]')).to_have_count(0)
        assert (await reader("handoff_resume", **resume))["stale"]
        delta = await reader("context_delta", cursor=baseline["cursor"])
        assert delta["sections"]["open_tasks"]["removed"] == [task]
        assert delta["sections"]["checkpoints"]["order"] == [checkpoint["id"]]
        await mobile.get_by_role("dialog", name="Project briefing").get_by_text("Close").click()
        await mobile.get_by_role("button", name="Project briefing", exact=True).click()
        briefing_dialog = mobile.get_by_role("dialog", name="Project briefing")
        await expect(briefing_dialog).to_contain_text(delta["context_revision"])
        assert await briefing_dialog.evaluate("el => el.scrollWidth <= el.clientWidth")
        await mobile.click("[data-resume-checkpoint]")
        await expect(mobile.locator("#checkpoint-title").locator("..")).to_contain_text(
            "context or evidence changed"
        )
        await mobile.locator("#checkpoint-title").locator("..").get_by_text("Close").click()
        await mobile.click("[data-project-health]")
        await expect(mobile.locator("#project-health-title")).to_be_visible()
        await mobile.locator("[data-health-checkpoint]").first.click()
        await mobile.get_by_text("Continue in a connected assistant").click()
        instructions = await mobile.get_by_label("Checkpoint instructions").input_value()
        assert checkpoint["id"] in instructions and project in instructions
        assert "Read results" not in instructions
        await mobile.check("[data-handle-checkpoint] input")
        await mobile.click("[data-handle-checkpoint] button")
        await expect(mobile.locator("#checkpoint-title")).to_have_count(0)
        await expect(mobile.locator("[data-resume-checkpoint]")).to_have_count(0)
        latest = await reader("context_delta", cursor=delta["cursor"])
        assert latest["sections"]["checkpoints"]["removed"] == [checkpoint["id"]]
        assert (await reader("handoff_resume", **resume))["handled"]["by"] == "reviewer"
        assert (await reader("context_health"))["status"] == "clear"
        await mobile.click("[data-refresh-briefing]")
        await expect(mobile.locator("#project-briefing-title")).to_be_visible()
        assert await mobile.evaluate("""async () => {
          const keys = await caches.keys();
          const urls = (await Promise.all(keys.map(async k => (await caches.open(k)).keys()))).flat();
          return urls.length > 0 && urls.every(r => !new URL(r.url).pathname.startsWith('/api/'));
        }""")
        store.revoke_project_access(project, "chatgpt")
        await reader("handoff_resume", denied=True, **resume)
        await reader("context_delta", denied=True, cursor=baseline["cursor"])
        await mobile.context.set_offline(True)
        assert await mobile.evaluate(
            """async path => {
          try { await fetch(path); return false; } catch { return true; }
        }""",
            f"/api/projects/{project}/bootstrap",
        )
        print("PASS stdio handoff, governance, delta, desktop, mobile, health and service worker")


async def main():
    with (
        tempfile.TemporaryDirectory() as vault,
        MemoryStore(vault) as store,
        dashboard(store) as url,
    ):
        async with async_playwright() as pw:
            async with await pw.chromium.launch(
                executable_path=shutil.which("chromium")
            ) as browser:
                await pilot(store, url, browser)


if __name__ == "__main__":
    asyncio.run(main())

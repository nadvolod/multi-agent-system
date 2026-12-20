"""Mission 2's timing scenarios, played in a recorded browser like a learner would.

    uv run --with playwright python game/scenarios.py <game-url> <out-dir> [scenario ...]

Each scenario starts from a fresh game at Mission 2 (setup() plays Mission 1
through the API; pass a callable that resets the game), follows the coach marks,
and varies one thing about timing: how long the learner looks away, when they
reload, whether they reject, stop the agent, or click at the last second. It
fails when no coach mark shows for STUCK seconds, or Mission 2 is not complete
in LIMIT seconds. Every run is recorded to <out-dir>/<scenario>.webm.
"""

import asyncio
import os
import sys
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

from playwright.async_api import Page, async_playwright

TODO2 = "APPROVAL_TIMEOUT: timedelta | None = timedelta(seconds=20)"
STUCK = 30
LIMIT = 240


async def tip(page: Page) -> str:
    t = page.locator("#coach-tip")
    return await t.inner_text() if await t.is_visible() else ""


async def click_ring(page: Page) -> None:
    box = await page.locator(".coach-ring").bounding_box()
    if box:
        await page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)


async def type_todo(page: Page, line: str) -> None:
    await page.evaluate(
        """(line) => {
            const l = file.end - 1, text = cm.getLine(l), indent = text.length - text.trimStart().length;
            cm.replaceRange(line, {line: l, ch: indent}, {line: l, ch: text.length});
        }""", line)


def seconds_left(page: Page) -> Awaitable[int | None]:
    return page.evaluate("() => (P() && P().deadline) ? secondsLeft(P()) : null")


# A hook sees each new coach tip first. It returns True when it handled the step itself.
Hook = Callable[[Page, str, dict], Awaitable[bool]]


async def idle_after_send(seconds: float) -> Hook:
    async def hook(page: Page, text: str, state: dict) -> bool:
        if text.startswith("Your agent is a Workflow") and not state.get("idled"):
            state["idled"] = True
            print(f"    looking away for {seconds:.0f} s")
            await page.wait_for_timeout(int(seconds * 1000))
            return True
        return False
    return hook


async def reload_mid_wait(page: Page, text: str, state: dict) -> bool:
    if text.startswith("On-call is asleep") and not state.get("reloaded"):
        state["reloaded"] = True
        await page.wait_for_timeout(5000)
        print("    reloading the page mid-wait")
        await page.reload()
        await page.wait_for_function("() => typeof S !== 'undefined' && S")
        return True
    return False


async def reject_manager(page: Page, text: str, state: dict) -> bool:
    if text.startswith("Escalated.") and not state.get("rejected"):
        state["rejected"] = True
        print("    rejecting as the manager")
        await page.click("#reject")
        return True
    return False


async def stop_mid_wait(page: Page, text: str, state: dict) -> bool:
    if text.startswith("On-call is asleep") and not state.get("stopped"):
        state["stopped"] = True
        print("    Stop Service for 30 s while on-call's Timer runs")
        await page.click("#svc-btn")
        await page.wait_for_timeout(30000)
        await page.click("#svc-btn")
        return True
    return False


async def last_second(page: Page, text: str, state: dict) -> bool:
    if text.startswith("Escalated.") and not state.get("raced"):
        state["raced"] = True
        while (left := await seconds_left(page)) is not None and left > 1:
            await page.wait_for_timeout(200)
        print(f"    approving with {left} s left")
        if await page.locator("#approve").is_visible():
            await page.click("#approve")
        return True
    return False


async def freeze_worker(page: Page, text: str, state: dict) -> bool:
    """The agent's process hangs but stays alive: the game must notice and replace it."""
    if text.startswith("On-call is asleep") and not state.get("frozen"):
        state["frozen"] = True
        await page.wait_for_timeout(3000)
        print("    freezing the agent's Worker (SIGSTOP)")
        proc = await asyncio.create_subprocess_shell(os.environ.get("FREEZE_CMD", "kill -STOP $(cat /tmp/hitl-worker.pid)"))
        await proc.wait()
        return True
    return False


async def scenarios() -> dict[str, list[Hook]]:
    return {
        "prompt": [],
        "look-away-25s": [await idle_after_send(25)],
        "look-away-50s": [await idle_after_send(50)],
        "reload-mid-wait": [reload_mid_wait],
        "reject-manager": [reject_manager],
        "stop-service-mid-wait": [stop_mid_wait],
        "approve-last-second": [last_second],
        "frozen-worker": [freeze_worker],
    }


async def play_mission_2(page: Page, hooks: list[Hook]) -> None:
    state: dict = {}
    started, last_seen, last = time.monotonic(), time.monotonic(), None
    while True:
        if time.monotonic() - started > LIMIT:
            raise RuntimeError(f"Mission 2 not complete after {LIMIT} s")
        done = await page.evaluate("() => S && S.done.includes(2)")
        if done:
            return
        if await page.locator("#overlay").is_visible() and await page.locator("#start").count():
            await page.click("#start")
        text = await tip(page)
        if not text:
            if time.monotonic() - last_seen > STUCK:
                raise RuntimeError(f"No coach mark for {STUCK} s")
            await page.wait_for_timeout(300)
            continue
        last_seen = time.monotonic()
        if text != last:
            print(f"  {text}")
            last = text
        handled = False
        for hook in hooks:
            if await hook(page, text, state):
                handled = True
                break
        if handled:
            last_seen = time.monotonic()
            continue
        if text.startswith(("Replace this line", "Not yet")):
            await type_todo(page, TODO2)
        elif text == "Deploy.":
            await page.click("#deploy")
            await page.wait_for_timeout(300)
            await page.wait_for_function("() => !acting && S && !S.busy", polling=100, timeout=60_000)
        elif text.startswith("On-call is asleep"):
            await page.wait_for_timeout(1000)
        else:
            await click_ring(page)
        await page.wait_for_timeout(700)


async def main() -> None:
    url, out = sys.argv[1], Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    reset = sys.argv[3]  # a shell command that leaves a fresh game at Mission 2, not deployed
    wanted = sys.argv[4:]
    all_ = await scenarios()
    results = {}
    for name, hooks in all_.items():
        if wanted and name not in wanted:
            continue
        proc = await asyncio.create_subprocess_shell(reset, stdout=asyncio.subprocess.DEVNULL,
                                                     stderr=asyncio.subprocess.DEVNULL)
        await proc.wait()
        print(f"== {name}")
        async with async_playwright() as p:
            # Locally the installed Chrome; in a sandbox (PW_CHANNEL=) Playwright's own Chromium.
            channel = os.environ.get("PW_CHANNEL", "chrome") or None
            browser = await p.chromium.launch(channel=channel)
            ctx = await browser.new_context(viewport={"width": 1440, "height": 800}, color_scheme="dark",
                                            record_video_dir=str(out / "tmp"), record_video_size={"width": 1440, "height": 800})
            page = await ctx.new_page()
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            await page.goto(url)
            await page.wait_for_function("() => typeof S !== 'undefined' && S && S.mission === 2")
            t0 = time.monotonic()
            try:
                await play_mission_2(page, hooks)
                results[name] = f"PASS in {time.monotonic() - t0:.0f} s"
                await page.wait_for_timeout(1500)
            except Exception as e:  # noqa: BLE001
                results[name] = f"FAIL: {e}"
                await page.screenshot(path=str(out / f"{name}-FAILED.png"))
                if diag := os.environ.get("DIAG_CMD"):  # what the game and Temporal saw, before the reset
                    proc = await asyncio.create_subprocess_shell(diag)
                    await proc.wait()
            if errors:
                results[name] += " | page errors: " + "; ".join(errors[:2])
            video = page.video
            await ctx.close()
            await browser.close()
            if video:
                Path(await video.path()).rename(out / f"{name}.webm")
        print(f"   {results[name]}")
    print("\n".join(f"{k:24} {v}" for k, v in results.items()))
    if any(not v.startswith("PASS") or "page errors" in v for v in results.values()):
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())

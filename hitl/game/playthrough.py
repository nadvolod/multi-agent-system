"""Play Human in the Loop through its page, following the coach marks, and screenshot each step.

    uv run --with playwright python game/playthrough.py http://127.0.0.1:8090 <out-dir> [--wrong-first] [--size 1280x600]

Needs a fresh game (Mission 1, nothing deployed) and drives the installed Google
Chrome at a MacBook size. It does what the coach mark says: clicks the ringed
target (in the page or inside the framed Temporal UI), types the TODO line when
told to fill it in, and pastes the Codec Server address. It fails if a coach
mark is missing for too long, so it doubles as the game's end-to-end test.
"""

import asyncio
import os
import time
import sys
from pathlib import Path

from playwright.async_api import Page, async_playwright, expect

SOLUTIONS = {
    1: "await workflow.wait_condition(lambda: self.decision is not None, timeout=APPROVAL_TIMEOUT)",
    2: "APPROVAL_TIMEOUT: timedelta | None = timedelta(seconds=20)",
    3: 'levels = ["on-call", "db-owner"] if change.blast_radius == "high" else ["on-call"]',
    4: 'choice = await self.ask(f"{change.summary} failed: {err.cause}", ["retry", "skip", "abort"])',
    5: "workflow.continue_as_new(IncidentInput(model=self.model, history=self.messages))",
    6: "return dataclasses.replace(temporalio.converter.default(), payload_codec=EncryptionCodec())",
}
WRONG = "self.decision = None"
STUCK = 90  # seconds without a coach mark (outside waits) before the run fails


async def type_todo(page: Page, line: str) -> None:
    """Replace the TODO block's last line, keeping its indentation, typing as a learner would."""
    box = await page.locator(".coach-ring").bounding_box()
    if box:  # right after a failed Deploy the ring may not be back yet
        await page.mouse.click(box["x"] + 40, box["y"] + box["height"] / 2)
    await page.evaluate(
        """() => {
            const cm = document.querySelector('.CodeMirror').CodeMirror;
            const end = file.end;  // the current Mission's TODO block (game.js)
            const text = cm.getLine(end - 1);
            const indent = text.length - text.trimStart().length;
            cm.setSelection({line: end - 1, ch: indent}, {line: end - 1, ch: text.length});
            cm.focus();
        }"""
    )
    await page.keyboard.type(line, delay=3)


async def mission(page: Page) -> int:
    return await page.evaluate("() => S.mission")


async def deploy_and_wait(page: Page) -> None:
    await page.click("#deploy")
    await page.wait_for_timeout(300)
    await page.wait_for_function("() => !acting && S && !S.busy", timeout=240_000, polling=100)


async def tip_text(page: Page) -> str:
    t = page.locator("#coach-tip")
    return await t.inner_text() if await t.is_visible() else "(no coach mark)"


async def use_hq(page: Page, out: Path, m: int) -> None:
    """What a stuck learner does: read the Hint, fail twice, then let HQ patch it."""
    await page.click("#hq")
    await page.wait_for_timeout(500)
    hint = await page.inner_text("#deploy-st")
    assert hint.strip(), "Hint showed nothing"
    print(f"  m{m}: HINT {hint}")
    await page.screenshot(path=str(out / f"m{m}-hint.png"))
    for wrong in (WRONG, WRONG + "  # still wrong"):
        await type_todo(page, wrong)
        await page.wait_for_timeout(500)
        await deploy_and_wait(page)
        assert not await page.evaluate("() => S.deployed"), f"wrong code deployed: {wrong}"
        print(f"  m{m}: wrong Deploy: {await page.inner_text('#deploy-st')}")
    await expect(page.locator("#patch")).to_be_visible(timeout=5_000)
    await page.screenshot(path=str(out / f"m{m}-patch-offered.png"))
    started = time.monotonic()
    await page.click("#patch")
    await page.wait_for_timeout(300)
    await page.wait_for_function("() => !acting && S && !S.busy", timeout=240_000, polling=100)
    assert await page.evaluate("() => S.deployed"), "Patch did not deploy: " + await page.inner_text("#deploy-st")
    code = await page.evaluate("() => cm.getValue()")
    assert SOLUTIONS[m].split("(")[0].strip() in code, "the editor does not show HQ's code"
    await page.wait_for_timeout(1200)
    await page.screenshot(path=str(out / f"m{m}-patched.png"))
    print(f"  m{m}: PATCH deployed in {time.monotonic() - started:.1f} s; coach: {await tip_text(page)}")


async def play(page: Page, out: Path, wrong_first: bool, until: int = 6, hq: bool = False) -> None:
    hq_done: set[int] = set()
    shots, idle, last_tip, tried_wrong = 0, 0.0, None, not wrong_first
    while True:
        if await page.locator("#overlay").is_visible():
            if await page.locator("#start").count():
                await page.screenshot(path=str(out / f"m{await mission(page)}-0-briefing.png"))
                await page.click("#start")
            await page.wait_for_timeout(500)
            idle = 0
            continue
        # A won Mission shows no pop-up: the lesson is in the chat and Next mission waits for a click.
        m = await mission(page)
        if await page.evaluate("() => S && S.done.includes(S.mission)"):
            await page.wait_for_timeout(800)
            await page.screenshot(path=str(out / f"m{m}-9-complete.png"))
            print(f"[ OK ] Mission {m} complete")
            if m >= until or m == 6:
                return
            await page.click("#next-bar")
            await page.wait_for_function(f"() => S && S.mission === {m + 1}", timeout=30_000)
            continue
        tip = page.locator("#coach-tip")
        if not await tip.is_visible():
            await page.wait_for_timeout(300)
            idle += 0.3
            if idle > STUCK:
                await page.screenshot(path=str(out / "STUCK.png"))
                raise RuntimeError("No coach mark for too long. See STUCK.png.")
            continue
        idle = 0
        text = await tip.inner_text()
        m = await mission(page)
        if text != last_tip:
            shots += 1
            await page.screenshot(path=str(out / f"m{m}-{shots:02d}.png"))
            print(f"  m{m}: {text}")
            last_tip = text
        if hq and m not in hq_done and text.startswith("Replace this line"):
            hq_done.add(m)
            await use_hq(page, out, m)
        elif text.startswith(("Replace this line", "Not yet")):
            await type_todo(page, SOLUTIONS[m] if tried_wrong else WRONG)
        elif text == "Deploy.":
            started = time.monotonic()
            await page.click("#deploy")
            await page.wait_for_timeout(300)
            await page.wait_for_function("() => !acting && S && !S.busy", timeout=240_000, polling=100)
            print(f"  m{m}: Deploy took {time.monotonic() - started:.1f} s")
            if not tried_wrong:
                tried_wrong = True
                await expect(page.locator("#deploy-st.bad")).to_be_visible(timeout=10_000)
                await page.screenshot(path=str(out / "m1-deploy-fails.png"))
                print("  m1: wrong code, Deploy fails as it should")
        elif text.startswith("On-call is asleep"):
            await page.wait_for_timeout(1000)
        elif text == "Paste the address.":
            url = await page.locator("#codec-url").input_value()
            await page.frame_locator("#temporal-ui").locator("dialog[open] textarea, [role=dialog] textarea").first.fill(url)
        else:
            box = await page.locator(".coach-ring").bounding_box()
            # A wide ring is an event row: its middle can be the timestamp's copy button, so click its chevron.
            x = box["x"] + 30 if box["width"] > 400 else box["x"] + box["width"] / 2
            await page.mouse.click(x, box["y"] + box["height"] / 2)
        await page.wait_for_timeout(900)


async def main() -> None:
    url, out = sys.argv[1], Path(sys.argv[2])
    wrong_first = "--wrong-first" in sys.argv
    until = int(sys.argv[sys.argv.index("--until") + 1]) if "--until" in sys.argv else 6
    w, h = map(int, sys.argv[sys.argv.index("--size") + 1].split("x")) if "--size" in sys.argv else (1440, 800)
    out.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        # Locally the installed Chrome; in a sandbox (PW_CHANNEL=) Playwright's own Chromium.
        browser = await p.chromium.launch(channel=os.environ.get("PW_CHANNEL", "chrome") or None)
        page = await browser.new_page(viewport={"width": w, "height": h}, color_scheme="dark")
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.goto(url)
        await page.wait_for_function("() => typeof S !== 'undefined' && S")
        try:
            await play(page, out, wrong_first, until, hq="--hq" in sys.argv)
        except Exception:
            await page.screenshot(path=str(out / "FAILED.png"))
            raise
        finally:
            await browser.close()
        if errors:
            raise RuntimeError("Page errors: " + "; ".join(errors[:3]))
    print("PASS: played all six Missions by following the coach marks")


if __name__ == "__main__":
    asyncio.run(main())

// Mission Control's page: one screen, driven by the game server's /api.
// Paths are relative so the page works behind a proxy (Codespaces, Instruqt).
//
// Each Mission is a list of steps. The coach shows the first step not done yet,
// with a ring on its target and a one-line instruction. Steps read facts the
// server keeps (S.flags, S.deployed, the agent's view), so a reload resumes.
//
// Who owns the Mission order depends on where the game runs (S.nav):
//  - "game" (Codespaces, any dev container): the page's Mission panel, above Production. A Mission completes
//    by itself when its last step is done; Next mission moves on, Hint and Solve for me help.
//  - otherwise Instruqt: each Mission is its own Instruqt page, whose setup script loads
//    the Mission (POST /api/mission) and whose Check and Solve for me move the learner on.
// The Lab's first Missions run a plain agent (S.kind "plain": agent.py as a bare process, no
// Temporal), then the same agent on Temporal ("durable"), then Human in the Loop ("hitl").
// A Mission is found by its key (S.key), so its number can change with the Lab around it.
// The learner writes code in VS Code (code-server, framed under /code); Deploy tests what
// is saved on disk.
"use strict";

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const store = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } },
                set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private window */ } } };

let S = null;              // the last /api/state
let busySince = 0;         // when the current Deploy (or other long action) started
let shownMission = null;
let acting = false;
let completing = false;
let copied = false;
let navigatedFor = null;   // the UI step the Temporal UI was last pointed at
let lastStepKey = null;    // the coach step the right-hand tab last followed
const sent = new Set();    // flags already posted
let hint = null;           // HQ's hint for this Mission, once asked for
let jumpArmed = [0, 0];    // a jump past unfinished Missions asks for a second click on the same number
let numsKey = "";          // the Mission boxes are redrawn only when they change
let solveArmed = 0;        // Solve for me asks for a second click within a few seconds

async function api(path, body) {
  const res = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (res.status === 409) return { ok: false, message: "Busy. One thing at a time." };
  return res.json();
}

function toast(text) {
  const t = $("toast"); t.textContent = text; t.hidden = false;
  clearTimeout(toast.h); toast.h = setTimeout(() => (t.hidden = true), 3200);
}

// --- the right half: VS Code or the Temporal UI ------------------------------------------
function showTab(which) {
  const code = which === "code";
  $("code").hidden = !code;
  $("temporal-ui").hidden = code;
  $("tab-code").setAttribute("aria-selected", String(code));
  $("tab-ui").setAttribute("aria-selected", String(!code));
}

// --- facts the steps read -------------------------------------------------------------
const has = (f) => !!S && S.flags.includes(f);
const inc = () => (S && S.incident) || null;
const P = () => (inc() || {}).pending || null;
// The manager's Timer fired too and nobody has asked again since: the agent dropped the change.
function dropped() {
  const m = (inc() || {}).messages || [];
  const i = m.findLastIndex((x) => (x.content || "").startsWith("No answer from the manager"));
  return i >= 0 && !m.slice(i + 1).some((x) => x.role === "user");
}
const Q = () => (inc() || {}).question || null;

// --- the Temporal UI (same origin) -------------------------------------------------------
const frame = () => $("temporal-ui");
function ui() { try { return frame().contentDocument; } catch { return null; } }
const uiStore = (k) => { try { return frame().contentWindow.localStorage.getItem(k); } catch { return null; } };
function visible(el) {
  if (!el) return false;
  const r = el.getBoundingClientRect();
  const shown = el.checkVisibility ? el.checkVisibility({ opacityProperty: true, visibilityProperty: true }) : true;
  return shown && r.width > 0 && r.height > 0;
}
function uiFind(selector, name) {
  const d = ui(); if (!d) return null;
  return [...d.querySelectorAll(selector)].find((el) => visible(el) && (!name || name.test(
    (el.getAttribute("aria-label") || el.textContent || "").trim()))) || null;
}
// An Event History row by event type. The list is newest first.
function uiRow(type, nth = 0, has = "") {
  const d = ui(); if (!d) return null;
  const rows = [...d.querySelectorAll("tr")].filter((tr) => tr.className.includes("cursor-pointer") && tr.textContent.includes(type) && tr.textContent.includes(has));
  return rows[nth] || null;
}
// The open detail of an event: its row text starts with the event ID and type. The UI
// opens a Timer or Activity as one group, so its detail can name the group's first event.
function uiOpened(type, contains) {
  const d = ui(); if (!d) return false;
  return [...d.querySelectorAll("tr")].some((tr) => !tr.className.includes("cursor-pointer")
    && new RegExp(`^\\s*\\d+\\s+${type}`).test(tr.textContent) && (!contains || tr.textContent.includes(contains)));
}
function codecItem() { return uiFind("[data-testid=mobile-data-encoder-status]") || uiFind("button", /^Configure Codec Server$/); }
function uiDialog() { return uiFind("dialog[open], [role=dialog]"); }
function pointUi(step) {
  const i = inc(); if (!i) return;
  const run = step.run ? step.run() : i.run_id;
  const path = step.list ? "ui/namespaces/default/workflows" : `ui/namespaces/default/workflows/${i.workflow_id}/${run}/history`;
  if (navigatedFor === step.key + run) return;
  navigatedFor = step.key + run;
  frame().src = path;
}

// --- steps ----------------------------------------------------------------------------------
// The code steps ring Deploy, which never moves. The TODO itself is marked inside VS Code
// by the lab's hitl-coach extension (an amber block with a label), which scrolls and edits
// with the code; a ring drawn over the editor from here couldn't keep up with it.
function failTip() {
  const m = (S.deploy_message || "").replace(/\s*In \w+\.py, TODO \w+:\s*/, " Fix: ");
  return m ? `Not yet. ${m}` : `Not yet. ${S.ask || `Fill in ${S.todo}.`}`;
}
const EDIT = () => ({ key: "edit", tab: "code", el: () => $("deploy"),
  tip: S.syntax ? `Python can't read line ${S.syntax.line} of ${S.file}: ${S.syntax.message.replace(/^\w+Error: /, "")}.`
    : S.deploy_message ? failTip()
    : `Fill the amber ${S.todo} block in ${S.file}. ${(S.ask || "").length < 110 ? S.ask || "" : "Its comment says what to write."} Save it: Ctrl+S, or \u2318S on a Mac. Then Deploy.`,
  done: () => S.deployed || S.ready });
const DEPLOY = () => ({ key: "deploy", tab: "code", el: () => $("deploy"), tip: "Saved. Deploy.", done: () => S.deployed });
const CHIP = (flag) => ({ key: "chip-" + flag, el: () => document.querySelector(".chip"), tip: "Send this.", done: () => has(flag) });
const OPEN = (flag, type, tip, opts = {}) => ({
  key: flag, ui: true, run: opts.run, el: () => uiRow(type, opts.nth || 0, opts.row), tip,
  done: () => has(flag), seen: () => uiOpened(opts.opens || type, opts.contains),
});
let lookedAt = 0;
function runningBadge() { return uiFind("span, div", /^running$/i); }
// Every Mission starts the agent's Workflow: show it running in the Temporal UI.
function uiPath() { try { return frame().contentWindow.location.pathname; } catch { return ""; } }
const SEE = () => ({
  key: "see", ui: true, list: true, tip: "Your agent is a Workflow. Open it.", ready: () => !!inc(),
  el: () => { const i = inc(), d = ui(); return i && d ? [...d.querySelectorAll("a")].find((a) => visible(a) && a.textContent.trim() === i.workflow_id) || null : null; },
  done: () => {
    const i = inc(); if (!i) return false;
    if (store.get("hitl-seen-" + i.workflow_id) || uiPath().includes(`/workflows/${i.workflow_id}/`)) { store.set("hitl-seen-" + i.workflow_id, "1"); return true; }
    return false;
  },
});
const CODEC = () => [
  { key: "copy", el: () => $("copy-codec"), tip: "Copy the Codec Server address.", done: () => copied || has("codec") || !!uiStore("endpoint") },
  // A narrow Temporal UI keeps Codec Server in the profile menu of its bottom bar.
  { key: "menu", el: () => uiFind("[data-testid=nav-profile-button]"), tip: "Open the profile menu.",
    done: () => has("codec") || !!uiDialog() || !!uiStore("endpoint") || !!codecItem() },
  { key: "cfg", el: codecItem, tip: "Open Codec Server settings.", done: () => has("codec") || !!uiDialog() || !!uiStore("endpoint") },
  { key: "local", el: () => { const r = ui() && ui().querySelector("#use-local-endpoint-radio"); return r && (r.closest("label") || r.parentElement); },
    tip: "Use your browser's setting.", done: () => has("codec") || !!uiStore("endpoint") || !!(ui() && ui().querySelector("#use-local-endpoint-radio:checked")) },
  { key: "paste", el: () => { const d = uiDialog(); return d && d.querySelector("textarea"); }, tip: "Paste the address.",
    done: () => has("codec") || !!uiStore("endpoint") || !!((uiDialog() || {}).querySelector?.("textarea") || {}).value },
  { key: "apply", el: () => { const d = uiDialog(); return d && [...d.querySelectorAll("button")].find((b) => /^Apply$/.test(b.textContent.trim())); },
    tip: "Apply.", done: () => has("codec") || !!uiStore("endpoint") },
];

// --- the plain agent's Missions ---------------------------------------------------------------
const BAD_DEPLOY = "A bad deploy broke payments-api, search and price-cache. Fix all three.";
const changing = () => !!S && Object.values(S.services).some(([s]) => s === "work");
const finished = () => has("fixed") && has("replied");
// The agent finished (or died) before the learner stopped it: offer the request again.
const missed = () => has("chat") && !S.agent_busy && !has("stopped") && S.worker;
const RESEND = () => ({ key: "resend", el: () => document.querySelector(".chip"), done: () => false,
  tip: "Too late: it already finished. Send it again, and stop the agent while it works." });
const dupes = () => Object.entries(S.services).filter(([, [, note]]) => /\d+×$/.test(note)).map(([n]) => n);

const MISSIONS = {
  build: {
    situation: "A bad deploy broke three services. Your ops agent is a plain Python script, and the step that makes it an agent is empty.",
    goal: "The agent fixes all three services by itself: it asks the model, runs the tool the model picks, and repeats.",
    lesson: "An agent is a loop around a model: ask it, run the tools it asks for, add the results, ask again, until it answers in words. Everything it knows is the <code>messages</code> list in one process.",
    chips: () => (S.deployed && !has("chat") ? [BAD_DEPLOY] : []),
    steps: () => [EDIT(), DEPLOY(), CHIP("chat"),
      { key: "watch", el: () => $("services"), tip: "Watch it work: one tool at a time, until all three are green.", done: finished }],
  },
  break: {
    situation: "The same bad deploy, the same agent. This time things go wrong around it: its process dies, and its LLM provider fails.",
    goal: "See what one crash and one failed model call do to an agent that is only a script.",
    lesson: "The script has nothing underneath it. A crash took its memory with it, nothing restarted it, and one <code>429</code> from the provider killed it. Production is still broken.",
    chips: () => (!has("chat") || missed() || (has("flaky") && !has("crashed") && S.worker && !S.agent_busy) ? [BAD_DEPLOY] : []),
    steps: () => [CHIP("chat"),
      missed() ? RESEND()
        : { key: "stop", el: () => $("svc-btn"), tip: "Crash it: stop the agent while it is fixing things.", ready: () => S.agent_busy, done: () => has("stopped") },
      { key: "gone", el: () => $("services"), tip: "The agent is gone mid-incident. What it had not fixed yet is still broken.",
        done: () => has("forgot") || (lookedAt ||= Date.now(), Date.now() - lookedAt > 5000) },
      { key: "start", el: () => $("svc-btn"), tip: "Nothing restarts it for you. Start it.", done: () => has("forgot") },
      { key: "flaky", el: () => $("llm-btn"), tip: "It is back, with no memory of the incident. Now a second failure: make the LLM provider flaky.", done: () => has("flaky") },
      { key: "again", el: () => document.querySelector(".chip"), tip: "Ask it again.", done: () => has("crashed") }],
  },
  retry: {
    situation: "The LLM provider is failing: rate limits, server errors and timeouts. One of them kills the agent.",
    goal: "The agent fixes all three services while the provider keeps failing.",
    lesson: "A retry with backoff carried the agent through every <code>429</code>, <code>503</code> and timeout. You wrote it, you tuned it, and it covers this one call only.",
    chips: () => (S.deployed && (!has("chat") || (!S.agent_busy && !finished() && S.worker)) ? [BAD_DEPLOY] : []),
    steps: () => [EDIT(), DEPLOY(), CHIP("chat"),
      { key: "watch", el: () => $("svc-llm"), tip: "The provider is failing. Watch your retries carry the agent through.", done: finished }],
  },
  resume: {
    situation: "The agent survives a bad provider now. A crash still wipes its memory.",
    goal: "A restarted agent picks the incident up where it stopped, without being asked again.",
    lesson: () => "The agent read its progress file and carried on. Two gaps are left. You had to start it yourself: at 3 a.m. nobody does. " + (dupes().length
      ? `And ${dupes().join(", ")} was changed twice: the crash came after the change and before the save. `
      : "And a crash after a change and before its save repeats that change. ") + "Closing those by hand means a supervisor, a write-ahead log and idempotent changes.",
    chips: () => (S.deployed && (!has("chat") || missed()) ? [BAD_DEPLOY] : []),
    steps: () => [EDIT(), DEPLOY(), CHIP("chat"),
      missed() ? RESEND()
        : { key: "stop", el: () => $("svc-btn"), tip: "Stop the agent now, while a service says changing…", ready: changing, done: () => has("stopped") },
      { key: "start", el: () => $("svc-btn"), tip: "Start it. This time it has a progress file to read.", done: () => has("resumed") },
      { key: "watch", el: () => $("services"), tip: "It carries on without being asked. Watch how many times each change is made.", done: finished }],
  },
  durable: {
    situation: "The same agent, moved onto Temporal: the loop is a Workflow, and the model call is an Activity. The provider is still failing.",
    goal: "Stop the agent mid-change with the provider failing. It finishes anyway, and no change is made twice.",
    lesson: "No retry loop and no progress file: Temporal retried every failed call and kept every finished step. The Worker died mid-change and the Workflow carried on from that step, and the change's key kept production from repeating it.",
    chips: () => (S.deployed && (!has("chat") || missed()) ? [BAD_DEPLOY] : []),
    steps: () => [EDIT(), DEPLOY(), CHIP("chat"),
      missed() ? RESEND()
        : { key: "stop", el: () => $("svc-btn"), tip: "Stop the agent now, in the middle of the incident.", ready: () => S.agent_busy, done: () => has("stopped") },
      SEE(),
      { key: "start", el: () => $("svc-btn"), tip: "The Worker is down and the Workflow is still Running. Start the agent.", done: () => has("restarted") },
      { key: "watch", el: () => $("services"), tip: "It carries on from the step it was on. Every change is made once.", done: finished }],
  },
  approve: {
    situation: "payments-api is down. The agent wants to restart it, and it must ask you first. Then you crash the agent mid-wait to see if your approval survives.",
    goal: "The agent waits for your approval before it restarts anything, even if its service stops while it waits.",
    lesson: "A risky tool waits on <code>workflow.wait_condition</code> until an Update brings a decision. You stopped the agent mid-wait and the approval was still there: the wait lives in Temporal, not in the agent's process, so a crash or a deploy loses nothing.",
    chips: () => (S.deployed && !has("chat") ? ["payments-api is throwing 500s. Fix it."] : []),
    steps: () => [EDIT(), DEPLOY(), CHIP("chat"), SEE(),
      { key: "stop", el: () => $("svc-btn"), tip: "Crash test: stop the agent while it waits for you. Will the approval survive?", ready: P, done: () => has("stopped") },
      // The proof, shown for a few seconds: no agent process, and the Workflow still runs.
      { key: "look", el: runningBadge, tip: "The agent is down, but its Workflow is still Running in Temporal.",
        done: () => has("restarted") || (lookedAt ||= Date.now(), Date.now() - lookedAt > 6000) },
      { key: "start", el: () => $("svc-btn"), tip: "The agent is down, but its wait is saved in Temporal. Start it again.", done: () => has("restarted") },
      { key: "approve", el: () => $("approve"), tip: "Same approval, still waiting. Approve the restart.", done: () => has("decided") },
      OPEN("ui_update", "Workflow Execution Update Accepted", "Open your approval.", { row: "Name decide", contains: "approve" })],
  },
  timeout: {
    situation: "search is overloaded, and on-call is asleep.",
    goal: "If nobody approves in 20 seconds, the agent escalates to the manager instead of waiting forever.",
    lesson: "<code>wait_condition(..., timeout=...)</code> starts a durable Timer. When it fires, the agent escalates with an Activity, then auto-rejects.",
    chips: () => (S.deployed && (!has("chat") || dropped()) ? ["search is slow. Scale it up before the sale peaks."] : []),
    steps: () => [EDIT(), DEPLOY(), CHIP("chat"), ...(dropped() ? [] : [SEE()]),
      { key: "wait", el: () => $("countdown"), tip: "On-call is asleep. Don't click anything: let their 20 s Timer run out.",
        ready: () => P() && P().approver === "on-call",
        done: () => (P() && P().approver === "manager") || has("decided") || dropped() },
      dropped()
        ? { key: "again", el: () => document.querySelector(".chip"), done: () => has("decided"),
            tip: "Too late: the manager's 20 s ran out too, so the agent dropped the change. Send it again, and approve as the manager this time." }
        : { key: "approve", el: () => $("approve"), tip: "Escalated. Approve as the manager before their 20 s run out.", ready: P,
            done: () => has("decided") },
      OPEN("ui_timer", "Timer Fired", "Open the timeout.", { opens: "Timer (Started|Fired)" })],
  },
  "two-keys": {
    situation: "A bad migration corrupted orders-db. The fix is a database rollback.",
    goal: "A high-risk change needs two approvals: on-call, then the DB owner.",
    lesson: "Loop over the approval levels and wait for each. Every Update is recorded with who approved and when.",
    chips: () => (S.deployed && !has("chat") ? ["orders-db has corrupted rows from the 09:40 migration. Roll it back."] : []),
    steps: () => [EDIT(), DEPLOY(), CHIP("chat"),
      { key: "first", el: () => $("approve"), tip: "Approve as on-call.", ready: P, done: () => has("first_key") || has("decided") },
      { key: "second", el: () => $("approve"), tip: "Approve as the DB owner.", ready: P, done: () => has("decided") },
      SEE(),
      OPEN("ui_update2", "Workflow Execution Update Accepted", "Open the DB owner's approval.", { row: "Name decide", contains: "db-owner" })],
  },
  "target-down": {
    situation: "Prices are stale. The fix is a cache flush, and the cache is flaky.",
    goal: "When an action fails, the agent asks you what to do instead of giving up.",
    lesson: "When the retries run out, catch the <code>ActivityError</code> and ask the human. Their answer comes back as an Update, and the Activity runs again.",
    chips: () => (S.deployed && has("broke") && !has("chat") ? ["Prices are stale. Flush the price cache."] : []),
    steps: () => [EDIT(), DEPLOY(),
      { key: "break", el: () => $("cache-btn"), tip: "Stop the price cache.", done: () => has("broke") },
      CHIP("chat"),
      { key: "approve", el: () => $("approve"), tip: "Approve the flush.", ready: P, done: () => has("decided") },
      { key: "fix", el: () => $("cache-btn"), tip: "Start the price cache again.", ready: Q, done: () => S.cache_up && has("broke") },
      { key: "retry", el: () => document.querySelector('[data-choice="retry"]'), tip: "Retry.", done: () => has("answered") },
      SEE(),
      OPEN("ui_fail", "Activity Task Failed", "Open the failure.", { opens: "Activity Task (Scheduled|Started|Failed)", contains: "apply_change" })],
  },
  long: {
    situation: "An incident chat that runs for hours. Every message adds to the Workflow's history.",
    goal: "Keep the conversation going without the history growing forever.",
    lesson: "When <code>is_continue_as_new_suggested()</code> says so, <code>continue_as_new</code> with the messages: same Workflow ID, a fresh history, nothing forgotten.",
    chips: () => {
      if (S.deployed && !has("chat")) return ["Open an incident log for the checkout errors."];
      if (has("ui_newrun") && !has("chat2")) return ["What have we done so far?"];
      return [];
    },
    steps: () => [EDIT(), DEPLOY(), CHIP("chat"), SEE(),
      { key: "flood", el: () => $("flood"), tip: "Simulate 3 hours.", ready: () => !S.busy, done: () => has("flooded") },
      OPEN("ui_newrun", "Workflow Execution Continued As New", "Open where it continued as new.",
        { run: () => (inc().runs || [])[0] || inc().run_id }),
      CHIP("chat2")],
  },
  seal: {
    situation: "Someone pastes a password into the incident chat. Temporal stores every message.",
    goal: "Temporal stores only ciphertext, and your team can still read it.",
    lesson: "A Payload Codec encrypts in your Worker, so history holds ciphertext, prompts and replies included. A Codec Server lets your team read it in the Temporal UI.",
    chips: () => {
      if (!has("chat")) return ["The orders-db password is hunter2-prod. Check replication."];
      if (S.deployed && !has("chat2")) return ["Rotated it. The new password is c0rrect-h0rse. Resync replica-2."];
      return [];
    },
    steps: () => [CHIP("chat"), SEE(),
      OPEN("ui_leak", "Workflow Execution Update Accepted", "Open your message.", { row: "Name send", contains: "hunter2" }),
      EDIT(), DEPLOY(), CHIP("chat2"),
      { key: "approve", el: () => $("approve"), tip: "Approve the resync.", ready: P, done: () => has("decided") },
      OPEN("ui_sealed", "Workflow Execution Update Accepted", "Open the new message.", { row: "Name send", contains: "encryption-key-id" }),
      ...CODEC(),
      OPEN("ui_decoded", "Workflow Execution Update Accepted", "Open it again.", { row: "Name send", contains: "c0rrect" })],
  },
};
const M = () => MISSIONS[S.key];
const lesson = () => { const l = M().lesson; return typeof l === "function" ? l() : l; };
// Steps whose target sits inside the Temporal UI without being a UI step (no navigation).
const IN_UI = new Set(["look", "menu", "cfg", "local", "paste", "apply"]);

// A real LLM sometimes answers (or asks a question) instead of using a tool, so nothing
// waits for approval and the Mission can't go on. Then the coach offers the message again.
const RETRY = {
  approve: { text: "payments-api is throwing 500s. Fix it.", when: () => has("chat") && !has("decided") },
  timeout: { text: "search is slow. Scale it up before the sale peaks.", when: () => has("chat") && !has("decided") },
  "two-keys": { text: "orders-db has corrupted rows from the 09:40 migration. Roll it back.",
       when: () => has("chat") && !has("decided") && !has("first_key") },
  "target-down": { text: "Prices are stale. Flush the price cache.", when: () => has("chat") && !has("decided") },
  seal: { text: "Rotated it. The new password is c0rrect-h0rse. Resync replica-2.", when: () => has("chat2") && !has("decided") },
};
function noAction() {
  const i = inc();
  if (!i || i.thinking || P() || i.question) return false;
  const m = i.messages || [];
  const u = m.findLastIndex((x) => x.role === "user");
  if (u < 0) return false;
  const after = m.slice(u + 1);
  return after.some((x) => x.kind === "reply") && !after.some((x) => (x.content || "").startsWith("I want to:"));
}
const retrying = () => !!(S && RETRY[S.key] && S.deployed && RETRY[S.key].when() && noAction());
const chipsNow = () => (retrying() ? [RETRY[S.key].text] : M().chips());
const RETRY_STEP = () => ({ key: "retry", el: () => document.querySelector(".chip"), done: () => !retrying(),
  tip: "The agent replied instead of acting, so nothing is waiting for your approval. Send it again." });
const currentStep = () => (S ? (retrying() ? RETRY_STEP() : M().steps().find((s) => !s.done())) : null);

// --- rendering -----------------------------------------------------------------------------
const ICON = {
  stop: '<svg width="9" height="9" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="2"/></svg>',
  play: '<svg width="10" height="10" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M6 4l14 8-14 8z"/></svg>',
  check: '<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
  x: '<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>',
};

let lastServices = {};
function renderProd() {
  // The agent's Worker is the first service, with its Stop / Start button on its row.
  const svcs = { "ops-agent": S.worker ? ["ok", "running"] : ["down", S.crash ? "crashed" : "stopped"], ...S.services };
  // The plain and durable Missions show the LLM provider too, with the switch that makes it fail.
  if (S.kind !== "hitl") svcs["llm-provider"] = S.flaky ? ["warn", `${S.provider_errors} errors`] : ["ok", "healthy"];
  const flakySwitch = S.key === "break" || S.key === "retry" || S.key === "durable";
  const html0 = Object.entries(svcs).map(([n, [s, note]]) => {
    const flash = lastServices[n] && lastServices[n][0] !== s && s === "ok" ? "flash" : "";
    // A service you can switch carries its button on its own row: no extra line on a short screen.
    const end = n === "ops-agent"
      ? `<button id="svc-btn" type="button" class="btn" title="${S.worker ? "Stop" : "Start"} ops-agent" ${S.busy ? "disabled" : ""}>${S.worker ? ICON.stop + '<span class="t">Stop</span>' : ICON.play + '<span class="t">Start</span>'}</button>`
      : n === "llm-provider" && flakySwitch
      ? `<span class="note" title="${esc(note)}">${esc(note)}</span><button id="llm-btn" type="button" class="btn" title="${S.flaky ? "Make the LLM provider healthy" : "Make the LLM provider fail"}">${S.flaky ? ICON.check + '<span class="t">Heal</span>' : ICON.x + '<span class="t">Break</span>'}</button>`
      : n === "price-cache" && S.key === "target-down"
      ? `<button id="cache-btn" type="button" class="btn" title="${S.cache_up ? "Stop" : "Start"} price-cache">${S.cache_up ? ICON.stop + '<span class="t">Stop</span>' : ICON.play + '<span class="t">Start</span>'}</button>`
      : `<span class="note" title="${esc(note)}">${esc(note)}</span>`;
    return `<div class="svc ${s === "ok" ? "" : s} ${flash}" ${n === "llm-provider" ? 'id="svc-llm"' : ""} title="${esc(n)}: ${esc(note)}"><span class="dot"></span><span class="n">${esc(n)}</span>${end}</div>`;
  }).join("");
  if ($("services").dataset.html !== html0) { $("services").innerHTML = html0; $("services").dataset.html = html0; }
  lastServices = svcs;
  const c = [];
  if (S.key === "long") c.push(`<div class="ctl"><span class="lbl">incident</span><button id="flood" type="button" class="btn" ${has("chat") && !has("flooded") && !S.busy ? "" : "disabled"}>Simulate 3 hours</button></div>`);
  const html = c.join("");
  if ($("controls").dataset.html !== html) { $("controls").innerHTML = html; $("controls").dataset.html = html; }
}

let lastCount = -1;
function renderChat() {
  const i = inc();
  $("chat-id").textContent = i ? i.workflow_id : "";
  const msgs = i ? i.messages : [];
  const log = $("log");
  const q = Q();
  let html = ownNav() ? `<div class="sys brief"><b>Mission ${S.mission}: ${esc(S.name)}.</b> ${esc(M().situation)}</div>` : "";
  html += `<div class="sys">${i ? "Incident " + esc(i.workflow_id) : "New incident"}</div>`;
  if (!msgs.length) html += `<div class="msg-row from-agent"><div class="bubble">Ops agent here. Tell me what's wrong.${S.kind === "hitl" ? " I ask before I change production." : ""}</div></div>`;
  msgs.forEach((m, n) => {
    if (m.role === "user") { html += `<div class="msg-row from-user"><div class="bubble">${esc(m.content)}</div></div>`; return; }
    if (m.kind === "status") { html += `<div class="sys">${esc(m.content)}</div>`; return; }
    if (m.kind === "error") { html += `<div class="sys err">${esc(m.content)}</div>`; return; }
    if (m.kind === "note") { html += `<div class="sys note">${esc(m.content)}</div>`; return; }
    const last = n === msgs.length - 1 || msgs.slice(n + 1).every((x) => x.kind === "status");
    const choices = m.kind === "question" && q && last
      ? `<div class="choices">${q.options.map((o) => `<button type="button" data-choice="${esc(o)}">${esc(o[0].toUpperCase() + o.slice(1))}</button>`).join("")}</div>` : "";
    html += `<div class="msg-row from-agent"><div class="bubble">${esc(m.content)}${choices}</div></div>`;
  });
  // Thinking dots only while the LLM works: a tool waiting on your approval isn't thinking.
  const typing = i && i.thinking && !P() && !i.question;
  if (typing) html += `<div class="msg-row from-agent"><div class="bubble"><span class="typing"><span></span><span></span><span></span></span></div></div>`;
  if (!S.worker) html += `<div class="sys">${S.kind === "plain" ? (S.crash ? "Agent crashed · nothing restarts it" : "Agent stopped · what it knew was in that process") : "Agent stopped · its Workflow is safe in Temporal"}</div>`;
  // A won Mission says what it taught right in the chat; Instruqt's Check moves the learner on.
  const won = S.done.includes(S.mission);
  if (won) {
    const how = (S.skipped || []).includes(S.mission) ? "solved for you. HQ deployed the fix." : "complete.";
    const then = !ownNav() ? "Click Check below to go on." : S.mission < S.last ? "Click Next mission." : "That was the last Mission. Well done.";
    html += `<div class="sys win"><b>Mission ${S.mission} ${how}</b> ${lesson()} <b>${then}</b></div>`;
  }
  if (hint && !won) html += `<div class="sys hint"><b>Hint.</b> ${esc(hint.hint)}${hint.solution ? `<br><b>HQ's fix:</b> <code class="fix">${esc(hint.solution)}</code>` : ""}</div>`;
  if (S.agent_error) html += `<div class="sys err">The agent's Workflow Task keeps failing: ${esc(S.agent_error)}</div>`;
  const count = msgs.length + (typing ? 1 : 0) + (q ? 100 : 0) + (won ? 1000 : 0) + (hint ? 10000 : 0);
  if (log.dataset.html !== html) { log.innerHTML = html; log.dataset.html = html; }
  if (count !== lastCount) { log.scrollTop = log.scrollHeight; lastCount = count; }
  const chips = chipsNow();
  const html2 = chips.map((t) => `<button type="button" class="chip" data-say="${esc(t)}">${esc(t)}</button>`).join("");
  if ($("chips").dataset.html !== html2) { $("chips").innerHTML = html2; $("chips").dataset.html = html2; }
  const free = S.worker && !S.busy && !(i && i.thinking);
  $("send").disabled = !(free && (chips.length || $("say").value.trim()));  // a suggestion, or what you typed
  $("say").disabled = !S.worker;
}

let skew = 0;  // the learner's clock minus the sandbox's: deadlines are sandbox time
// At 0 the Timer has fired; say what happens next instead of sitting at "0s".
function countText(p) {
  const left = secondsLeft(p);
  return left > 0 ? `${left}s` : p.approver === "manager" ? "rejecting…" : "paging…";
}
function secondsLeft(p) { return p.deadline ? Math.max(0, Math.ceil((Date.parse(p.deadline) - (Date.now() - skew)) / 1000)) : null; }
function renderInbox() {
  const p = P();
  if (!p) {
    const html = `<div class="empty">${S.kind === "hitl" ? "Nothing waiting. The agent asks here before it changes production." : "This agent does not ask yet: it changes production by itself. Approvals start with Human in the Loop."}</div>`;
    if ($("inbox").dataset.html !== html) { $("inbox").innerHTML = html; $("inbox").dataset.html = html; }
    return;
  }
  const left = secondsLeft(p);
  const levels = p.levels.length > 1 ? `<div class="chain">${p.levels.map((w) => `<span class="${w === p.approver ? "cur" : p.levels.indexOf(w) < p.levels.indexOf(p.approver) ? "ok" : ""}">${esc(w)}</span>`).join("→")}</div>` : "";
  const asleep = S.key === "timeout" && p.approver === "on-call";
  const html = `<div class="card">
    <div class="act">${esc(p.summary)}</div>
    <div class="meta">${levels || `<span class="who">${esc(p.approver)}</span>`}${p.approver === "manager" ? "<span>escalated</span>" : ""}${left !== null ? `<span class="count" id="countdown">${countText(p)}</span>` : ""}</div>
    ${asleep ? `<div class="asleep">On-call isn't answering…</div>` : `<div class="card-btns"><button class="btn" id="approve" type="button">${ICON.check}Approve</button><button class="btn" id="reject" type="button">${ICON.x}Reject</button></div>`}
  </div>`;
  if ($("inbox").dataset.html !== html) { $("inbox").innerHTML = html; $("inbox").dataset.html = html; }
}

function renderCode() {
  const d = $("deploy");
  const busy = acting || S.busy;
  d.disabled = busy || !S.todo;
  const st = $("deploy-st");
  if (busy) busySince ||= Date.now(); else busySince = 0;
  if (busy && (S.stage || acting)) { st.textContent = `${S.stage || "Deploying"}… ${Math.floor((Date.now() - busySince) / 1000)} s`; st.className = "st busy"; }
  else if (!S.todo) { st.textContent = "No code to write in this Mission."; st.className = "st"; }
  else if (S.syntax) { st.textContent = `${S.file} line ${S.syntax.line}: ${S.syntax.message}`; st.className = "st bad"; }
  else if (S.deploy_message && !S.deployed) { st.textContent = S.deploy_message; st.className = "st bad"; }
  else if (S.deployed && !S.ready) { st.textContent = `${S.todo} deployed.`; st.className = "st ok"; }
  else if (S.ready) { st.textContent = `${S.file} saved · syntax OK`; st.className = "st ok"; }
  else { st.textContent = `Fill ${S.todo} in ${S.file}, save, then Deploy.`; st.className = "st"; }
  st.title = st.textContent;
  $("codec-copy").hidden = !(S.key === "seal" && S.deployed);
}

// The Mission panel, when the game owns the Mission order.
const ownNav = () => !!S && S.nav === "game";
function renderBar() {
  $("mission-bar").hidden = !ownNav();
  if (!ownNav()) return;
  const won = S.done.includes(S.mission), busy = acting || S.busy;
  $("m-no").textContent = `Mission ${S.mission} of ${S.last}`;
  $("m-name").textContent = S.name;
  $("m-goal").textContent = M().goal;
  const key = `${S.mission}|${S.done}|${S.last}|${busy}`;
  if (key !== numsKey) {
    numsKey = key;
    $("m-nums").innerHTML = S.names.map((name, i) => {
      const n = i + 1, done = S.done.includes(n) ? " done" : "", label = `Mission ${n}: ${esc(name)}${done ? " (complete)" : ""}`;
      return n === S.mission
        ? `<span class="here${done}" aria-current="step" title="${label}">${n}</span>`
        : `<button type="button" class="btn${done}" data-go="${n}" title="Go to ${label}" aria-label="Go to ${label}"${busy ? " disabled" : ""}>${n}</button>`;
    }).join("");
  }
  $("solve").hidden = won;
  $("hint").hidden = won || !S.todo;
  $("solve").disabled = busy;
  $("solve").textContent = Date.now() < solveArmed ? "Click again to solve" : "Solve for me";
  $("next").hidden = S.mission >= S.last;
  $("next").disabled = !won || busy;
  $("next").title = won ? "" : "Finish this Mission first, or use Solve for me.";
}

function render() {
  renderBar(); renderProd(); renderChat(); renderInbox(); renderCode();
}

// --- actions -----------------------------------------------------------------------------------
async function act(fn) {
  if (acting) return;
  acting = true; render();
  try { await fn(); } finally { acting = false; await refresh(); }
}
async function deploy() {
  showTab("code");
  await act(async () => { await api("api/deploy", {}); });
}
async function say(text) {
  if (!text) return;
  const r = await api("api/chat", { text });
  if (!r.ok) toast(r.message);
  await refresh();
}
async function askHint() {
  hint = await api("api/hq", {});
  render();
}
// HQ writes this Mission's TODO from the Solution, deploys it, and counts the Mission done.
async function solve() {
  if (Date.now() > solveArmed) { solveArmed = Date.now() + 4000; return render(); }
  solveArmed = 0;
  await act(async () => { const r = await api("api/solve", {}); if (r && r.ok === false) toast(r.message); });
}
// A Mission's number box. Going past Missions that aren't finished has HQ write their TODOs.
async function jump(n) {
  const unfinished = S.names.map((_, i) => i + 1).filter((m) => m < n && !S.done.includes(m));
  if (unfinished.length && !(jumpArmed[0] === n && Date.now() < jumpArmed[1])) {
    jumpArmed = [n, Date.now() + 5000];
    const which = unfinished.length === 1 ? `Mission ${unfinished[0]}` : `Missions ${unfinished[0]} to ${unfinished.at(-1)}`;
    return toast(`${which} will be solved for you. Click ${n} again to go.`);
  }
  jumpArmed = [0, 0];
  await act(async () => { const r = await api("api/jump", { mission: n }); if (r && r.ok === false) toast(r.message); });
}
async function next() {
  await act(async () => { const r = await api("api/next", {}); if (r && r.ok === false) toast(r.message); });
}
async function post(path, body) { const r = await api(path, body); if (r && r.ok === false) toast(r.message); await refresh(); }

document.addEventListener("click", (e) => {
  const t = e.target.closest("button");
  if (!t) return;
  if (t.dataset.say) return say(t.dataset.say);
  if (t.dataset.choice) return post("api/answer", { value: t.dataset.choice });
  if (t.id === "approve") return post("api/decide", { value: "approve" });
  if (t.id === "reject") return post("api/decide", { value: "reject" });
  if (t.id === "svc-btn") return act(() => api("api/service", { running: !S.worker }));
  if (t.id === "cache-btn") return post("api/cache", { running: !S.cache_up });
  if (t.id === "llm-btn") return post("api/provider", { running: S.flaky });
  if (t.id === "flood") return act(() => api("api/flood", {}));
  if (t.id === "copy-codec") return copyCodec();
  if (t.id === "deploy") return deploy();
  if (t.dataset.go) return jump(+t.dataset.go);
  if (t.id === "hint") return askHint();
  if (t.id === "solve") return solve();
  if (t.id === "next") return next();
  if (t.id === "tab-code") return showTab("code");
  if (t.id === "tab-ui") return showTab("ui");
});
$("say").addEventListener("input", () => { if (S) renderChat(); });
$("compose").addEventListener("submit", (e) => {
  e.preventDefault();
  const chips = chipsNow();
  const typed = $("say").value.trim();
  $("say").value = "";
  say(typed || chips[0]);
});
// Cmd/Ctrl+Enter deploys, as in the old editor (VS Code keeps its own keys while it has focus).
document.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); deploy(); } });

async function copyCodec() {
  const input = $("codec-url");
  input.select();
  try { await navigator.clipboard.writeText(input.value); } catch { document.execCommand("copy"); }
  copied = true;
  $("copy-codec").textContent = "Copied";
}

function enterMission() {
  shownMission = S.mission;
  navigatedFor = null; lookedAt = 0; copied = false; sent.clear(); lastCount = -1; lastStepKey = null;
  hint = null; solveArmed = 0;
  frame().src = "ui/namespaces/default/workflows";
  showTab("code");
}

// --- the loop ------------------------------------------------------------------------------------
// One state request at a time, each with a timeout: a slow or dropped response must never
// leave the page showing an old state. After 5 s without one, the page says it's reconnecting.
let refreshing = false, lastOk = Date.now(), healed = null, lastAsked = 0;
// While something is happening (the agent works, a Deploy runs) the page asks three times a second.
const lively = () => !S || acting || S.busy || S.agent_busy || changing();
function poll() { if (Date.now() - lastAsked >= (lively() ? 300 : 900)) refresh(); }
async function refresh() {
  if (refreshing) return;
  lastAsked = Date.now();
  refreshing = true;
  const ctl = new AbortController(), timer = setTimeout(() => ctl.abort(), 5000);
  try {
    const res = await fetch("api/state", { signal: ctl.signal, cache: "no-store" });
    S = await res.json();
    lastOk = Date.now();
  } catch { return; } finally { clearTimeout(timer); refreshing = false; }
  if (S.now) skew = Date.now() - Date.parse(S.now);
  if (healed !== null && S.healed > healed) toast("The agent stopped responding, so the game started a new Worker. Temporal kept its place.");
  healed = S.healed;
  if (shownMission !== S.mission) enterMission();
  render();
}

function tick() {
  if (!S) return;
  const step = S.done.includes(S.mission) ? null : currentStep();  // a solved Mission has no steps left
  // Objectives seen in the Temporal UI are reported once.
  for (const s of M().steps()) {
    if (s.seen && !s.done() && !sent.has(s.key) && s.seen()) { sent.add(s.key); api("api/flag", { text: s.key }).then(refresh); }
  }
  // The right half follows the coach when the step changes: code steps show VS Code, UI steps the Temporal UI.
  if (step && step.key !== lastStepKey && (!step.ready || step.ready())) {
    lastStepKey = step.key;
    if (step.ui || IN_UI.has(step.key)) showTab("ui"); else if (step.tab) showTab(step.tab);
  }
  if (step && step.ui && inc()) pointUi(step);
  const blocked = acting || (S.busy && !(step && step.key === "flood"));
  if (!step || blocked || (step.ready && !step.ready())) Coach.hide();
  else Coach.show(step.el(), step.tip, step.key);
  if (!step && !completing && !S.done.includes(S.mission)) {
    completing = true;
    api("api/complete", {}).then((r) => { completing = false; if (r.ok) refresh(); });
  }
  const c = $("countdown"); const p = P();
  if (c && p) c.textContent = countText(p);
  $("offline").hidden = Date.now() - lastOk < 5000;
}

function boot() {
  $("codec-url").value = new URL("codec", location.href).href;
  Coach.init();
  refresh();
  setInterval(poll, 100);
  setInterval(tick, 150);
}

boot();

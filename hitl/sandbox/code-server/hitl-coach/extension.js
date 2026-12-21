// Human in the Loop coach: shows the learner exactly where this Mission's code goes.
//
// Polls the game's /api/state. While the Mission's TODO is not yet deployed, it opens the
// Mission's file once (on entering the Mission), closes the file list, scrolls the `# TODO N start` ... `# TODO N
// end` block into the middle of the editor, tints it amber with a bar down its left edge,
// and labels its first line. The game's coach ring stays on Deploy, which never moves.
"use strict";

const vscode = require("vscode");
const http = require("http");
const path = require("path");

const STATE_URL = process.env.HITL_STATE_URL || "http://127.0.0.1:8081/api/state";
const EXERCISE = process.env.HITL_EXERCISE || "/root/workshop/human-in-the-loop/exercise";
const POLL_MS = 1500;

let deco;
let label;
let current = null;    // { mission, file, todo } while the TODO waits for the learner
let openedFor = null;  // the Mission whose file was last opened for the learner

function getState() {
  return new Promise((resolve) => {
    const req = http.get(STATE_URL, { timeout: 2000 }, (res) => {
      let body = "";
      res.on("data", (c) => (body += c));
      res.on("end", () => {
        try { resolve(JSON.parse(body)); } catch { resolve(null); }
      });
    });
    req.on("error", () => resolve(null));
    req.on("timeout", () => { req.destroy(); resolve(null); });
  });
}

// The lines from `# TODO N start` to `# TODO N end`, or null if the markers are gone.
function todoRange(doc, todo) {
  const t = todo.trim().replace(/\s+/g, "\\s*");
  const start = new RegExp(`#\\s*${t} start\\b`);
  const end = new RegExp(`#\\s*${t} end\\b`);
  let a = -1;
  for (let i = 0; i < doc.lineCount; i++) {
    const text = doc.lineAt(i).text;
    if (a < 0 && start.test(text)) a = i;
    else if (a >= 0 && end.test(text)) return new vscode.Range(a, 0, i, text.length);
  }
  return null;
}

function isTarget(doc) {
  return current && doc.uri.fsPath === path.join(EXERCISE, current.file);
}

function paint() {
  for (const ed of vscode.window.visibleTextEditors) {
    const r = isTarget(ed.document) ? todoRange(ed.document, current.todo) : null;
    ed.setDecorations(deco, r ? [r] : []);
    // The label sits at the end of the `# TODO N start` line.
    const end = r ? ed.document.lineAt(r.start.line).range.end : null;
    ed.setDecorations(label, end ? [{
      range: new vscode.Range(end, end),
      renderOptions: { after: { contentText: `  \u2190 ${current.todo}: your code goes here. Save (Ctrl+S / \u2318S), then Deploy.` } },
    }] : []);
  }
}

async function openTodo() {
  const doc = await vscode.workspace.openTextDocument(path.join(EXERCISE, current.file));
  const ed = await vscode.window.showTextDocument(doc, { preview: false });
  // The file is open at the TODO, so the file list isn't needed: give the code the width.
  // The learner can bring it back from the Explorer icon.
  await vscode.commands.executeCommand("workbench.action.closeSidebar");
  const r = todoRange(doc, current.todo);
  if (r) {
    // Cursor on the first line inside the block, the block centred.
    const line = Math.min(r.start.line + 1, r.end.line);
    const at = new vscode.Position(line, doc.lineAt(line).firstNonWhitespaceCharacterIndex);
    ed.selection = new vscode.Selection(at, at);
    ed.revealRange(r, vscode.TextEditorRevealType.InCenter);
  }
}

async function tick() {
  const s = await getState();
  const waiting = s && s.file && s.todo && !s.deployed && !(s.done || []).includes(s.mission);
  current = waiting ? { mission: s.mission, file: s.file, todo: s.todo } : null;
  if (current && openedFor !== current.mission) {
    openedFor = current.mission;
    try { await openTodo(); } catch (e) { console.error("hitl-coach: could not open the TODO", e); }
  }
  paint();
}

function activate(context) {
  // Drawn by VS Code itself, so it scrolls and edits with the code: an amber tint and a
  // solid amber bar down the block's left edge, plus a label on its first line.
  deco = vscode.window.createTextEditorDecorationType({
    isWholeLine: true,
    backgroundColor: "rgba(240, 176, 58, 0.14)",
    borderColor: "#f0b03a",
    borderStyle: "solid",
    borderWidth: "0 0 0 3px",
    overviewRulerColor: "#f0b03a",
    overviewRulerLane: vscode.OverviewRulerLane.Full,
  });
  label = vscode.window.createTextEditorDecorationType({
    after: { color: "#f0b03a", fontWeight: "600" },
  });
  const timer = setInterval(tick, POLL_MS);
  context.subscriptions.push(
    deco,
    label,
    { dispose: () => clearInterval(timer) },
    vscode.window.onDidChangeVisibleTextEditors(paint),
    vscode.workspace.onDidChangeTextDocument((e) => { if (isTarget(e.document)) paint(); }),
  );
  tick();
}

function deactivate() {}

module.exports = { activate, deactivate };

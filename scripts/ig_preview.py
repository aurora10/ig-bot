#!/usr/bin/env python3
"""Local web UI to preview Reels, toggle IG safe zones, redo single scenes,
edit captions/fields, undo revisions, and approve to draft/queue.

Usage:
  ./ig preview [REEL_ID] [--port 8765]
"""
import argparse
import os
import threading
import time
import webbrowser
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_file

import ig_reel
from ig_common import load_accounts, log

app = Flask(__name__)
RENDER_LOCKS: dict[str, threading.Lock] = {}
RENDER_STATE: dict[str, dict] = {}
STATE_LOCK = threading.Lock()


def _lock_for(reel_id: str) -> threading.Lock:
    with STATE_LOCK:
        if reel_id not in RENDER_LOCKS:
            RENDER_LOCKS[reel_id] = threading.Lock()
        return RENDER_LOCKS[reel_id]


def _set_render_state(reel_id: str, status: str, message: str = ""):
    with STATE_LOCK:
        RENDER_STATE[reel_id] = {
            "status": status,
            "message": message,
            "ts": time.time(),
        }


def _get_render_state(reel_id: str) -> dict:
    with STATE_LOCK:
        return RENDER_STATE.get(reel_id, {"status": "idle", "message": ""})


def _render_async(reel_id: str):
    lk = _lock_for(reel_id)
    if not lk.acquire(blocking=False):
        return False

    def _run():
        try:
            _set_render_state(reel_id, "rendering", "Rendering video & contact sheet...")
            ig_reel.render_reel(reel_id)
            _set_render_state(reel_id, "done", "Render complete")
        except Exception as e:
            _set_render_state(reel_id, "error", str(e))
        finally:
            lk.release()

    threading.Thread(target=_run, daemon=True).start()
    return True


HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>IG Reel Preview & Editor</title>
<style>
  :root {
    --bg: #0b0f14;
    --panel: #131a22;
    --panel-2: #1a232e;
    --border: rgba(244,239,230,0.12);
    --text: #f4efe6;
    --muted: #98a6b5;
    --accent: #e5a54b;
    --accent-2: #5bb4b6;
    --danger: #e06c65;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", sans-serif;
    font-size: 14px;
    line-height: 1.45;
  }
  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    padding: 14px 22px;
    border-bottom: 1px solid var(--border);
    background: #0f151c;
    position: sticky;
    top: 0;
    z-index: 30;
  }
  header .brand {
    display: flex;
    align-items: center;
    gap: 10px;
    font-weight: 700;
    letter-spacing: 0.08em;
    font-size: 13px;
  }
  header .dot {
    width: 10px;
    height: 10px;
    background: var(--accent);
    transform: rotate(45deg);
    border-radius: 2px;
  }
  .top-actions {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }
  select, input, textarea {
    background: #0d1218;
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 8px 10px;
    font-family: inherit;
    font-size: 13px;
  }
  select:focus, input:focus, textarea:focus {
    outline: none;
    border-color: var(--accent);
  }
  button {
    cursor: pointer;
    border: 1px solid var(--border);
    background: var(--panel-2);
    color: var(--text);
    border-radius: 8px;
    padding: 8px 13px;
    font-size: 13px;
    font-weight: 600;
    transition: 0.15s ease;
  }
  button:hover:not(:disabled) { border-color: var(--accent); }
  button:disabled { opacity: 0.45; cursor: not-allowed; }
  button.primary {
    background: var(--accent);
    color: #11161c;
    border-color: var(--accent);
  }
  button.primary:hover:not(:disabled) { filter: brightness(1.08); }
  button.danger { border-color: rgba(224,108,101,0.5); color: #f6b0ab; }

  .layout {
    display: grid;
    grid-template-columns: 370px 1fr;
    gap: 20px;
    padding: 20px;
    max-width: 1460px;
    margin: 0 auto;
    align-items: start;
  }
  @media (max-width: 980px) {
    .layout { grid-template-columns: 1fr; }
  }

  .card {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 16px;
    margin-bottom: 16px;
  }
  .card h3 {
    margin: 0 0 12px 0;
    font-size: 13px;
    text-transform: uppercase;
    letter-spacing: 0.1em;
    color: var(--muted);
    display: flex;
    justify-content: space-between;
    align-items: center;
  }

  .player-wrap {
    position: relative;
    width: 100%;
    aspect-ratio: 9 / 16;
    background: #070a0d;
    border-radius: 16px;
    overflow: hidden;
    border: 1px solid var(--border);
  }
  .player-wrap video {
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }
  .safe-overlay {
    position: absolute;
    inset: 0;
    pointer-events: none;
    display: none;
  }
  .safe-overlay.on { display: block; }
  .sz-top {
    position: absolute; top: 0; left: 0; right: 0; height: 9.9%;
    background: rgba(255,70,70,0.22); border-bottom: 1px dashed rgba(255,110,110,0.85);
    display: flex; align-items: flex-end; justify-content: center; font-size: 10px; padding-bottom: 4px; color: #fff; font-weight: 700;
  }
  .sz-bottom {
    position: absolute; bottom: 0; left: 0; right: 0; height: 17.7%;
    background: rgba(255,70,70,0.22); border-top: 1px dashed rgba(255,110,110,0.85);
    display: flex; align-items: flex-start; justify-content: center; font-size: 10px; padding-top: 5px; color: #fff; font-weight: 700;
  }
  .sz-right {
    position: absolute; top: 9.9%; bottom: 17.7%; right: 0; width: 11.1%;
    background: rgba(255,70,70,0.22); border-left: 1px dashed rgba(255,110,110,0.85);
    display: flex; flex-direction: column; justify-content: flex-end; align-items: center; gap: 10px; padding-bottom: 12px; font-size: 11px; color: #fff;
  }

  .player-controls {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-top: 10px;
    gap: 8px;
    flex-wrap: wrap;
  }
  label.toggle {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 12px;
    color: var(--muted);
    cursor: pointer;
  }

  .status-bar {
    padding: 9px 12px;
    border-radius: 9px;
    font-size: 12px;
    margin-bottom: 12px;
    display: none;
  }
  .status-bar.show { display: block; }
  .status-bar.rendering { background: rgba(229,165,75,0.16); border: 1px solid var(--accent); color: var(--accent); }
  .status-bar.done { background: rgba(91,180,182,0.16); border: 1px solid var(--accent-2); color: #8be0e2; }
  .status-bar.error { background: rgba(224,108,101,0.16); border: 1px solid var(--danger); color: #f6b0ab; }

  .scene-card {
    background: #0f151c;
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 14px;
    margin-bottom: 12px;
  }
  .scene-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    margin-bottom: 10px;
  }
  .pill {
    font-size: 11px;
    font-weight: 700;
    padding: 3px 8px;
    border-radius: 99px;
    background: rgba(229,165,75,0.16);
    color: var(--accent);
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }
  .pill.teal { background: rgba(91,180,182,0.16); color: var(--accent-2); }
  .scene-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 8px;
    margin-bottom: 10px;
  }
  .scene-grid .full { grid-column: 1 / -1; }
  .field label {
    display: block;
    font-size: 11px;
    color: var(--muted);
    margin-bottom: 3px;
  }
  .field input, .field select, .field textarea { width: 100%; }
  .redo-row {
    display: flex;
    gap: 8px;
    margin-top: 8px;
    padding-top: 10px;
    border-top: 1px dashed var(--border);
  }
  .redo-row input { flex: 1; }
  .contact-sheet {
    width: 100%;
    border-radius: 10px;
    border: 1px solid var(--border);
    display: block;
  }
  .approve-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 8px;
    margin-bottom: 10px;
  }
  .history-list {
    display: flex;
    flex-direction: column;
    gap: 6px;
    max-height: 150px;
    overflow-y: auto;
  }
  .history-item {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    padding: 6px 8px;
    border-radius: 8px;
    background: #0d1218;
    border: 1px solid var(--border);
    font-size: 12px;
  }
  .create-modal {
    display: none;
    position: fixed;
    inset: 0;
    background: rgba(5,8,12,0.75);
    z-index: 60;
    align-items: center;
    justify-content: center;
    padding: 20px;
  }
  .create-modal.open { display: flex; }
  .create-box {
    width: min(560px, 100%);
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 20px;
  }
</style>
</head>
<body>

<header>
  <div class="brand"><div class="dot"></div><span>IG REEL STUDIO</span></div>
  <div class="top-actions">
    <select id="reelSelect" onchange="selectReel(this.value)"></select>
    <button onclick="openCreate()">+ New Reel from Prompt</button>
    <button onclick="undoReel()">Undo</button>
    <button onclick="triggerRender()">Re-render</button>
  </div>
</header>

<div class="layout">
  <!-- LEFT: Video Preview & Approve -->
  <div>
    <div id="statusBar" class="status-bar"></div>
    <div class="card">
      <h3>
        <span>Preview (9:16)</span>
        <span id="reelMeta" style="font-weight:500;"></span>
      </h3>
      <div class="player-wrap">
        <video id="videoPlayer" controls loop playsinline></video>
        <div id="safeOverlay" class="safe-overlay">
          <div class="sz-top">IG TOP UI</div>
          <div class="sz-right"><span>♥</span><span>💬</span><span>↗</span><span>⋮</span></div>
          <div class="sz-bottom">CAPTION / HANDLE / AUDIO</div>
        </div>
      </div>
      <div class="player-controls">
        <label class="toggle">
          <input type="checkbox" id="szToggle" onchange="toggleSafeZones(this.checked)" />
          Show IG Safe Zones
        </label>
        <a id="downloadLink" href="#" download style="color:var(--accent);font-size:12px;text-decoration:none;">Download MP4</a>
      </div>
    </div>

    <div class="card">
      <h3>Approve & Send to Publisher</h3>
      <div class="approve-grid">
        <div class="field">
          <label>Account</label>
          <select id="approveAccount"></select>
        </div>
        <div class="field">
          <label>Action</label>
          <select id="approveMode" onchange="updateScheduleFields()">
            <option value="draft">Save as Draft</option>
            <option value="at">Schedule (Date & Time)</option>
            <option value="now">Publish Now (Next Pass)</option>
          </select>
        </div>
        <div class="field" id="schedDateWrap" style="display:none;">
          <label>Date (optional)</label>
          <input id="approveDate" type="date" />
        </div>
        <div class="field" id="schedTimeWrap" style="display:none;">
          <label>Time (HH:MM)</label>
          <input id="approveAt" type="time" value="19:05" />
        </div>
      </div>
      <button class="primary" style="width:100%;" onclick="approveReel()">Approve & Queue Reel</button>
      <div id="approveMsg" style="font-size:12px;margin-top:8px;color:var(--accent-2);white-space:pre-wrap;"></div>
    </div>

    <div class="card">
      <h3>Version History</h3>
      <div id="historyList" class="history-list"></div>
    </div>
  </div>

  <!-- RIGHT: Scenes, Redo, Caption, Contact Sheet -->
  <div>
    <div class="card">
      <h3>
        <span>Instagram Caption</span>
        <button onclick="redoCaption()">Redo Caption (AI)</button>
      </h3>
      <textarea id="captionBox" rows="4" style="width:100%;margin-bottom:8px;"></textarea>
      <div style="display:flex;gap:8px;align-items:center;">
        <input id="captionInstr" placeholder="Optional caption instruction (e.g. shorter, stronger hook)..." style="flex:1;" />
        <button onclick="saveCaption()">Save Caption</button>
      </div>
    </div>

    <div class="card">
      <h3>
        <span>Scenes (Edit or Redo Any Single Scene)</span>
        <span id="sceneSummary" style="font-weight:500;"></span>
      </h3>
      <div id="scenesContainer"></div>
    </div>

    <div class="card">
      <h3>Scene Contact Sheet</h3>
      <img id="contactSheet" class="contact-sheet" alt="Contact sheet" />
    </div>
  </div>
</div>

<!-- Create from Prompt modal -->
<div id="createModal" class="create-modal">
  <div class="create-box">
    <h3 style="margin-top:0;color:var(--accent);letter-spacing:0.08em;text-transform:uppercase;font-size:13px;">Create Reel from Prompt</h3>
    <div class="field" style="margin-bottom:10px;">
      <label>Detailed Prompt</label>
      <textarea id="newPrompt" rows="5" placeholder="Describe the topic, key facts/numbers, target audience, angle, and CTA..."></textarea>
    </div>
    <div class="scene-grid">
      <div class="field">
        <label>Brand</label>
        <select id="newBrand"></select>
      </div>
      <div class="field">
        <label>Number of Scenes</label>
        <input id="newScenes" type="number" min="3" max="7" value="5" />
      </div>
      <div class="field full">
        <label>Optional Background Image Path (on this machine)</label>
        <input id="newBg" placeholder="e.g. inbox/magnific_construction-site_UPqSs7twny.png" />
      </div>
    </div>
    <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:14px;">
      <button onclick="closeCreate()">Cancel</button>
      <button class="primary" onclick="createFromPrompt()">Generate & Render</button>
    </div>
  </div>
</div>

<script>
const INITIAL_REEL = __INITIAL_REEL__;
let currentReelId = null;
let currentSpec = null;
let availableIcons = [];
let availableTypes = ["hero_hook","stat_showcase","icon_list","step_timeline","comparison","bento_grid","cta_outro"];
let pollTimer = null;

function esc(s) {
  return String(s ?? "").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
}

function showStatus(kind, msg) {
  const bar = document.getElementById("statusBar");
  bar.className = "status-bar show " + kind;
  bar.textContent = msg;
}
function hideStatus() {
  document.getElementById("statusBar").className = "status-bar";
}

function toggleSafeZones(on) {
  document.getElementById("safeOverlay").classList.toggle("on", on);
}

function updateScheduleFields() {
  const m = document.getElementById("approveMode").value;
  document.getElementById("schedDateWrap").style.display = m === "at" ? "block" : "none";
  document.getElementById("schedTimeWrap").style.display = m === "at" ? "block" : "none";
}

async function api(url, opts={}) {
  const r = await fetch(url, {
    headers: {"Content-Type": "application/json"},
    ...opts
  });
  const data = await r.json();
  if (!r.ok) throw new Error(data.error || ("HTTP " + r.status));
  return data;
}

async function init() {
  const meta = await api("/api/meta");
  availableIcons = meta.icons;
  availableTypes = meta.scene_types;

  const acctSel = document.getElementById("approveAccount");
  acctSel.innerHTML = meta.accounts.map(a => `<option value="${esc(a)}">${esc(a)}</option>`).join("");
  const brandSel = document.getElementById("newBrand");
  brandSel.innerHTML = meta.brands.map(b => `<option value="${esc(b)}">${esc(b)}</option>`).join("");

  await refreshList(INITIAL_REEL);
}

async function refreshList(preferId) {
  const data = await api("/api/reels");
  const sel = document.getElementById("reelSelect");
  if (!data.reels.length) {
    sel.innerHTML = `<option value="">(no reels yet)</option>`;
    return;
  }
  sel.innerHTML = data.reels.map(r =>
    `<option value="${esc(r.id)}">${esc(r.id)} — ${esc(r.title)} (${r.duration_sec}s)</option>`
  ).join("");
  const target = (preferId && data.reels.some(r => r.id === preferId)) ? preferId : data.reels[0].id;
  sel.value = target;
  await selectReel(target);
}

async function selectReel(id) {
  if (!id) return;
  currentReelId = id;
  const data = await api(`/api/reels/${encodeURIComponent(id)}`);
  currentSpec = data.spec;
  renderSpec(data);
  startPolling();
}

function renderSpec(data) {
  const spec = data.spec;
  const totalSec = spec.scenes.reduce((a,s) => a + Number(s.durationSec || 3.5), 0).toFixed(1);
  document.getElementById("reelMeta").textContent = `${totalSec}s · ${spec.scenes.length} scenes`;
  document.getElementById("sceneSummary").textContent = `${spec.title}`;
  document.getElementById("captionBox").value = spec.caption || "";

  const bust = Date.now();
  const vid = document.getElementById("videoPlayer");
  if (data.rendered) {
    vid.src = `/api/reels/${encodeURIComponent(spec.id)}/video?t=${bust}`;
    document.getElementById("downloadLink").href = `/api/reels/${encodeURIComponent(spec.id)}/video?download=1`;
    document.getElementById("downloadLink").style.display = "inline";
  } else {
    vid.removeAttribute("src");
    document.getElementById("downloadLink").style.display = "none";
  }
  const sheet = document.getElementById("contactSheet");
  if (data.has_contact_sheet) {
    sheet.src = `/api/reels/${encodeURIComponent(spec.id)}/contact-sheet?t=${bust}`;
    sheet.style.display = "block";
  } else {
    sheet.style.display = "none";
  }

  const cont = document.getElementById("scenesContainer");
  cont.innerHTML = spec.scenes.map((s, i) => `
    <div class="scene-card" id="scene-${i}">
      <div class="scene-head">
        <div>
          <span class="pill">Scene ${i+1}</span>
          <span class="pill teal" style="margin-left:6px;">${esc(s.type)}</span>
        </div>
        <div style="display:flex;gap:6px;align-items:center;">
          <button onclick="saveScene(${i})">Save & Re-render</button>
        </div>
      </div>
      <div class="scene-grid">
        <div class="field">
          <label>Template Type</label>
          <select id="sc-type-${i}">
            ${availableTypes.map(t => `<option value="${t}" ${s.type===t?'selected':''}>${t}</option>`).join("")}
          </select>
        </div>
        <div class="field">
          <label>Background</label>
          <select id="sc-bg-${i}">
            ${["blueprint","beams","photo"].map(b => `<option value="${b}" ${s.background===b?'selected':''}>${b}</option>`).join("")}
          </select>
        </div>
        <div class="field">
          <label>Duration (sec)</label>
          <input id="sc-dur-${i}" type="number" step="0.2" min="2" max="8" value="${esc(s.durationSec)}" />
        </div>
        <div class="field">
          <label>Icon (Lucide)</label>
          <select id="sc-icon-${i}">
            ${availableIcons.map(ic => `<option value="${ic}" ${s.icon===ic?'selected':''}>${ic}</option>`).join("")}
          </select>
        </div>
        <div class="field full">
          <label>Eyebrow</label>
          <input id="sc-eye-${i}" value="${esc(s.eyebrow || '')}" />
        </div>
        <div class="field full">
          <label>Headline</label>
          <input id="sc-head-${i}" value="${esc(s.headline || '')}" />
        </div>
        <div class="field full">
          <label>Subheadline</label>
          <input id="sc-sub-${i}" value="${esc(s.subheadline || '')}" />
        </div>
        ${s.items || s.steps || s.left || s.right || s.type === "stat_showcase" ? `
        <div class="field full">
          <label>Advanced Scene JSON (items / steps / stat / comparison)</label>
          <textarea id="sc-json-${i}" rows="4" style="font-family:monospace;font-size:11px;">${esc(JSON.stringify(extractExtra(s), null, 2))}</textarea>
        </div>` : ""}
      </div>
      <div class="redo-row">
        <input id="redo-in-${i}" placeholder="AI Redo Scene ${i+1}: e.g. 'make headline punchier', 'switch to comparison layout', 'use shield-check icon'..." />
        <button class="primary" onclick="redoScene(${i})">Redo Scene ${i+1}</button>
      </div>
    </div>
  `).join("");

  const hist = document.getElementById("historyList");
  if (!data.history.length) {
    hist.innerHTML = `<div style="color:var(--muted);font-size:12px;">No previous versions yet.</div>`;
  } else {
    hist.innerHTML = data.history.map(h => `
      <div class="history-item">
        <span><b>v${h.version}</b> · ${esc(h.note || h.saved_at)}</span>
        <button style="padding:4px 8px;font-size:11px;" onclick="revertTo('${esc(h.file)}')">Restore</button>
      </div>
    `).join("");
  }
}

function extractExtra(s) {
  const skip = new Set(["id","type","durationSec","background","eyebrow","headline","subheadline","icon"]);
  const o = {};
  for (const [k,v] of Object.entries(s)) { if (!skip.has(k)) o[k] = v; }
  return o;
}

async function saveScene(i) {
  const patch = {
    type: document.getElementById(`sc-type-${i}`).value,
    background: document.getElementById(`sc-bg-${i}`).value,
    durationSec: Number(document.getElementById(`sc-dur-${i}`).value),
    icon: document.getElementById(`sc-icon-${i}`).value,
    eyebrow: document.getElementById(`sc-eye-${i}`).value,
    headline: document.getElementById(`sc-head-${i}`).value,
    subheadline: document.getElementById(`sc-sub-${i}`).value,
  };
  const extraEl = document.getElementById(`sc-json-${i}`);
  if (extraEl) {
    try {
      Object.assign(patch, JSON.parse(extraEl.value));
    } catch (e) {
      return showStatus("error", `Invalid JSON in scene ${i+1}: ${e.message}`);
    }
  }
  try {
    showStatus("rendering", `Saving scene ${i+1} & starting re-render...`);
    await api(`/api/reels/${encodeURIComponent(currentReelId)}/scene/${i}`, {
      method: "PUT",
      body: JSON.stringify({ patch, render: true })
    });
    startPolling();
  } catch (e) { showStatus("error", e.message); }
}

async function redoScene(i) {
  const instr = document.getElementById(`redo-in-${i}`).value.trim();
  if (!instr) return showStatus("error", "Type what you want changed for this scene.");
  try {
    showStatus("rendering", `AI regenerating scene ${i+1}...`);
    await api(`/api/reels/${encodeURIComponent(currentReelId)}/scene/${i}/redo`, {
      method: "POST",
      body: JSON.stringify({ instruction: instr, render: true })
    });
    await selectReel(currentReelId);
    showStatus("rendering", `Scene ${i+1} updated — rendering MP4...`);
    startPolling();
  } catch (e) { showStatus("error", e.message); }
}

async function saveCaption() {
  try {
    await api(`/api/reels/${encodeURIComponent(currentReelId)}/caption`, {
      method: "PUT",
      body: JSON.stringify({ caption: document.getElementById("captionBox").value })
    });
    showStatus("done", "Caption saved.");
  } catch (e) { showStatus("error", e.message); }
}

async function redoCaption() {
  try {
    showStatus("rendering", "Regenerating caption...");
    const res = await api(`/api/reels/${encodeURIComponent(currentReelId)}/caption/redo`, {
      method: "POST",
      body: JSON.stringify({ instruction: document.getElementById("captionInstr").value.trim() })
    });
    document.getElementById("captionBox").value = res.caption;
    showStatus("done", "Caption regenerated.");
  } catch (e) { showStatus("error", e.message); }
}

async function triggerRender() {
  try {
    showStatus("rendering", "Rendering Reel...");
    await api(`/api/reels/${encodeURIComponent(currentReelId)}/render`, { method: "POST" });
    startPolling();
  } catch (e) { showStatus("error", e.message); }
}

async function undoReel() {
  try {
    showStatus("rendering", "Reverting to previous version & re-rendering...");
    await api(`/api/reels/${encodeURIComponent(currentReelId)}/undo`, { method: "POST" });
    await selectReel(currentReelId);
    startPolling();
  } catch (e) { showStatus("error", e.message); }
}

async function revertTo(file) {
  try {
    showStatus("rendering", `Restoring ${file} & re-rendering...`);
    await api(`/api/reels/${encodeURIComponent(currentReelId)}/revert`, {
      method: "POST",
      body: JSON.stringify({ file })
    });
    await selectReel(currentReelId);
    startPolling();
  } catch (e) { showStatus("error", e.message); }
}

async function approveReel() {
  try {
    const res = await api(`/api/reels/${encodeURIComponent(currentReelId)}/approve`, {
      method: "POST",
      body: JSON.stringify({
        account: document.getElementById("approveAccount").value,
        mode: document.getElementById("approveMode").value,
        date: document.getElementById("approveDate").value || null,
        at: document.getElementById("approveAt").value || null,
      })
    });
    document.getElementById("approveMsg").textContent = res.output;
    showStatus("done", "Reel sent to publisher!");
  } catch (e) {
    document.getElementById("approveMsg").textContent = "";
    showStatus("error", e.message);
  }
}

function openCreate() { document.getElementById("createModal").classList.add("open"); }
function closeCreate() { document.getElementById("createModal").classList.remove("open"); }

async function createFromPrompt() {
  const prompt = document.getElementById("newPrompt").value.trim();
  if (!prompt) return showStatus("error", "Enter a prompt first.");
  closeCreate();
  try {
    showStatus("rendering", "Planning storyboard with AI...");
    const res = await api("/api/reels", {
      method: "POST",
      body: JSON.stringify({
        prompt,
        brand: document.getElementById("newBrand").value,
        scenes: Number(document.getElementById("newScenes").value || 5),
        bg: document.getElementById("newBg").value.trim() || null,
      })
    });
    await refreshList(res.id);
    showStatus("rendering", "Storyboard created — rendering Reel...");
    startPolling();
  } catch (e) { showStatus("error", e.message); }
}

function startPolling() {
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = setInterval(async () => {
    if (!currentReelId) return;
    try {
      const st = await api(`/api/reels/${encodeURIComponent(currentReelId)}/status`);
      if (st.status === "rendering") {
        showStatus("rendering", st.message || "Rendering...");
      } else if (st.status === "done") {
        clearInterval(pollTimer);
        pollTimer = null;
        showStatus("done", "Render complete! Preview updated.");
        const data = await api(`/api/reels/${encodeURIComponent(currentReelId)}`);
        renderSpec(data);
      } else if (st.status === "error") {
        clearInterval(pollTimer);
        pollTimer = null;
        showStatus("error", st.message || "Render failed");
      }
    } catch (_) {}
  }, 1500);
}

init().catch(e => showStatus("error", e.message));
</script>
</body>
</html>
"""


@app.get("/")
def index():
    initial = request.args.get("reel") or app.config.get("INITIAL_REEL") or ""
    page = HTML.replace("__INITIAL_REEL__", json_escape(initial))
    return Response(page, mimetype="text/html")


def json_escape(s: str) -> str:
    import json
    return json.dumps(s)


@app.get("/api/meta")
def api_meta():
    try:
        accts = sorted(load_accounts().keys())
    except SystemExit:
        accts = []
    return jsonify({
        "brands": ig_reel.list_brands(),
        "accounts": accts,
        "icons": ig_reel.AVAILABLE_ICONS,
        "scene_types": list(ig_reel.SCENE_TYPES),
    })


@app.get("/api/reels")
def api_reels():
    return jsonify({"reels": ig_reel.list_reels()})


@app.post("/api/reels")
def api_create_reel():
    body = request.get_json(force=True) or {}
    prompt = (body.get("prompt") or "").strip()
    if not prompt:
        return jsonify({"error": "prompt required"}), 400
    try:
        spec = ig_reel.generate_spec_from_prompt(
            prompt=prompt,
            brand_id=body.get("brand") or "constructief",
            bg_image=body.get("bg") or None,
            target_scenes=int(body.get("scenes") or 5),
        )
        _render_async(spec["id"])
        return jsonify({"id": spec["id"], "spec": spec})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.get("/api/reels/<reel_id>")
def api_get_reel(reel_id):
    try:
        spec = ig_reel.load_spec(reel_id)
        return jsonify({
            "spec": spec,
            "rendered": ig_reel.output_mp4(reel_id).exists(),
            "has_contact_sheet": ig_reel.contact_sheet_path(reel_id).exists(),
            "history": ig_reel.list_history(reel_id),
            "render_state": _get_render_state(reel_id),
        })
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404


@app.get("/api/reels/<reel_id>/status")
def api_status(reel_id):
    return jsonify(_get_render_state(reel_id))


@app.get("/api/reels/<reel_id>/video")
def api_video(reel_id):
    mp4 = ig_reel.output_mp4(reel_id)
    if not mp4.exists():
        return jsonify({"error": "not rendered yet"}), 404
    as_dl = request.args.get("download") == "1"
    return send_file(mp4, mimetype="video/mp4", as_attachment=as_dl,
                     download_name=f"{reel_id}.mp4", conditional=True)


@app.get("/api/reels/<reel_id>/contact-sheet")
def api_contact_sheet(reel_id):
    jpg = ig_reel.contact_sheet_path(reel_id)
    if not jpg.exists():
        return jsonify({"error": "contact sheet not found"}), 404
    return send_file(jpg, mimetype="image/jpeg")


@app.put("/api/reels/<reel_id>/scene/<int:idx>")
def api_update_scene(reel_id, idx):
    body = request.get_json(force=True) or {}
    try:
        spec = ig_reel.update_scene_direct(reel_id, idx, body.get("patch") or {})
        if body.get("render", True):
            _render_async(reel_id)
        return jsonify({"spec": spec})
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.post("/api/reels/<reel_id>/scene/<int:idx>/redo")
def api_redo_scene(reel_id, idx):
    body = request.get_json(force=True) or {}
    instr = (body.get("instruction") or "").strip()
    if not instr:
        return jsonify({"error": "instruction required"}), 400
    try:
        spec = ig_reel.redo_scene(reel_id, idx, instr)
        if body.get("render", True):
            _render_async(reel_id)
        return jsonify({"spec": spec})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.put("/api/reels/<reel_id>/caption")
def api_save_caption(reel_id):
    body = request.get_json(force=True) or {}
    try:
        spec = ig_reel.load_spec(reel_id)
        spec["caption"] = (body.get("caption") or "").strip()
        ig_reel.save_spec(reel_id, spec, snapshot_note="before manual caption edit")
        return jsonify({"caption": spec["caption"]})
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.post("/api/reels/<reel_id>/caption/redo")
def api_redo_caption(reel_id):
    body = request.get_json(force=True) or {}
    try:
        spec = ig_reel.redo_caption(reel_id, body.get("instruction") or "")
        return jsonify({"caption": spec["caption"], "hashtags": spec.get("hashtags", [])})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.post("/api/reels/<reel_id>/render")
def api_render(reel_id):
    started = _render_async(reel_id)
    return jsonify({"started": started, "status": _get_render_state(reel_id)})


@app.post("/api/reels/<reel_id>/undo")
def api_undo(reel_id):
    try:
        spec = ig_reel.undo_spec(reel_id)
        _render_async(reel_id)
        return jsonify({"spec": spec})
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.post("/api/reels/<reel_id>/revert")
def api_revert(reel_id):
    body = request.get_json(force=True) or {}
    try:
        spec = ig_reel.revert_to_version(reel_id, body["file"])
        _render_async(reel_id)
        return jsonify({"spec": spec})
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.post("/api/reels/<reel_id>/approve")
def api_approve(reel_id):
    body = request.get_json(force=True) or {}
    try:
        out = ig_reel.approve_reel(
            reel_id,
            account=body.get("account") or None,
            mode=body.get("mode") or "draft",
            date_str=body.get("date") or None,
            at=body.get("at") or None,
        )
        return jsonify({"ok": True, "output": out})
    except Exception as e:
        return jsonify({"error": str(e)}), 400


def main(argv=None):
    p = argparse.ArgumentParser(description="Local Reel preview & redo UI")
    p.add_argument("reel_id", nargs="?", default="")
    p.add_argument("--port", type=int, default=int(os.environ.get("IG_PREVIEW_PORT", "8765")))
    p.add_argument("--no-browser", action="store_true")
    args = p.parse_args(argv)

    app.config["INITIAL_REEL"] = args.reel_id
    url = f"http://127.0.0.1:{args.port}/" + (f"?reel={args.reel_id}" if args.reel_id else "")
    log(f"IG Reel Preview UI running at {url}")
    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    app.run(host="127.0.0.1", port=args.port, threaded=True)


if __name__ == "__main__":
    main()

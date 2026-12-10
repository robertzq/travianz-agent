/* 世界态势图 v2 — 只读前端
   数据：data.js（当前快照）+ history.json（回放帧）
   功能：时间轴回放 / 调动轨迹 / 威胁热力 / 战略摘要 / 作战沙盘
*/
"use strict";

const D = window.DATA;
const $ = (s) => document.querySelector(s);
const sum = (a) => a.reduce((x, y) => x + y, 0);
const TZ = "Asia/Shanghai";
const fmtInt = (n) => Number(n).toLocaleString("zh-CN");
const fmtCN = (n) => {
  n = Number(n);
  if (n >= 1e8) return (n / 1e8).toFixed(2) + "亿";
  if (n >= 1e4) return (n / 1e4).toFixed(1) + "万";
  return fmtInt(n);
};
const hhmm = (ts) => new Date(ts * 1000).toLocaleTimeString("zh-CN",
  { timeZone: TZ, hour12: false, hour: "2-digit", minute: "2-digit" });
const md = (ts) => new Date(ts * 1000).toLocaleDateString("zh-CN",
  { timeZone: TZ, month: "2-digit", day: "2-digit" });
const esc = (s) => String(s == null ? "" : s).replace(/[&<>"]/g,
  (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const cleanName = (s) => String(s || "").replace(/[\u200b-\u200f\ufffd]/g, "").trim();

const MEMBERS = {
  7:  { c: "#4fd1c5", short: "本号",   tag: "本号" },
  11: { c: "#a78bfa", short: "zhazha", tag: "托管" },
  15: { c: "#f0b429", short: "lucky",  tag: "托管" },
  10: { c: "#52d68a", short: "鱼",     tag: "盟友" },
  23: { c: "#f472b6", short: "喵呀",   tag: "盟友" },
};
const CC = { rival: "#5b8def", neutral: "#8b9bb4", other: "#4a5a61",
             natar: "#e05a4e", gold: "#d8a850", goldSoft: "#f2c14e" };
const ALLY = new Set([7, 10, 11, 15, 23]);
const USER = Object.fromEntries((D.users || []).map((u) => [u.id, u]));

/* ------------------------------------------------------------------ 数据整理 */
const V = (D.villages || []).map((v) => {
  const u = D.units[String(v.id)] || { troops: [], natar: [], hero: 0 };
  return Object.assign({}, v, {
    home: sum(u.troops || []), nat: sum(u.natar || []), hero: u.hero || 0,
    inN: 0, outN: 0,
  });
});
const BY = new Map(V.map((v) => [v.id, v]));
for (const e of D.enforcement || []) {
  const a = BY.get(e.from), b = BY.get(e.to);
  if (a) a.outN += e.n;
  if (b) b.inN += e.n;
}
const VIDS = V.map((v) => v.id);
const NATAR = V.filter((v) => v.owner === 3);
const TREASURE = new Set((D.artefacts || []).filter((a) => a.type === 11 && a.owner === 3)
  .map((a) => a.vref));
const MYV = V.filter((v) => v.owner === 7);
const ALLYV = V.filter((v) => ALLY.has(v.owner));

/* 势力军力：本土 + 已派出增援 */
const stats = {};
for (const v of V) {
  if (!v.owner || v.owner === 3) continue;
  const s = stats[v.owner] || (stats[v.owner] = { home: 0, out: 0, villages: 0 });
  s.home += v.home; s.out += v.outN; s.villages += 1;
}
const POWER = Object.fromEntries((D.power || []).map(([id, n]) => [id, n]));
const power = (id) => (POWER[id] != null ? POWER[id] : (stats[id] ? stats[id].home + stats[id].out : 0));
const memberTroops = (id) => (BY.size ? V.filter((v) => v.owner === id)
  .reduce((a, v) => a + v.home + v.outN, 0) : 0);

/* ------------------------------------------------------------------ 时间轴状态 */
let FRAMES = [];
let ti = -1;                    // -1 = 现在
let timer = null;
let playing = false;

function stateOf(vid) {
  if (ti >= 0 && FRAMES[ti]) {
    const s = FRAMES[ti].st.get(vid);
    if (s) return s;
  }
  const v = BY.get(vid);
  return v ? { o: v.owner, p: v.pop, n: v.home + v.nat } : { o: 0, p: 0, n: 0 };
}

function buildFrames(hist) {
  if (!hist || !hist.base) return;
  const st = new Map();
  for (const row of hist.base.v || []) st.set(row[0], { o: row[1], p: row[2], n: row[3] });
  FRAMES = [{ t: hist.base.t, st: new Map(st) }];
  for (const f of hist.frames || []) {
    for (const row of f.c || []) st.set(row[0], { o: row[1], p: row[2], n: row[3] });
    FRAMES.push({ t: f.t, st: new Map(st) });
  }
}

async function loadHistory() {
  try {
    const r = await fetch("../history.json?v=" + D.now, { cache: "no-store" });
    if (!r.ok) throw new Error(r.status);
    buildFrames(await r.json());
  } catch (e) {
    console.warn("history unavailable:", e);
  }
  setupTimeline();
}

/* ------------------------------------------------------------------ 地图 */
const canvas = $("#map");
const ctx = canvas.getContext("2d");
const wrap = $("#mapWrap");
let W = 900, H = 700, DPR = 1;
const view = { s: 3, tx: 0, ty: 0 };
let userMoved = false;
let hoverVid = null, selectedVid = null;

const TCOL = { ".": "#091412", "0": "#0b1714", "1": "#0d1c17", "2": "#0b1813",
  "3": "#0e1d18", "4": "#0c1914", "5": "#0f1e19", "6": "#0c1a15",
  "7": "#0d1b16", "8": "#0a1612" };
const OASES = [];
const terr = document.createElement("canvas");
terr.width = 201; terr.height = 201;
const tctx = terr.getContext("2d");
(function paintTerrain() {
  for (let gy = 0; gy < 201; gy++) {
    const row = (D.terrain && D.terrain[gy]) || "";
    for (let gx = 0; gx < 201; gx++) {
      const ch = row[gx] || ".";
      if (ch === "O" || ch === "P") {
        OASES.push({ x: gx - 100, y: gy - 100, big: ch === "P" });
        tctx.fillStyle = ch === "P" ? "#16362a" : "#123026";
      } else {
        tctx.fillStyle = TCOL[ch] || TCOL["."];
      }
      tctx.fillRect(gx, gy, 1, 1);
    }
  }
})();

const wx = (x) => view.tx + (x + 100.5) * view.s;
const wy = (y) => view.ty + (y + 100.5) * view.s;

function resize() {
  const r = wrap.getBoundingClientRect();
  W = Math.max(300, r.width); H = Math.max(300, r.height);
  DPR = Math.min(2, window.devicePixelRatio || 1);
  canvas.width = Math.round(W * DPR); canvas.height = Math.round(H * DPR);
  ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
  if (!userMoved) fit();
  draw();
}

function fit() {
  const pad = 26, padTop = 54, padBottom = 86;
  const s = Math.min((W - pad * 2) / 201, (H - padTop - padBottom) / 201);
  view.s = Math.max(1, s);
  view.tx = (W - 201 * view.s) / 2;
  view.ty = padTop + (H - padTop - padBottom - 201 * view.s) / 2;
  view.fitted = true;
}

const layers = { territory: true, natar: true, neighbors: true,
                 moves: true, ops: true, threat: true };

function draw() {
  if (!W) return;
  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = "#071012";
  ctx.fillRect(0, 0, W, H);

  // 地形
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(terr, view.tx, view.ty, 201 * view.s, 201 * view.s);

  // 20 格网格
  ctx.strokeStyle = "rgba(120,190,180,.05)";
  ctx.lineWidth = 1;
  for (let g = -100; g <= 100; g += 20) {
    ctx.beginPath(); ctx.moveTo(wx(g), wy(-100)); ctx.lineTo(wx(g), wy(100)); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(wx(-100), wy(g)); ctx.lineTo(wx(100), wy(g)); ctx.stroke();
  }

  if (layers.threat) drawThreat();
  if (layers.territory) drawTerritory();
  drawOases();
  if (layers.moves) drawTrails();
  if (layers.ops) drawOps();
  drawVillages();
  drawTarget();

  // 边界
  ctx.strokeStyle = "rgba(90,150,150,.18)";
  ctx.strokeRect(view.tx, view.ty, 201 * view.s, 201 * view.s);
}

function drawOases() {
  if (view.s < 7) return;
  const r = Math.max(1.4, view.s * 0.5);
  ctx.fillStyle = "rgba(90,214,180,.5)";
  for (const o of OASES) {
    ctx.beginPath();
    ctx.arc(wx(o.x), wy(o.y), o.big ? r * 1.4 : r, 0, 6.2832);
    ctx.fill();
  }
}

function drawTerritory() {
  const groups = {};
  for (const v of V) {
    const st = stateOf(v.id);
    if (!st.o || st.o === 3) continue;
    (groups[st.o] = groups[st.o] || []).push(v);
  }
  for (const oid in groups) {
    const isM = MEMBERS[oid];
    const col = isM ? isM.c : (Number(oid) === 8 || Number(oid) === 17 ? CC.rival : CC.other);
    for (const v of groups[oid]) {
      const st = stateOf(v.id);
      const r = Math.max(16, view.s * (5 + Math.sqrt(Math.max(1, st.p)) * 0.55));
      const g = ctx.createRadialGradient(wx(v.x), wy(v.y), 0, wx(v.x), wy(v.y), r);
      g.addColorStop(0, hexA(col, isM ? 0.12 : 0.07));
      g.addColorStop(1, hexA(col, 0));
      ctx.fillStyle = g;
      ctx.beginPath(); ctx.arc(wx(v.x), wy(v.y), r, 0, 6.2832); ctx.fill();
    }
  }
}

function drawThreat() {
  const t = D.threat;
  if (!t || !t.cells || !t.cells.length) return;
  const cell = t.cell || 10;
  for (const [cx, cy, w] of t.cells) {
    const x = wx(cx * cell - 100 + cell / 2), y = wy(cy * cell - 100 + cell / 2);
    const r = Math.max(18, view.s * cell * 1.15);
    const g = ctx.createRadialGradient(x, y, 0, x, y, r);
    g.addColorStop(0, "rgba(224,90,78," + (0.4 * w).toFixed(3) + ")");
    g.addColorStop(0.55, "rgba(190,60,60," + (0.15 * w).toFixed(3) + ")");
    g.addColorStop(1, "rgba(190,60,60,0)");
    ctx.fillStyle = g;
    ctx.beginPath(); ctx.arc(x, y, r, 0, 6.2832); ctx.fill();
  }
}

function drawTrails() {
  const now = D.now;
  // 已结算的攻击（最近 8 小时，渐隐）
  for (const t of D.trails || []) {
    const a = BY.get(t.from), b = BY.get(t.to);
    if (!a || !b) continue;
    const age = Math.max(0, now - t.t);
    const k = Math.max(0, 1 - age / (8 * 3600));
    if (k <= 0.02) continue;
    const hostile = t.toOwner != null && ALLY.has(t.toOwner);
    const col = hostile ? "224,90,78" : "120,150,170";
    ctx.strokeStyle = "rgba(" + col + "," + (0.1 + 0.35 * k).toFixed(3) + ")";
    ctx.lineWidth = 1 + (t.n > 20000 ? 1 : 0);
    curve(wx(a.x), wy(a.y), wx(b.x), wy(b.y), 0.12);
  }
  // 在途调动（会动）
  const t0 = performance.now() / 1000;
  ctx.setLineDash([4, 5]);
  ctx.lineDashOffset = -(t0 * 8) % 9;
  for (const m of D.movement || []) {
    const a = BY.get(m.from), b = BY.get(m.to);
    if (!a || !b) continue;
    const own = stateOf(a.id).o;
    const c = MEMBERS[own] ? MEMBERS[own].c : (own === 8 || own === 17 ? CC.rival : CC.neutral);
    ctx.strokeStyle = hexA(c, 0.6);
    ctx.lineWidth = 1.4;
    curve(wx(a.x), wy(a.y), wx(b.x), wy(b.y), 0.16);
  }
  ctx.setLineDash([]);
  ctx.lineDashOffset = 0;
}

function curve(x1, y1, x2, y2, bend) {
  const mx = (x1 + x2) / 2, my = (y1 + y2) / 2;
  const dx = x2 - x1, dy = y2 - y1;
  ctx.beginPath();
  ctx.moveTo(x1, y1);
  ctx.quadraticCurveTo(mx - dy * bend, my + dx * bend, x2, y2);
  ctx.stroke();
}

const OPS = D.ops && D.ops.jobs && D.ops.jobs.length ? D.ops : null;

function drawOps() {
  if (!OPS) return;
  const tgt = BY.get(OPS.target.vid);
  if (!tgt) return;
  const tx = wx(OPS.target.x), ty = wy(OPS.target.y);
  for (const j of OPS.jobs) {
    const c = j.side === "zz" ? MEMBERS[11].c : (j.side === "wj" ? CC.rival : MEMBERS[7].c);
    ctx.strokeStyle = hexA(c, j.sent ? 0.35 : 0.6);
    ctx.lineWidth = 1.6;
    ctx.setLineDash([6, 4]);
    curve(wx(j.fx), wy(j.fy), tx, ty, 0.1);
    ctx.setLineDash([]);
    ctx.fillStyle = hexA(c, 0.85);
    ctx.beginPath(); ctx.arc(wx(j.fx), wy(j.fy), 2.4, 0, 6.2832); ctx.fill();
  }
  // 目标
  const pulse = 0.5 + 0.5 * Math.sin(performance.now() / 420);
  ctx.strokeStyle = hexA(CC.natar, 0.35 + 0.25 * pulse);
  ctx.lineWidth = 1.4;
  ctx.beginPath(); ctx.arc(tx, ty, 10 + 3 * pulse, 0, 6.2832); ctx.stroke();
  ctx.fillStyle = CC.natar;
  ctx.beginPath(); ctx.arc(tx, ty, 3.4, 0, 6.2832); ctx.fill();

  const label = `${OPS.jobs.length} 路 · 守军 ${fmtCN(OPS.target.defenders)}`;
  ctx.font = "500 10px -apple-system,'PingFang SC',sans-serif";
  ctx.textAlign = "left"; ctx.textBaseline = "top";
  const tw = ctx.measureText(label).width;
  const lx = Math.min(W - tw - 18, tx + 14), ly = ty + 14;
  ctx.fillStyle = "rgba(6,14,16,.78)";
  ctx.fillRect(lx - 4, ly - 2, tw + 8, 16);
  ctx.fillStyle = "rgba(240,162,155,.95)";
  ctx.fillText(label, lx, ly);
}

function drawVillages() {
  const s = view.s;
  for (const v of V) {
    const st = stateOf(v.id);
    const o = st.o;
    if (!o) continue;
    const x = wx(v.x), y = wy(v.y);
    if (x < -20 || y < -20 || x > W + 20 || y > H + 20) continue;
    if (o === 3) {
      if (!layers.natar) continue;
      const n = st.n || 0;
      const r = Math.min(9, 2.6 + Math.log10(Math.max(10, n)) * 1.05);
      const tre = TREASURE.has(v.id);
      ctx.save();
      ctx.translate(x, y); ctx.rotate(Math.PI / 4);
      ctx.fillStyle = tre ? "rgba(216,168,80,.16)" : "rgba(224,90,78,.20)";
      ctx.strokeStyle = tre ? CC.goldSoft : CC.natar;
      ctx.lineWidth = tre ? 1.3 : 1;
      ctx.fillRect(-r, -r, r * 2, r * 2);
      ctx.strokeRect(-r, -r, r * 2, r * 2);
      ctx.restore();
      if (v.id === 201) {
        ctx.strokeStyle = "rgba(224,90,78,.55)";
        ctx.beginPath(); ctx.arc(x, y, r + 5, 0, 6.2832); ctx.stroke();
      }
      continue;
    }
    const m = MEMBERS[o];
    if (!m && !layers.neighbors) continue;
    const col = m ? m.c : (o === 8 || o === 17 ? CC.rival : CC.other);
    const rr = m ? Math.max(3.6, Math.min(10, 2.6 + Math.sqrt(st.p) / 8)) : 2.1;
    if (selectedVid === v.id) {
      ctx.strokeStyle = "rgba(255,255,255,.65)";
      ctx.lineWidth = 1;
      ctx.beginPath(); ctx.arc(x, y, rr + 4, 0, 6.2832); ctx.stroke();
    }
    ctx.fillStyle = hexA(col, m ? 0.92 : 0.55);
    ctx.beginPath(); ctx.arc(x, y, rr, 0, 6.2832); ctx.fill();
    if (m) {
      ctx.strokeStyle = "rgba(3,10,11,.55)";
      ctx.lineWidth = 1;
      ctx.stroke();
    }
    if (v.hero && m) {
      ctx.strokeStyle = "rgba(242,193,78,.9)";
      ctx.lineWidth = 1.2;
      ctx.beginPath(); ctx.arc(x, y, rr + 2.2, 0, 6.2832); ctx.stroke();
    }
    if (s >= 5.2 && (m || v.id === selectedVid)) {
      ctx.font = "500 9px -apple-system,'PingFang SC',sans-serif";
      ctx.textAlign = "center"; ctx.textBaseline = "top";
      ctx.fillStyle = m ? hexA(m.c, 0.9) : "rgba(180,200,205,.6)";
      ctx.fillText(cleanName(v.name), x, y + rr + 3);
    }
  }
}

function drawTarget() {
  if (!OPS) return;
  const v = BY.get(OPS.target.vid);
  if (!v) return;
  const x = wx(v.x), y = wy(v.y);
  if (view.s >= 4.2) {
    ctx.font = "600 10px -apple-system,'PingFang SC',sans-serif";
    ctx.textAlign = "center"; ctx.textBaseline = "bottom";
    ctx.fillStyle = "rgba(240,162,155,.95)";
    ctx.fillText("32331 · 守军 " + fmtCN(OPS.target.defenders), x, y - 14);
  }
}

function hexA(hex, a) {
  const n = parseInt(hex.replace("#", ""), 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
}

/* ------------------------------------------------------------------ 交互 */
let drag = null;
canvas.addEventListener("pointerdown", (e) => {
  drag = { x: e.clientX, y: e.clientY, tx: view.tx, ty: view.ty, moved: false };
  canvas.classList.add("dragging");
  canvas.setPointerCapture(e.pointerId);
});
canvas.addEventListener("pointermove", (e) => {
  if (drag) {
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
    view.tx = drag.tx + dx; view.ty = drag.ty + dy;
    userMoved = true;
    draw();
    return;
  }
  const rect = canvas.getBoundingClientRect();
  const mx = e.clientX - rect.left, my = e.clientY - rect.top;
  let best = null, bd = 11;
  for (const v of V) {
    if (v.owner !== 3 && !MEMBERS[v.owner] && !layers.neighbors) continue;
    const d = Math.hypot(wx(v.x) - mx, wy(v.y) - my);
    if (d < bd) { bd = d; best = v; }
  }
  hoverVid = best ? best.id : null;
  const tip = $("#tip");
  if (best) {
    const st = stateOf(best.id);
    tip.style.display = "block";
    tip.style.left = (wx(best.x)) + "px";
    tip.style.top = (wy(best.y) - 6) + "px";
    const who = best.owner === 3 ? "娜塔族" : (MEMBERS[best.owner] ? MEMBERS[best.owner].short : cleanName(best.user || "?"));
    tip.textContent = `${cleanName(best.name)} · ${who} · ${fmtCN(st.p)}人 · ${fmtCN(st.n)}兵`;
  } else tip.style.display = "none";
});
canvas.addEventListener("pointerup", (e) => {
  canvas.classList.remove("dragging");
  if (drag && !drag.moved) {
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left, my = e.clientY - rect.top;
    let best = null, bd = 12;
    for (const v of V) {
      const d = Math.hypot(wx(v.x) - mx, wy(v.y) - my);
      if (d < bd) { bd = d; best = v; }
    }
    selectedVid = best ? best.id : null;
    showInspect(selectedVid);
    draw();
  }
  drag = null;
});
canvas.addEventListener("pointerleave", () => { $("#tip").style.display = "none"; });
canvas.addEventListener("wheel", (e) => {
  e.preventDefault();
  const rect = canvas.getBoundingClientRect();
  const mx = e.clientX - rect.left, my = e.clientY - rect.top;
  const k = e.deltaY < 0 ? 1.14 : 1 / 1.14;
  const ns = Math.max(1, Math.min(14, view.s * k));
  const r = ns / view.s;
  view.tx = mx - (mx - view.tx) * r;
  view.ty = my - (my - view.ty) * r;
  view.s = ns; userMoved = true;
  draw();
}, { passive: false });

$("#zin").onclick = () => { userMoved = true; view.s = Math.min(14, view.s * 1.25); draw(); };
$("#zout").onclick = () => { userMoved = true; view.s = Math.max(1, view.s / 1.25); draw(); };
$("#zfit").onclick = () => { userMoved = false; fit(); draw(); };

for (const b of document.querySelectorAll("#layers button")) {
  b.onclick = () => {
    const k = b.dataset.layer;
    layers[k] = !layers[k];
    b.classList.toggle("on", layers[k]);
    draw();
  };
}

function showInspect(vid) {
  const box = $("#inspect");
  if (!vid || !BY.get(vid)) { box.hidden = true; return; }
  const v = BY.get(vid), st = stateOf(vid);
  const who = v.owner === 3 ? "娜塔族" : cleanName(v.user || "—");
  const tag = v.owner === 3 ? "非目标" : (MEMBERS[v.owner] ? MEMBERS[v.owner].tag : "邻邦");
  const dist = Math.hypot(v.x - 28, v.y - 6);
  box.hidden = false;
  box.innerHTML = `<button class="close">×</button>
    <h4>${esc(cleanName(v.name))} <span class="tag">${tag}</span></h4>
    <div class="m">${esc(who)} · ${v.x}|${v.y}</div>
    <div class="row"><span>人口</span><b>${fmtInt(st.p)}</b></div>
    <div class="row"><span>驻军</span><b>${fmtCN(st.n)}</b></div>
    <div class="row"><span>距新都</span><b>${dist.toFixed(0)} 格</b></div>`;
  box.querySelector(".close").onclick = () => { box.hidden = true; selectedVid = null; draw(); };
}

/* ------------------------------------------------------------------ 面板 */
function renderSummary() {
  const s = D.summary;
  const box = $("#summary");
  if (!s) { box.innerHTML = "<h3>战略摘要</h3><div class='m'>数据不足</div>"; return; }
  const cls = s.stance === "稳中偏强" ? "dot-good" : (s.stance === "势均力敌" ? "dot-warn" : "dot-bad");
  box.innerHTML = `<h3>战略摘要 <span class="note">规则生成 · 每小时</span></h3>
    <div class="stance"><b class="${cls}">${esc(s.stance)}</b>
      <span>我方阵营 ${fmtCN(s.ally)} vs 其他玩家 ${fmtCN(s.rival)} · ${s.ratio >= 100 ? ">100×" : s.ratio + "×"}</span></div>
    <div class="srow"><div class="k">主要压力</div><div class="v"><b>${esc(s.threatDir)}方向</b></div></div>
    <div class="srow"><div class="k">当前瓶颈</div><div class="v">${esc(s.bottleneck)}</div></div>
    <div class="srow"><div class="k">今日重点</div><div class="v">${esc(s.focus)}</div></div>`;
}

function renderPower() {
  const ids = [7, 11, 15, 10, 23, 8, 17, 12, 14]
    .map((id) => ({ id, n: power(id) }))
    .filter((x) => x.n > 0 || x.id === 7)
    .sort((a, b) => b.n - a.n)
    .slice(0, 6);
  const mx = Math.max(1, ...ids.map((x) => x.n));
  const d = (D.delta && D.delta.troops) || {};
  const rows = ids.map(({ id, n }) => {
    const u = USER[id] || {};
    const m = MEMBERS[id];
    const col = m ? m.c : (id === 8 || id === 17 ? CC.rival : CC.neutral);
    const tag = m ? m.tag : (id === 8 || id === 17 ? "非目标" : "邻邦");
    const dv = d[String(id)];
    let arrow = "";
    if (dv && dv[1] > 0) {
      const pct = (dv[0] - dv[1]) / dv[1] * 100;
      if (Math.abs(pct) >= 1) arrow = `<u class="${pct > 0 ? "up" : "down"}">${pct > 0 ? "▲" : "▼"}${Math.abs(pct).toFixed(0)}%</u>`;
    }
    const home = stats[id] ? stats[id].home : 0;
    return `<div class="prow">
      <div class="name"><i style="background:${col}"></i>${esc(m ? m.short : cleanName(u.name || "?"))}<em>${tag}</em></div>
      <div class="bar"><i style="width:${(home / mx * 100).toFixed(1)}%;background:${col}"></i>
        <i style="width:${((n - home) / mx * 100).toFixed(1)}%;background:${hexA(col, .28)}"></i></div>
      <div class="num">${fmtCN(n)}${arrow}</div></div>`;
  }).join("");
  const total = [7, 11, 15, 10, 23].reduce((a, id) => a + power(id), 0);
  const tr = (D.trend || []).slice(-7);
  let spark = "";
  if (tr.length >= 2) {
    const mx2 = Math.max(1, ...tr.map((d) => Math.max(d[1], d[2])));
    const line = (k, col) => tr.map((d, i) =>
      `${(i / (tr.length - 1) * 100).toFixed(1)},${(24 - d[k] / mx2 * 21).toFixed(1)}`).join(" ");
    spark = `<svg class="spark" viewBox="0 0 100 26" preserveAspectRatio="none">
      <polyline points="${line(1, "#4fd1c5")}" fill="none" stroke="#4fd1c5" stroke-width="1.2" opacity=".8"/>
      <polyline points="${line(2, "#5b8def")}" fill="none" stroke="#5b8def" stroke-width="1.2" opacity=".7"/>
    </svg>`;
  }
  $("#power").innerHTML = `<h3>势力军力 <span class="note">含驻外增援 · 24h 变化</span></h3>
    <div class="pp-head"><span>神圣牛马帝国 ${fmtCN(total)}</span></div>${rows}${spark}`;
}

function renderThreat() {
  const t = D.threat;
  const box = $("#threatCard");
  if (!t || !t.exposure) { box.innerHTML = "<h3>威胁热力</h3><div class='m'>无敌方兵力</div>"; return; }
  const mx = Math.max(1, ...t.exposure.map((e) => e.score));
  const rows = t.exposure.slice(0, 4).map((e) => `<div class="threat-row">
      <div class="nm">${esc(e.name)}<span style="color:var(--dim2)">${e.dir}</span></div>
      <div class="bar"><i style="width:${(e.score / mx * 100).toFixed(0)}%"></i></div>
      <b>${fmtCN(e.score)}</b></div>`).join("");
  const tdir = D.summary ? D.summary.threatDir : "—";
  $("#threatCard").innerHTML = `<h3>兵力热力 <span class="note">25 格内加权 · 含友军</span></h3>
    <div class="op-sub">主要压力来自 <b style="color:var(--red)">${esc(tdir)}</b>，热区越红兵力越密</div>
    ${rows}`;
}

function opCountdown(dep, now) {
  const s = Math.max(0, dep - now);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = Math.floor(s % 60);
  return (h ? h + ":" : "") + String(m).padStart(2, "0") + ":" + String(x).padStart(2, "0");
}

function renderOps() {
  const box = $("#ops");
  if (!OPS) { box.innerHTML = "<h3>作战沙盘</h3><div class='m' style='color:var(--dim2)'>当前没有排定行动</div>"; return; }
  const now = Date.now() / 1000;
  const arr = Math.max(...OPS.jobs.map((j) => Date.parse(j.dep) / 1000 + j.mins * 60));
  const jobs = [...OPS.jobs].sort((a, b) => Date.parse(a.dep) - Date.parse(b.dep));
  const rows = jobs.map((j) => {
    const dep = Date.parse(j.dep) / 1000;
    const c = j.side === "zz" ? MEMBERS[11].c : (j.side === "wj" ? CC.rival : MEMBERS[7].c);
    const done = j.sent || now > dep;
    return `<div class="op-row">
      <div class="sw" style="background:${c}"></div>
      <div class="nm">${esc(j.from)}<em>${j.hero ? "英雄" : ""}</em><br>
        <span style="color:var(--dim2);font-size:10px">${esc(j.troops)}</span></div>
      <div class="cd ${done ? "sent" : ""}">${done ? "已发" : "发车 " + opCountdown(dep, now)}</div>
    </div>`;
  }).join("");
  const left = arr - now;
  $("#ops").innerHTML = `<h3>作战沙盘 <span class="note">${hhmm(arr)} 到齐</span></h3>
    <div class="op-head"><b>联合攻坚 ${esc(cleanName((BY.get(OPS.target.vid) || {}).name || "目标"))}</b>
      <span class="cd">${left > 0 ? "T-" + opCountdown(arr, now) : "已到齐"}</span></div>
    <div class="op-sub">目标 ${OPS.target.x}|${OPS.target.y} · 守军 ${fmtCN(OPS.target.defenders)}</div>
    ${rows}`;
}

function renderNatar() {
  const n = NATAR.length;
  let tot = 0;
  for (const v of NATAR) tot += (D.units[String(v.id)] || {}).natar ? sum(D.units[String(v.id)].natar) : 0;
  const daily = (D.natarDaily || []).slice(-14);
  const mx = Math.max(1, ...daily.map((d) => d[1]));
  const pts = daily.map((d, i) => {
    const x = daily.length > 1 ? i / (daily.length - 1) * 100 : 0;
    return `${x.toFixed(1)},${(26 - d[1] / mx * 22).toFixed(1)}`;
  }).join(" ");
  $("#natar").innerHTML = `<h3>娜塔族 <span class="note">${daily.length ? "近 14 天出兵" : ""}</span></h3>
    <div class="n3">
      <div><b>${n}</b><span>据点</span></div>
      <div><b>${fmtCN(tot)}</b><span>守军</span></div>
      <div><b>${TREASURE.size}</b><span>图纸宝库</span></div>
    </div>
    <svg class="spark" viewBox="0 0 100 28" preserveAspectRatio="none">
      <polyline points="${pts}" fill="none" stroke="#e05a4e" stroke-width="1.4" opacity=".7"/>
    </svg>`;
}

function renderWonder() {
  const w = D.myww;
  if (!w) { $("#wonder").innerHTML = "<h3>世界奇迹</h3>"; return; }
  const building = (D.ww || []).find((x) => x.vref === w.vref);
  const lvl = w.level;
  $("#wonder").innerHTML = `<h3>世界奇迹 · 新都 <span class="note">${building ? "建造中 Lv" + building.level : "等待资源"} · 28|6</span></h3>
    <div class="ww">
      <div class="ring" style="--p:${lvl}"><b>${lvl}</b></div>
      <div class="ww-copy">
        <div class="t">奇迹等级 <em>${lvl} / 100</em></div>
        <div class="m">${building ? "正在升 Lv" + building.level : "下一级待备料"} · 城防 20</div>
        <div class="ww-bar"><i style="width:${lvl}%"></i></div>
      </div>
      <div class="ww-side"><b>${fmtCN(troopsOf(19023))}</b>驻军</div>
    </div>`;
}

function troopsOf(vid) {
  const v = BY.get(vid);
  return v ? v.home + v.inN : 0;
}

function renderStats() {
  const pop = MYV.reduce((a, v) => a + v.pop, 0);
  const tr = MYV.reduce((a, v) => a + v.home + v.inN, 0);
  const dv = (D.delta && D.delta.villages && D.delta.villages["7"]) || null;
  const dvtxt = dv && dv[0] !== dv[1] ? ` <u class="${dv[0] > dv[1] ? "up" : "down"}">${dv[0] - dv[1] > 0 ? "+" : ""}${dv[0] - dv[1]}</u>` : "";
  $("#wstats").innerHTML =
    `<div><b>${MYV.length}${dvtxt}</b>我方村庄</div>
     <div><b>${fmtInt(pop)}</b>人口</div>
     <div><b>${fmtCN(tr)}</b>驻军</div>
     <div><b>${fmtInt(D.gold || 0)}</b>金币</div>`;
}

function renderLegend() {
  const nb = new Set(V.filter((v) => v.owner && v.owner !== 3 && !ALLY.has(v.owner) && USER[v.owner])
    .map((v) => v.owner)).size;
  const members = Object.keys(MEMBERS).map((id) => {
    const n = V.filter((v) => v.owner === Number(id)).length;
    return `<span><i style="background:${MEMBERS[id].c}"></i>${MEMBERS[id].short}<b>${n}</b></span>`;
  }).join("");
  $("#legend").innerHTML =
    `<span><i style="background:#e05a4e"></i>娜塔族<b>${NATAR.length}</b></span>
     <span><i style="background:#f2c14e"></i>图纸宝库<b>${TREASURE.size}</b></span>
     <span><i style="background:#5b8def"></i>邻邦<b>${nb}</b></span>
     <div class="sep"></div>${members}`;
}

function renderTicker() {
  const items = (D.feed || []).slice(0, 5);
  const pretty = (s) => esc(cleanName(s))
    .replace(/\s+attacks\s+/gi, " 攻击 ")
    .replace(/\s+scouts\s+/gi, " 侦察 ")
    .replace(/\s+reinforcement\s+/gi, " 增援 ")
    .replace(/\s+send resources to\s+/gi, " 运粮至 ")
    .replace(/WW Buildingplan/g, "图纸宝库")
    .replace(/WW village/g, "娜塔族据点");
  $("#ticker").innerHTML = `<span class="tk-label">最近动态</span>` + items.map((f) =>
    `<span class="tk-item"><time>${hhmm(f.t)}</time><b>${pretty(f.topic)}</b></span>`).join("");
}

/* ------------------------------------------------------------------ 时间轴 */
function setupTimeline() {
  const tl = $("#timeline");
  if (!FRAMES.length) { tl.classList.add("empty"); return; }
  tl.classList.remove("empty");
  ti = FRAMES.length - 1;
  const sl = $("#tslider");
  sl.min = 0; sl.max = FRAMES.length - 1; sl.value = ti;
  sl.oninput = () => { stopPlay(); setFrame(Number(sl.value)); };
  $("#play").onclick = () => (playing ? stopPlay() : startPlay());
  $("#tnow").onclick = () => { stopPlay(); setFrame(FRAMES.length - 1); };
  updateTimelineLabel();
}

function setFrame(i) {
  ti = Math.max(0, Math.min(FRAMES.length - 1, i));
  $("#tslider").value = ti;
  updateTimelineLabel();
  draw();
}

function updateTimelineLabel() {
  if (!FRAMES.length) return;
  const last = ti === FRAMES.length - 1;
  const f = FRAMES[ti];
  $("#tlabel").textContent = last ? "现在" : "回放 " + md(f.t) + " " + hhmm(f.t);
  const spanH = (FRAMES[FRAMES.length - 1].t - FRAMES[0].t) / 3600;
  const hours = ((FRAMES[FRAMES.length - 1].t - f.t) / 3600).toFixed(0);
  const tip = spanH < 23.5 ? ` · 从 ${hhmm(FRAMES[0].t)} 起积累` : "";
  $("#tspan").textContent = (last ? `共 ${FRAMES.length} 帧` : `${hours} 小时前 · 共 ${FRAMES.length} 帧`) + tip;
}

function startPlay() {
  playing = true;
  $("#play").textContent = "❚";
  if (ti >= FRAMES.length - 1) setFrame(0);
  timer = setInterval(() => {
    if (ti >= FRAMES.length - 1) { stopPlay(); return; }
    setFrame(ti + 1);
  }, 650);
}

function stopPlay() {
  playing = false;
  $("#play").textContent = "▶";
  if (timer) clearInterval(timer);
  timer = null;
}

/* ------------------------------------------------------------------ 时钟 */
function tick() {
  const d = new Date();
  $("#clock").textContent = d.toLocaleString("zh-CN", {
    timeZone: TZ, hour12: false, month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit",
  });
  if (D.ops) renderOps();
}

/* ------------------------------------------------------------------ 启动 */
function boot() {
  $("#gold").textContent = fmtInt(D.gold || 0);
  $("#mapTag").textContent = `${ALLYV.length} 个据点`;
  $("#mapSub").textContent =
    `201 座村庄 · 娜塔族 ${NATAR.length} · 快照 ${md(D.now)} ${hhmm(D.now)}` +
    (D.summary ? " · " + D.summary.stance : "");
  renderSummary(); renderOps(); renderPower(); renderThreat();
  renderNatar(); renderWonder(); renderTicker(); renderLegend(); renderStats();
  resize();
  loadHistory();
  tick();
  setInterval(tick, 1000);
  window.addEventListener("resize", resize);
}

boot();

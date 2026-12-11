/* 世界态势图 v2 — 只读前端
   数据：data.js（当前快照）
   功能：调动轨迹 / 威胁热力 / 战略摘要 / 作战沙盘
*/
"use strict";
window.addEventListener("error", (e) => {
  const el = document.getElementById("mapSub");
  if (el) el.textContent = "JS 错误：" + e.message + " @line " + (e.lineno || "?");
  console.error(e.error || e.message);
});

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
const allyVSet = new Set(ALLYV.map((v) => v.owner));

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

/* ------------------------------------------------------------------ 村庄状态 */
function stOf(vid) {
  const st = stateOf(vid);
  return { o: st.o, p: st.p, n: st.n };
}

function stateOf(vid) {
  const v = BY.get(vid);
  return v ? { o: v.owner, p: v.pop, n: v.home + v.nat } : { o: 0, p: 0, n: 0 };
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
const TSR = 8;
const terr = document.createElement("canvas");
terr.width = 201 * TSR; terr.height = 201 * TSR;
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
      tctx.fillRect(gx * TSR, gy * TSR, TSR, TSR);
      if ((gx + gy) % 2 === 0) {
        tctx.fillStyle = "rgba(180,255,225,.014)";
        tctx.fillRect(gx * TSR, gy * TSR, TSR, TSR);
      }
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
  const narrow = W < 620;
  const pad = narrow ? 14 : 26;
  const padTop = narrow ? 50 : 54;
  const padBottom = narrow ? 108 : 86;
  const s = Math.min((W - pad * 2) / 201, (H - padTop - padBottom) / 201);
  view.s = Math.max(1, s);
  view.tx = (W - 201 * view.s) / 2;
  view.ty = padTop + (H - padTop - padBottom - 201 * view.s) / 2;
  view.fit = view.s;
  view.fitted = true;
}

const layers = { territory: true, natar: true, neighbors: true,
                 moves: true, ops: true, threat: true };

function draw(t) {
  if (!W) return;
  t = t || performance.now();
  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = "#050b0a";
  ctx.fillRect(0, 0, W, H);

  // 地形（8 倍离屏，平滑缩放）
  ctx.imageSmoothingEnabled = true;
  ctx.drawImage(terr, view.tx, view.ty, 201 * view.s, 201 * view.s);

  // 暗角
  const vg = ctx.createRadialGradient(W * 0.5, H * 0.45, Math.min(W, H) * 0.25,
    W * 0.5, H * 0.5, Math.max(W, H) * 0.78);
  vg.addColorStop(0, "rgba(0,0,0,0)");
  vg.addColorStop(1, "rgba(2,6,7,.62)");
  ctx.fillStyle = vg;
  ctx.fillRect(0, 0, W, H);

  // 10 格网格
  for (let g = -100; g <= 100; g += 10) {
    const x = wx(g), y = wy(g);
    ctx.strokeStyle = g % 50 === 0 ? "rgba(105,205,185,.07)" : "rgba(105,205,185,.028)";
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(x, view.ty); ctx.lineTo(x, view.ty + 201 * view.s); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(view.tx, y); ctx.lineTo(view.tx + 201 * view.s, y); ctx.stroke();
  }

  if (layers.threat) drawThreat();
  drawOases();
  if (layers.territory) drawTerritory();
  if (layers.moves) drawFlows(t);
  if (layers.moves) drawTrails(t);
  if (layers.ops) drawOps(t);
  drawVillages();
  drawTarget();

  // 边界
  ctx.strokeStyle = "rgba(90,150,150,.18)";
  ctx.strokeRect(view.tx, view.ty, 201 * view.s, 201 * view.s);
}

function drawOases() {
  for (const o of OASES) {
    const x = wx(o.x), y = wy(o.y);
    if (x < -6 || x > W + 6 || y < -6 || y > H + 6) continue;
    const r = Math.max(1.1, view.s * (o.big ? 0.52 : 0.34));
    ctx.beginPath();
    ctx.moveTo(x, y - r); ctx.lineTo(x + r, y);
    ctx.lineTo(x, y + r); ctx.lineTo(x - r, y);
    ctx.closePath();
    ctx.fillStyle = o.big ? "rgba(72,166,110,.42)" : "rgba(60,140,96,.3)";
    ctx.fill();
  }
}

function hull(pts) {
  if (pts.length < 3) return pts.slice();
  pts = pts.slice().sort((a, b) => a.x - b.x || a.y - b.y);
  const cross = (o, a, b) => (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x);
  const lower = [];
  for (const p of pts) {
    while (lower.length >= 2 && cross(lower[lower.length - 2], lower[lower.length - 1], p) <= 0) lower.pop();
    lower.push(p);
  }
  const upper = [];
  for (let i = pts.length - 1; i >= 0; i--) {
    const p = pts[i];
    while (upper.length >= 2 && cross(upper[upper.length - 2], upper[upper.length - 1], p) <= 0) upper.pop();
    upper.push(p);
  }
  lower.pop(); upper.pop();
  return lower.concat(upper);
}

function drawHull(pts, color, ownerId) {
  if (pts.length < 3) return;
  const h = hull(pts);
  if (h.length < 3) return;
  const cx = sum(h.map((p) => p.x)) / h.length;
  const cy = sum(h.map((p) => p.y)) / h.length;
  const pad = 4.5;
  const ex = h.map((p) => {
    const dx = p.x - cx, dy = p.y - cy;
    const d = Math.hypot(dx, dy) || 1;
    return { x: wx(p.x + (dx / d) * pad), y: wy(p.y + (dy / d) * pad) };
  });
  const mid = (a, b) => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });
  ctx.beginPath();
  const m0 = mid(ex[ex.length - 1], ex[0]);
  ctx.moveTo(m0.x, m0.y);
  for (let i = 0; i < ex.length; i++) {
    const p = ex[i], m = mid(p, ex[(i + 1) % ex.length]);
    ctx.quadraticCurveTo(p.x, p.y, m.x, m.y);
  }
  ctx.closePath();
  ctx.fillStyle = hexA(color, 0.045);
  ctx.fill();
  ctx.strokeStyle = hexA(color, 0.3);
  ctx.lineWidth = 1;
  ctx.setLineDash([4, 5]);
  ctx.stroke();
  ctx.setLineDash([]);
  if (view.s > (view.fit || 3) * 1.35) {
    const c = { x: wx(cx), y: wy(cy) };
    const label = `${MEMBERS[ownerId].short} · ${pts.length} 村`;
    ctx.font = "500 9px -apple-system,'PingFang SC',sans-serif";
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.lineWidth = 3; ctx.strokeStyle = "rgba(5,11,13,.85)";
    ctx.strokeText(label, c.x, c.y);
    ctx.fillStyle = hexA(color, 0.75);
    ctx.fillText(label, c.x, c.y);
  }
}

function drawTerritory() {
  for (const id of Object.keys(MEMBERS)) {
    const pts = V.filter((v) => stateOf(v.id).o === Number(id));
    if (pts.length >= 3) drawHull(pts, MEMBERS[id].c, Number(id));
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

function drawFlows(t) {
  for (const e of D.enforcement || []) {
    const a = BY.get(e.from), b = BY.get(e.to);
    if (!a || !b || a.owner === 3 || b.owner === 3) continue;
    const own = stateOf(a.id).o;
    const c = MEMBERS[own] ? MEMBERS[own].c : (own === 8 ? CC.rival : null);
    if (!c) continue;
    ctx.strokeStyle = hexA(c, own === 8 ? 0.16 : 0.32);
    ctx.lineWidth = 1;
    ctx.setLineDash([2, 6]);
    ctx.lineDashOffset = -(t * 0.03) % 8;
    curve(wx(a.x), wy(a.y), wx(b.x), wy(b.y), 0.08);
  }
  ctx.setLineDash([]);
  ctx.lineDashOffset = 0;
}

function drawTrails(t) {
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
  ctx.setLineDash([4, 5]);
  ctx.lineDashOffset = -(t * 0.008) % 9;
  for (const m of D.movement || []) {
    const a = BY.get(m.from), b = BY.get(m.to);
    if (!a || !b) continue;
    const own = stateOf(a.id).o;
    const c = MEMBERS[own] ? MEMBERS[own].c : (own === 8 || own === 17 ? CC.rival : CC.neutral);
    const hostile = ALLY.has(stateOf(b.id).o) && !ALLY.has(own);
    ctx.strokeStyle = hostile ? "rgba(224,90,78,.8)" : hexA(c, 0.6);
    ctx.lineWidth = hostile ? 2 : 1.4;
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

function drawOps(t) {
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
  const pulse = 0.5 + 0.5 * Math.sin(t / 420);
  ctx.strokeStyle = hexA(CC.natar, 0.35 + 0.25 * pulse);
  ctx.lineWidth = 1.4;
  ctx.beginPath(); ctx.arc(tx, ty, 10 + 3 * pulse, 0, 6.2832); ctx.stroke();
  const glow = ctx.createRadialGradient(tx, ty, 3, tx, ty, 48);
  glow.addColorStop(0, "rgba(224,90,78,.16)");
  glow.addColorStop(1, "rgba(224,90,78,0)");
  ctx.fillStyle = glow;
  ctx.beginPath(); ctx.arc(tx, ty, 48, 0, 6.2832); ctx.fill();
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
    const always = v.id === 19023 || v.id === 2738;
    if (always || (s >= 5 && (m || v.id === selectedVid))) {
      ctx.font = (v.id === 19023 ? "600 10px" : "500 9px") + " -apple-system,'PingFang SC',sans-serif";
      ctx.textAlign = "center"; ctx.textBaseline = "top";
      ctx.lineWidth = 2.5; ctx.strokeStyle = "rgba(5,11,13,.85)";
      ctx.strokeText(cleanName(v.name), x, y + rr + 3);
      ctx.fillStyle = v.id === 19023 ? "#f2c14e"
        : (m ? hexA(m.c, 0.9) : (o === 8 ? "rgba(169,192,255,.85)" : "rgba(180,200,205,.6)"));
      ctx.fillText(cleanName(v.name), x, y + rr + 3);
    }
  }
}

function drawTarget() {
  if (!OPS) return;
  const v = BY.get(OPS.target.vid);
  if (!v) return;
  const x = wx(v.x), y = wy(v.y);
  const arr = OPS.jobs.reduce((m, j) => Math.max(m, Date.parse(j.dep) / 1000 + j.mins * 60), 0);
  const left = arr - Date.now() / 1000;
  const txt = left > 0 ? "T-" + opCountdown(arr, Date.now() / 1000) : "已到齐";
  ctx.font = "600 11px -apple-system,'PingFang SC',sans-serif";
  ctx.textAlign = "center"; ctx.textBaseline = "middle";
  const tw = ctx.measureText(txt).width;
  const ty = y - 30;
  ctx.fillStyle = "rgba(6,14,16,.78)";
  ctx.fillRect(x - tw / 2 - 6, ty - 9, tw + 12, 18);
  ctx.strokeStyle = "rgba(224,90,78,.35)";
  ctx.lineWidth = 1;
  ctx.strokeRect(x - tw / 2 - 6, ty - 9, tw + 12, 18);
  ctx.fillStyle = left > 0 ? "rgba(240,162,155,.98)" : "rgba(120,220,180,.95)";
  ctx.fillText(txt, x, ty);
  if (view.s >= 4.2) {
    ctx.font = "600 10px -apple-system,'PingFang SC',sans-serif";
    ctx.textBaseline = "bottom";
    ctx.fillStyle = "rgba(240,162,155,.95)";
    ctx.fillText("32331 · 守军 " + fmtCN(OPS.target.defenders), x, y - 44);
  }
}

function hexA(hex, a) {
  const n = parseInt(hex.replace("#", ""), 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
}

/* ------------------------------------------------------------------ 交互 */
let drag = null; const ptrs = new Map(); let pinch = null;
canvas.addEventListener("pointerdown", (e) => {
  drag = { x: e.clientX, y: e.clientY, tx: view.tx, ty: view.ty, moved: false };
  canvas.classList.add("dragging");
  canvas.setPointerCapture(e.pointerId);
  ptrs.set(e.pointerId, { x: e.clientX, y: e.clientY });
  if (ptrs.size === 2) {
    const [a, b] = [...ptrs.values()];
    pinch = { dist: Math.hypot(a.x - b.x, a.y - b.y) || 1, s: view.s, tx: view.tx, ty: view.ty };
    drag = null;
    canvas.classList.remove("dragging");
    return;
  }
});
canvas.addEventListener("pointermove", (e) => {
  if (ptrs.has(e.pointerId)) ptrs.set(e.pointerId, { x: e.clientX, y: e.clientY });
  if (pinch && ptrs.size >= 2) {
    const [a, b] = [...ptrs.values()];
    const d = Math.hypot(a.x - b.x, a.y - b.y) || 1;
    const rect = canvas.getBoundingClientRect();
    const cx = (a.x + b.x) / 2 - rect.left;
    const cy = (a.y + b.y) / 2 - rect.top;
    const ns = Math.max(1, Math.min(14, pinch.s * (d / pinch.dist)));
    const r = ns / pinch.s;
    view.tx = cx - (cx - pinch.tx) * r;
    view.ty = cy - (cy - pinch.ty) * r;
    view.s = ns;
    userMoved = true;
    draw();
    return;
  }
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
  ptrs.delete(e.pointerId);
  if (pinch) {
    if (ptrs.size < 2) pinch = null;
    drag = null;
    canvas.classList.remove("dragging");
    return;
  }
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
canvas.addEventListener("pointercancel", (e) => {
  ptrs.delete(e.pointerId);
  if (ptrs.size < 2) pinch = null;
  drag = null;
  canvas.classList.remove("dragging");
});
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
/* ------------------------------------------------------------------ 回归摘要（M0） */
let dgWin = null;

function pickDigest() {
  const wins = (D.digest && D.digest.win) || [];
  if (!wins.length) return null;
  if (dgWin) return wins.find((w) => w.h === dgWin) || wins[0];
  const last = Number(localStorage.getItem("sv_last") || 0);
  const hours = last ? (Date.now() / 1000 - last) / 3600 : 0;
  if (!last) return wins.find((w) => w.h === 6) || wins[0];
  return wins.find((w) => w.h >= hours) || wins[wins.length - 1];
}

function sinceText() {
  const last = Number(localStorage.getItem("sv_last") || 0);
  if (!last) return "";
  const h = (Date.now() / 1000 - last) / 3600;
  if (h < 1) return "不到 1 小时";
  return h < 48 ? Math.round(h) + " 小时" : Math.round(h / 24) + " 天";
}

/* ------------------------------------------------------------------ 战报动画（M4） */
function battleTitle(b) {
  const loot = (b.loot || []).reduce((a, x) => a + x, 0);
  return `${b.myDead ? "损 " + fmtCN(b.myDead) : "零损"} · ${loot ? "缴获 " + fmtCN(loot) : "无缴获"}`;
}

function battleChips() {
  const bs = D.battles || [];
  if (!bs.length) return "";
  const chips = bs.map((b) => {
    const bad = b.side === "def";
    return `<button class="bt-chip ${bad ? "bad" : ""}" data-bt="${b.id}">
      <time>${md(b.t)} ${hhmm(b.t)}</time>
      <b>${esc(b.from)} → ${esc(b.to)}</b>
      <em>${esc(b.res)}</em>
    </button>`;
  }).join("");
  return `<div class="dg-battles"><span class="dg-lbl">最近战报</span>${chips}</div>`;
}

function playBattle(b) {
  const old = document.querySelector(".bt-overlay");
  if (old) old.remove();
  const my = b.my || 0, myDead = b.myDead || 0;
  const th = b.their || 0, thDead = b.theirDead || 0;
  const myLeft = Math.max(0, my - myDead);
  const thLeft = Math.max(0, th - thDead);
  const loot = (b.loot || []).reduce((a, x) => a + x, 0);
  const usName = b.side === "atk" ? "我方" : "我方守军";
  const thName = b.side === "atk" ? "守军" : "来犯";

  const ov = document.createElement("div");
  ov.className = "bt-overlay";
  ov.innerHTML = `<div class="bt-panel">
      <div class="bt-head">
        <b>${esc(b.from)} <span>→</span> ${esc(b.to)}</b>
        <em>${md(b.t)} ${hhmm(b.t)}</em>
        <button class="bt-close" title="关闭">✕</button>
      </div>
      <div class="bt-stage">
        <div class="bt-side us">
          <div class="bt-lbl"><span>${usName}</span><b>${fmtInt(my)}</b></div>
          <div class="bt-bar"><i></i></div>
        </div>
        <div class="bt-vs">⚔</div>
        <div class="bt-side them">
          <div class="bt-lbl"><span>${thName}</span><b>${fmtInt(th)}</b></div>
          <div class="bt-bar"><i></i></div>
        </div>
      </div>
      <div class="bt-log"></div>
      <div class="bt-stamp">${esc(b.res || "")}</div>
    </div>`;
  document.body.appendChild(ov);

  const panel = ov.querySelector(".bt-panel");
  const usBar = ov.querySelector(".bt-side.us .bt-bar i");
  const thBar = ov.querySelector(".bt-side.them .bt-bar i");
  const usNum = ov.querySelector(".bt-side.us .bt-lbl b");
  const thNum = ov.querySelector(".bt-side.them .bt-lbl b");
  const log = ov.querySelector(".bt-log");
  const timers = [];
  const at = (ms, fn) => timers.push(setTimeout(fn, ms));
  const stop = () => timers.forEach(clearTimeout);

  const close = () => { stop(); ov.remove(); };
  ov.addEventListener("click", (e) => { if (e.target === ov) close(); });
  ov.querySelector(".bt-close").onclick = close;
  document.addEventListener("keydown", function esc(e) {
    if (e.key === "Escape") { close(); document.removeEventListener("keydown", esc); }
  });

  usBar.style.width = "0%";
  thBar.style.width = "0%";
  at(60, () => { usBar.style.width = "100%"; thBar.style.width = "100%"; });
  at(820, () => {
    panel.classList.add("clash");
    log.innerHTML = `<div>⚔ 接战</div>`;
  });
  at(980, () => {
    usBar.style.width = pct(myLeft, my) + "%";
    thBar.style.width = pct(thLeft, th) + "%";
    usNum.textContent = fmtInt(myLeft);
    thNum.textContent = fmtInt(thLeft);
  });
  at(1150, () => {
    log.innerHTML = `<div class="bad">我方损失 <b>${fmtInt(myDead)}</b>
      <span>${pct(myDead, my)}%</span></div>`;
  });
  at(1420, () => {
    log.innerHTML += `<div class="good">${b.side === "atk" ? "敌方" : "来犯"}损失 <b>${fmtInt(thDead)}</b>
      <span>${pct(thDead, th)}%</span></div>`;
  });
  at(1700, () => {
    if (loot) {
      log.innerHTML += `<div class="loot">${b.side === "atk" ? "缴获" : "被抢"}
        <b>${fmtCN(loot)}</b> <span>木 ${fmtCN(b.loot[0])} · 泥 ${fmtCN(b.loot[1])} · 铁 ${fmtCN(b.loot[2])}${b.loot[3] ? " · 粮 " + fmtCN(b.loot[3]) : ""}</span></div>`;
    }
  });
  at(2150, () => panel.classList.add("done"));
}

function pct(a, b) {
  if (!b) return 0;
  return Math.max(0, Math.min(100, Math.round((a / b) * 1000) / 10));
}

function etaText(ts) {
  const d = Math.round(ts - Date.now() / 1000);
  if (d <= 0) return "已到达";
  if (d < 90) return d + " 秒后到";
  if (d < 3600) return Math.round(d / 60) + " 分钟后到";
  return Math.floor(d / 3600) + " 小时 " + Math.round((d % 3600) / 60) + " 分后到";
}

function incomingHtml() {
  const inc = D.incoming || [];
  if (!inc.length) return "";
  const rows = inc.slice(0, 3).map((a) => `<div class="al ${a.natar ? "natar" : "foe"}" data-eta="${a.eta}">
      <b>${a.natar ? "娜塔来袭" : "敌军来袭"}</b>
      <span>${esc(a.from)} → <i>${esc(a.to)}</i> · ${fmtInt(a.n)} 兵</span>
      <em data-cd>${etaText(a.eta)}</em>
    </div>`).join("");
  return `<div class="dg-alert">${rows}</div>`;
}

function tickAlerts() {
  document.querySelectorAll(".dg-alert .al").forEach((el) => {
    const cd = el.querySelector("[data-cd]");
    if (cd) cd.textContent = etaText(Number(el.dataset.eta));
  });
}

function renderDigest() {
  const box = $("#digest");
  if (!box) return;
  const dg = D.digest;
  if (!dg || !(dg.win || []).length) { box.style.display = "none"; return; }
  box.style.display = "";
  const w = pickDigest();
  const now = dg.now || {};
  const ww = (w && w.ww) || {};
  const mil = (w && w.mil) || {};
  const sup = (w && w.supply) || {};
  const rows = [];

  if (ww.from != null) {
    const up = ww.to > ww.from;
    rows.push(["奇迹", `Lv${ww.from} → <b>Lv${ww.to}</b>`, up ? "+" + (ww.to - ww.from) : ""]);
  } else if (now.ww != null) {
    rows.push(["奇迹", `Lv${now.ww}`, ""]);
  }
  if (w && w.res) {
    const r = w.res;
    rows.push(["材料", `木 +${fmtCN(r[0])} · 泥 +${fmtCN(r[1])} · 铁 +${fmtCN(r[2])}`, ""]);
  } else if (now.res) {
    rows.push(["材料", `木 ${fmtCN(now.res[0])} · 泥 ${fmtCN(now.res[1])} · 铁 ${fmtCN(now.res[2])}`, "对比数据积累中"]);
  }
  rows.push(["运力", `${sup.trips || 0} 车 · 木 ${fmtCN(sup.wood || 0)} / 泥 ${fmtCN(sup.clay || 0)} / 铁 ${fmtCN(sup.iron || 0)}`, ""]);
  if (mil.troopsNow) {
    const d = mil.troopsNow - (mil.troopsFrom || 0);
    rows.push(["军情", `出击 ${mil.out || 0} 波 · 来袭 ${mil.in || 0} 波`, `兵力 ${d >= 0 ? "+" : ""}${fmtCN(d)}`]);
  }
  if (w) {
    rows.push(["空转", w.idle > 0 ? `等料 ${w.idle} 小时` : "无", w.idle > 0 ? "需盯" : ""]);
  }

  const chips = [3, 6, 12, 24].map((h) =>
    `<button data-h="${h}" class="${w && w.h === h ? "on" : ""}">${h}h</button>`).join("");
  const nx = D.next || {};
  const act = (a, alt) => a ? `<div class="dg-act ${alt ? "alt" : ""}">
      <span class="k">${alt ? "备选" : "▸"} ${esc(a.title)}</span>${a.auto ? '<span class="auto">自动</span>' : ""}
      <span class="d">${esc(a.detail || "")}</span></div>` : "";

  box.innerHTML = incomingHtml() + `<div class="dg-main">
      <div class="dg-head"><b>${sinceText() ? "你不在的 " + sinceText() : "最近 " + (w ? w.h : 6) + " 小时"}</b>
        <em>只看变化，不用点</em><div class="dg-win">${chips}</div></div>
      <div class="dg-rows">${rows.map((r) => `<div class="dg-row"><b>${r[0]}</b><span>${r[1]}</span><i>${r[2]}</i></div>`).join("")}</div>
    </div>
    <div class="dg-next"><h4>现在就做</h4>${act(nx.primary)}${act(nx.secondary, 1)}</div>` +
    battleChips();

  box.querySelectorAll(".dg-win button").forEach((b) => {
    b.onclick = () => { dgWin = Number(b.dataset.h); renderDigest(); };
  });
  box.querySelectorAll(".bt-chip").forEach((el) => {
    el.onclick = () => {
      const b = (D.battles || []).find((x) => String(x.id) === el.dataset.bt);
      if (b) playBattle(b);
    };
  });
}

/* ------------------------------------------------------------------ 任务链（M5） */
function renderQuests() {
  const box = $("#quests");
  if (!box) return;
  const qs = D.quests || [];
  if (!qs.length) { box.style.display = "none"; return; }
  box.style.display = "";
  const S = D.strategy || {};
  const done = qs.filter((q) => q.done).length;
  const rows = qs.map((q) => `<div class="q ${q.done ? "done" : ""}">
      <span class="k">${q.done ? "✅" : "▢"}</span>
      <span class="t">${esc(q.title)}<em>${esc(q.note || "")}</em></span>
      <span class="bar"><i style="width:${Math.round((q.prog || 0) * 100)}%"></i></span>
    </div>`).join("");
  box.innerHTML = `<h3>任务链 <span class="note">${esc(S.phase || "")} ${esc(S.phase_name || "")} · ${done}/${qs.length}</span></h3>` + rows;
}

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
  const order = [8, 11, 7, 14, 15, 12, 17, 10];
  const rows = order.map((id) => {
    const st = stats[id] || { home: 0, out: 0, villages: 0 };
    return {
      id, name: USER[id] ? cleanName(USER[id].name) : "未知",
      home: st.home, out: st.out, total: power(id), villages: st.villages,
    };
  });
  const max = Math.max(...rows.map((r) => r.total), 1);
  const ours = [7, 10, 11, 15, 23].reduce((a, id) => a + power(id), 0);
  const theirs = power(8);
  const pct = theirs ? Math.max(4, Math.round((ours / theirs) * 100)) : 0;
  const d = (D.delta && D.delta.troops) || {};

  const rowHtml = rows.map((r) => {
    const color = MEMBERS[r.id] ? MEMBERS[r.id].c
      : r.id === 8 ? CC.rival : r.id === 17 ? CC.neutral : "#7a8c93";
    const tag = MEMBERS[r.id] ? MEMBERS[r.id].tag
      : r.id === 8 || r.id === 17 ? "非目标" : "邻邦";
    const hw = (r.home / max) * 100;
    const fw = (r.out / max) * 100;
    const name = r.id === 11 ? "zhazha" : r.name;
    let arrow = "";
    const dv = d[String(r.id)];
    if (dv && dv[1] > 0) {
      const pc = (dv[0] - dv[1]) / dv[1] * 100;
      if (Math.abs(pc) >= 1) arrow = ` <u class="${pc > 0 ? "up" : "down"}">${pc > 0 ? "▲" : "▼"}${Math.abs(pc).toFixed(0)}%</u>`;
    }
    return `<div class="frow${r.id === 8 || r.id === 17 ? " rival" : ""}" title="${esc(name)} · ${r.villages} 村 · 驻外 ${fmtInt(r.out)}">
      <i class="dot" style="background:${color}"></i>
      <span class="nm"><b>${esc(name)}</b><em>${tag}</em></span>
      <span class="track">
        ${r.home ? `<i class="seg home" style="left:0;width:${hw}%;background:${color}"></i>` : ""}
        ${r.out ? `<i class="seg fwd" style="left:${hw}%;width:${fw}%;background:${color}"></i>` : ""}
      </span>
      <span class="val">${r.total ? fmtCN(r.total) : "0"}${arrow}</span>
    </div>`;
  }).join("");

  $("#power").innerHTML = `
    <h3>势力军力 <span class="note">含驻外增援 · 24h 变化</span></h3>
    <div class="balance">
      <div class="bl-labels">
        <span>神圣牛马帝国 <b>${fmtCN(ours)}</b></span>
        <span><b>${fmtCN(theirs)}</b> 武安君</span>
      </div>
      <div class="bl-bar">
        <i class="ours" style="width:${Math.min(100, pct)}%"></i>
        <i class="theirs" style="width:${Math.max(0, 100 - pct)}%"></i>
      </div>
    </div>
    ${rowHtml}
    <div class="force-legend">
      <span><i style="background:#7f949a"></i>本土驻军</span>
      <span><i style="background:repeating-linear-gradient(115deg,#7f949a 0 2px,transparent 2px 5px)"></i>驻外增援</span>
      <span style="margin-left:auto">${ALLYV.length} 个联盟据点</span>
    </div>
    <div class="footnote">军力 = 本土 + 已派出增援。8 武安君、17 Istanbul 为<b>非攻击目标</b>。</div>`;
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

function renderStrategy() {
  const box = $("#strategy");
  const S = D.strategy;
  const L = (S && S.labels) || {};
  const T = (k, fb) => L[k] || fb;
  if (!S) {
    box.innerHTML = "<h3>" + T("title", "STRATEGY") + "</h3><div class='m' style='color:var(--dim2)'>" +
      T("empty", "no strategy data") + "</div>";
    return;
  }
  const ph = (S.phases || []).map((p) => {
    const cls = p.status === "active" ? "on" : "";
    return `<div class="ph ${cls}"><b>${esc(p.id)}</b><span>${esc(p.name)}</span><em>${esc(p.window || "")}</em></div>`;
  }).join("");
  const dec = (S.decisions || []).map((d) => {
    const on = d.status === "active";
    const tag = on ? T("active", "ACTIVE") : T("settled", "DONE");
    return `<div class="dec ${on ? "on" : ""}"><div class="t"><b>${esc(d.title)}</b><i>${tag}</i></div>` +
      `<div class="r">${esc(d.reason)}</div></div>`;
  }).join("");
  const dont = (S.dont || []).length
    ? `<div class="dont"><b>${T("dont", "NO")}: </b>${(S.dont || []).map(esc).join(" \u00b7 ")}</div>` : "";
  const R = S.race;
  const race = (R && R.mine && R.rival)
    ? `<div class="race">
        <div class="rr"><b>${esc(R.mine.name)}</b><span>Lv${esc(R.mine.level)} → ${esc(R.mine.eta)}</span><em>${esc(R.mine.days)} 天</em></div>
        <div class="rr rv"><b>${esc(R.rival.name)}</b><span>Lv${esc(R.rival.level)} → ${esc(R.rival.eta)}</span><em>${esc(R.rival.days)} 天</em></div>
        <div class="rg">差 ${esc(R.gap_days)} 天${R.note ? " · " + esc(R.note) : ""}</div>
      </div>`
    : "";
  box.innerHTML = `<h3>${T("title", "STRATEGY")} <span class="note">${esc(S.phase)} ${esc(S.phase_name)}</span></h3>` +
    race +
    `<div class="ph-row">${ph}</div>` +
    `<div class="goal">${esc(S.goal || "")}</div>` +
    dec + dont;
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
  const natV = NATAR;
  const total = natV.reduce((a, v) => a + (stOf(v.id).n || 0), 0);
  const withTroops = natV.map((v) => ({ v, n: stOf(v.id).n || 0 })).filter((x) => x.n > 0);
  const last = D.natarDaily && D.natarDaily.length
    ? Math.max(...D.natarDaily.map((d) => d[0])) : 0;
  const dormant = last ? Math.floor((D.now - last) / 86400) : 0;
  const remain = TREASURE.size;

  const end = Math.floor(D.now / 86400) * 86400;
  const start = end - 89 * 86400;
  const daily = new Map((D.natarDaily || []).map(([d, n]) => [d, n]));
  const maxDay = Math.max(1, ...(D.natarDaily || []).map((d) => d[1]));
  let bars = "", lastMonth = "";
  for (let i = 0; i < 90; i++) {
    const ts = start + i * 86400;
    const c = daily.get(ts) || 0;
    const h = (c / maxDay) * 22;
    const x = 6 + i * 3.42;
    bars += `<rect x="${x.toFixed(1)}" y="${(28 - h).toFixed(1)}" width="2.4" height="${h.toFixed(1)}" rx="1" fill="${c ? CC.natar : "#203034"}" opacity="${c ? 0.9 : 0.55}"/>`;
    const m = new Date(ts * 1000).toLocaleDateString("zh-CN", { timeZone: TZ, month: "numeric" });
    if (m !== lastMonth) {
      lastMonth = m;
      bars += `<text x="${(x - 1).toFixed(1)}" y="37.5" fill="#53666c" font-size="7.5">${m}月</text>`;
    }
  }

  let dots = "", idx = 0;
  const gx = (g) => 15 + (Math.log10(Math.max(10000, g)) - 4) / 3 * 302;
  for (const { v, n } of withTroops) {
    const x = gx(n);
    const y = 18 + ((idx * 13) % 25);
    idx += 1;
    if (TREASURE.has(v.id)) {
      dots += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="2.6" fill="${CC.goldSoft}" stroke="#7a4a1c" stroke-width=".7"/>`;
    } else if (v.id === 201) {
      dots += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="4.6" fill="#3a1210" stroke="${CC.natar}" stroke-width="1.2"/>`;
    } else {
      dots += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="1.75" fill="${CC.natar}" opacity=".66"/>`;
    }
  }
  const ticks = [[1e4, "1万"], [1e5, "10万"], [1e6, "100万"], [1e7, "1000万"]].map(
    ([g, label]) => `<g><line x1="${gx(g)}" y1="44" x2="${gx(g)}" y2="47" stroke="#2a3c42"/><text x="${gx(g)}" y="56" text-anchor="middle" fill="#53666c" font-size="7.5">${label}</text></g>`
  ).join("");
  const calloutA = gx(1009800), calloutB = gx(3300000);
  const small = withTroops.filter((x) => x.n < 50000).length;
  const mid = withTroops.filter((x) => x.n >= 50000 && x.n < 500000).length;

  const t11 = (D.artefacts || []).filter((a) => a.type === 11);
  const groups = [
    { key: "natar", n: 0, c: CC.natar, label: "娜塔族" },
    { key: "us", n: 0, c: "#4fd1c5", label: "我方" },
    { key: "ally", n: 0, c: "#a78bfa", label: "盟友" },
    { key: "other", n: 0, c: "#5b8def", label: "其他" },
  ];
  for (const a of t11) {
    if (a.owner === 3) groups[0].n++;
    else if (a.owner === 7) groups[1].n++;
    else if (allyVSet.has(a.owner)) groups[2].n++;
    else groups[3].n++;
  }
  const total11 = groups.reduce((a, g) => a + g.n, 0) || 1;
  const R = 33, CIRC = 2 * Math.PI * R;
  let off = 0;
  const segs = groups.map((g) => {
    const len = (g.n / total11) * CIRC;
    const seg = `<circle cx="42" cy="42" r="${R}" fill="none" stroke="${g.c}" stroke-width="11"
      stroke-dasharray="${Math.max(0, len - 2).toFixed(2)} ${(CIRC - len + 2).toFixed(2)}"
      stroke-dashoffset="${(-off).toFixed(2)}" transform="rotate(-90 42 42)" opacity=".92"/>`;
    off += len;
    return seg;
  }).join("");
  const artLegend = groups.filter((g) => g.n > 0).map((g) =>
    `<div><i style="background:${g.c}"></i>${g.label}<span><b>${g.n}</b> 张</span></div>`
  ).join("");

  $("#natar").innerHTML = `
    <h3>娜塔族 <span class="note">90 天活动 · 守军分布</span></h3>
    <div class="nstatus"><i></i><b>休眠</b><span class="sep"></span>最后行动 ${last ? md(last) : "—"} · ${dormant} 天未主动出兵</div>
    <div class="nstats">
      <div><b>${natV.length}</b><span>据点</span></div>
      <div><b>${fmtCN(total)}</b><span>守军</span></div>
      <div><b>${remain}</b><span>图纸宝库</span></div>
    </div>
    <svg class="strip" viewBox="0 0 330 58" preserveAspectRatio="none">
      <text x="15" y="9" fill="#7f949a" font-size="7.5">${small} 座 ≈ 1.9 万</text>
      <text x="${gx(150000).toFixed(1)}" y="9" text-anchor="middle" fill="#a97672" font-size="7.5">${mid} 座 10–28 万</text>
      <text x="${(calloutA - 5).toFixed(1)}" y="9" text-anchor="end" fill="#b98f4a" font-size="7.5">100万级</text>
      <text x="${calloutB.toFixed(1)}" y="9" text-anchor="end" fill="#f0a29b" font-size="7.5">主城 330万</text>
      <line x1="14" y1="44" x2="318" y2="44" stroke="#1e3035"/>
      ${ticks}${dots}
      <circle cx="${calloutB.toFixed(1)}" cy="13" r="1.3" fill="#f0a29b"/>
      <circle cx="${calloutA.toFixed(1)}" cy="13" r="1.3" fill="${CC.goldSoft}"/>
    </svg>
    <div class="natar-mid">
      <svg class="donut" viewBox="0 0 84 84">${segs}
        <text x="42" y="40" text-anchor="middle" fill="#dbe7ea" font-size="17" font-weight="600">${total11}</text>
        <text x="42" y="52" text-anchor="middle" fill="#53666c" font-size="7.5" letter-spacing="1">张图纸</text>
      </svg>
      <div class="art-legend">${artLegend}</div>
    </div>
    <div class="activity-wrap">
      <div class="activity-head"><span>近 90 天主动出兵</span><b>${last ? `最后 ${md(last)}` : "无记录"}</b></div>
      <svg class="activity" viewBox="0 0 330 42" preserveAspectRatio="none">
        <line x1="0" y1="28.5" x2="330" y2="28.5" stroke="#1e3035" stroke-dasharray="2 3"/>
        ${bars}
      </svg>
    </div>`;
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
  placeBrief();
}

function placeBrief() {
  const lg = $("#legend"), br = $("#summary");
  if (!lg || !br) return;
  br.style.top = (lg.offsetTop + lg.offsetHeight + 8) + "px";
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

/* ------------------------------------------------------------------ 时钟 */
function tick() {
  const d = new Date();
  $("#clock").textContent = d.toLocaleString("zh-CN", {
    timeZone: TZ, hour12: false, month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit",
  });
  tickAlerts();
  if (D.ops) renderOps();
}

/* ------------------------------------------------------------------ 启动 */
function boot() {
  $("#gold").textContent = fmtInt(D.gold || 0);
  $("#mapTag").textContent = `${ALLYV.length} 个据点`;
  $("#mapSub").textContent =
    `201 座村庄 · 娜塔族 ${NATAR.length} · 快照 ${md(D.now)} ${hhmm(D.now)}` +
    (D.summary ? " · " + D.summary.stance : "");
  renderDigest(); renderQuests();
  renderSummary(); renderStrategy(); renderPower(); renderOps();
  renderNatar(); renderWonder(); renderTicker(); renderLegend(); renderStats(); renderThreat();
  resize();
  tick();
  setInterval(tick, 1000);
  localStorage.setItem("sv_last", String(Math.floor(Date.now() / 1000)));
  // 深链接：#bt-3 直接播第 3 条战报（分享/自测用）
  const m = String(location.hash || "").match(/^#bt-(\d+)$/);
  if (m) {
    const b = (D.battles || []).find((x) => String(x.id) === m[1]);
    if (b) playBattle(b);
  }
  window.addEventListener("resize", () => { resize(); placeBrief(); });
  fetch("victory.json", { cache: "no-store" }).then((r) => (r.ok ? r.json() : null)).then((v) => {
    if (!v) return;
    const a = document.createElement("a");
    a.className = "pill gold";
    a.href = "victory.html";
    a.style.textDecoration = "none";
    a.textContent = "世界已终结 · " + v.winner + " · 查看结算";
    document.querySelector(".top-right").appendChild(a);
  }).catch(() => {});
  let lastFrame = 0;
  function frame(ts) {
    if (ts - lastFrame > 33) { draw(ts); lastFrame = ts; }
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
}

boot();

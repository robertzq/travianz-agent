/* global DATA */
(() => {
  "use strict";

  if (!window.DATA) {
    document.body.innerHTML = '<div style="padding:40px;color:#e05a4e;font:14px -apple-system,\'PingFang SC\',sans-serif">缺少 viz/data.js：请先运行 <code>python3 viz/build_data.py out/data.json</code></div>';
    return;
  }

  const $ = (s, r = document) => r.querySelector(s);
  const sum = (a) => a.reduce((x, y) => x + y, 0);
  const fmtInt = (n) => Math.round(n).toLocaleString("en-US");
  const fmtCN = (n) => {
    n = Math.round(n || 0);
    if (n >= 1e8) return (n / 1e8).toFixed(1).replace(/\.0$/, "") + "亿";
    if (n >= 1e6) return Math.round(n / 1e4).toLocaleString("en-US") + "万";
    if (n >= 1e4) return (n / 1e4).toFixed(1).replace(/\.0$/, "") + "万";
    return String(n);
  };
  const esc = (s) =>
    String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[c]));
  const cleanName = (s) => String(s == null ? "" : s)
    .replace(/&#0*39;/g, "'")
    .replace(/&amp;/g, "&")
    .replace(/&quot;/g, '"')
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .trim();

  const rgba = (hex, a) => {
    const h = hex.replace("#", "");
    const n = parseInt(h.length === 3 ? h.split("").map((c) => c + c).join("") : h, 16);
    return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
  };
  const TZ = "Asia/Shanghai";
  const hhmm = (ts) => new Date(ts * 1000).toLocaleTimeString("zh-CN", {
    timeZone: TZ, hour12: false, hour: "2-digit", minute: "2-digit",
  });
  const md = (ts) => new Date(ts * 1000).toLocaleDateString("zh-CN", {
    timeZone: TZ, month: "2-digit", day: "2-digit",
  });

  const T0 = Date.now() / 1000;
  const now = () => DATA.now + (Date.now() / 1000 - T0);

  /* ------------------------------------------------------------ constants */
  const MEMBERS = {
    7: { c: "#4fd1c5", short: "社死RBT", tag: "本号" },
    11: { c: "#a78bfa", short: "zhazha", tag: "托管" },
    15: { c: "#f0b429", short: "lucky", tag: "托管" },
    10: { c: "#52d68a", short: "鱼", tag: "盟友" },
    23: { c: "#f472b6", short: "喵呀", tag: "盟友" },
  };
  const CC = {
    rival: "#5b8def",
    neutral: "#8b9bb4",
    other: "#4a5a61",
    natar: "#e05a4e",
    gold: "#d8a850",
    goldSoft: "#f2c14e",
  };
  const USER = Object.fromEntries(DATA.users.map((u) => [u.id, u]));
  const WW_SITE = 19023;
  const WW_TARGET = { x: 28, y: 6 };

  /* ------------------------------------------------------------ enrich */
  const V = DATA.villages.map((v) => {
    const u = DATA.units[String(v.id)] || {};
    v.home = sum(u.troops || []);
    v.nat = sum(u.natar || []);
    v.hero = u.hero || 0;
    v.in = 0;
    v.out = 0;
    v.stationed = v.home;
    return v;
  });
  const BY = new Map(V.map((v) => [v.id, v]));
  for (const e of DATA.enforcement) {
    const a = BY.get(e.from);
    const b = BY.get(e.to);
    if (a) a.out += e.n;
    if (b) b.in += e.n;
  }
  for (const v of V) v.stationed = v.home + v.in;

  const allyV = V.filter((v) => MEMBERS[v.owner]);
  const natarV = V.filter((v) => v.owner === 3);
  const otherV = V.filter((v) => v.owner !== 3 && !MEMBERS[v.owner]);
  const treasure = new Set(DATA.artefacts.filter((a) => a.type === 11 && a.owner === 3).map((a) => a.vref));
  const wwSite = BY.get(WW_SITE);

  function displayName(v) {
    if (v.owner === 3) {
      if (v.id === 201) return "娜塔族主城";
      if (treasure.has(v.id)) return "图纸宝库";
      if (cleanName(v.name) === "WW village") return "娜塔族据点";
    }
    return cleanName(v.name);
  }

  const stats = {};
  for (const v of V) {
    if (v.owner === 3) continue;
    const s = stats[v.owner] || (stats[v.owner] = { home: 0, out: 0, villages: 0 });
    s.home += v.home;
    s.out += v.out;
    s.villages += 1;
  }

  const myVillages = V.filter((v) => v.owner === 7);
  const myPop = sum(myVillages.map((v) => v.pop));
  const myTroops = sum(myVillages.map((v) => v.home + v.out));
  const allyTroops = [7, 10, 11, 15, 23].reduce(
    (a, id) => a + ((stats[id] && stats[id].home + stats[id].out) || 0), 0);
  const rivalPower = (id) => ((stats[id] && stats[id].home + stats[id].out) || 0);
  const defense = sum(myVillages.map((v) => {
    const u = DATA.units[String(v.id)];
    return u ? u.troops[1] + u.troops[5] : 0;
  }));

  /* ------------------------------------------------------------ header */
  $("#gold").textContent = fmtInt(DATA.gold);
  const mapTag = $("#mapTag");
  mapTag.textContent = `${allyV.length} 个据点`;
  $("#mapSub").textContent =
    `201 座村庄 · 娜塔族 ${natarV.length} · 快照 ${md(DATA.now)} ${hhmm(DATA.now)}`;

  function tickClock() {
    const real = Date.now() / 1000;
    const d = new Date(real * 1000);
    $("#clock").textContent = d.toLocaleString("zh-CN", {
      timeZone: TZ, hour12: false, month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", second: "2-digit",
    });
    const el = $("#actCount");
    if (el) {
      const secs = Math.max(0, ACT - real);
      el.textContent = secs > 0
        ? `${Math.floor(secs / 3600)} 小时 ${Math.floor((secs % 3600) / 60)} 分后激活`
        : "已激活";
    }
  }
  const art100 = DATA.artefacts.find((a) => a.id === 100 && a.owner === 7);
  const ACT = art100 ? art100.conquered + 43200 : DATA.now + 30000;

  /* ------------------------------------------------------------ ticker */
  const prettyTopic = (s) => esc(cleanName(s))
    .replace(/\s+attacks\s+/gi, " 进攻 ")
    .replace(/\s+scouts\s+/gi, " 侦察 ")
    .replace(/\s+reinforcement\s+/gi, " 增援 ")
    .replace(/\s+send resources to\s+/gi, " 运粮至 ")
    .replace(/WW Buildingplan/g, "图纸宝库")
    .replace(/WW village/g, "娜塔族据点");

  function buildTicker() {
    const box = $("#ticker");
    const items = DATA.feed.slice(0, 4);
    box.innerHTML = '<span class="tk-label">最近动态</span>' + items.map((f) =>
      `<span class="tk-item"><time>${hhmm(f.t)}</time><b>${prettyTopic(f.topic)}</b></span>`
    ).join("");
  }

  function buildLegend() {
    const rows = Object.keys(MEMBERS).map((id) => {
      const n = allyV.filter((v) => v.owner === Number(id)).length;
      return `<span><i style="background:${MEMBERS[id].c}"></i>${esc(MEMBERS[id].short)}<b>${n}</b></span>`;
    }).join("");
    $("#legendMembers").innerHTML = rows;
  }

  function buildWorldStats() {
    const rows = [
      [String(myVillages.length), "我方村庄"],
      [fmtInt(myPop), "人口"],
      [fmtCN(myTroops), "军力"],
      [fmtInt(DATA.gold), "金币"],
    ];
    $("#worldstats").innerHTML = rows.map(([v, k]) => `<div><b>${v}</b><span>${k}</span></div>`).join("");
  }

  /* ------------------------------------------------------------ force card */
  function buildForce() {
    const order = [8, 11, 7, 14, 15, 12, 17, 10];
    const rows = order.map((id) => {
      const s = stats[id] || { home: 0, out: 0, villages: 0 };
      return {
        id,
        name: USER[id] ? USER[id].name : "未知",
        home: s.home,
        out: s.out,
        total: s.home + s.out,
        villages: s.villages,
      };
    });
    const max = Math.max(...rows.map((r) => r.total), 1);
    const ours = allyTroops;
    const theirs = rows[0].total;
    const pct = theirs ? Math.max(4, Math.round((ours / theirs) * 100)) : 0;

    const rowHtml = rows.map((r) => {
      const color = MEMBERS[r.id] ? MEMBERS[r.id].c
        : r.id === 8 ? CC.rival : r.id === 17 ? CC.neutral : "#7a8c93";
      const tag = MEMBERS[r.id] ? MEMBERS[r.id].tag
        : r.id === 8 || r.id === 17 ? "非目标" : "邻邦";
      const hw = (r.home / max) * 100;
      const fw = (r.out / max) * 100;
      const name = r.id === 11 ? "zhazha" : r.name;
      const cls = r.id === 8 || r.id === 17 ? "frow rival" : "frow";
      return `<div class="${cls}" title="${esc(name)} · ${r.villages} 村 · 驻外 ${fmtInt(r.out)}">
        <i class="dot" style="background:${color}"></i>
        <span class="nm"><b>${esc(name)}</b><em>${tag}</em></span>
        <span class="track">
          ${r.home ? `<i class="seg home" style="left:0;width:${hw}%;background:${color}"></i>` : ""}
          ${r.out ? `<i class="seg fwd" style="left:${hw}%;width:${fw}%;background:${color}"></i>` : ""}
        </span>
        <span class="val">${r.total ? fmtCN(r.total) : "0"}</span>
      </div>`;
    }).join("");

    $("#force").innerHTML = `
      <div class="balance">
        <div class="bl-labels">
          <span>神圣牛马帝国 <b>${fmtCN(ours)}</b></span>
          <span><b>${fmtCN(theirs)}</b> 武安君</span>
        </div>
        <div class="bl-bar">
          <i class="ours" style="width:${pct}%"></i>
          <i class="theirs" style="width:${100 - pct}%"></i>
        </div>
      </div>
      ${rowHtml}
      <div class="force-legend">
        <span><i style="background:#7f949a"></i>本土驻军</span>
        <span><i style="background:repeating-linear-gradient(115deg,#7f949a 0 2px,transparent 2px 5px)"></i>驻外增援</span>
        <span style="margin-left:auto">${allyV.length} 个联盟据点</span>
      </div>
      <div class="footnote">军力 = 本土 + 已派出增援。8 武安君、17 Istanbul 为<b>非攻击目标</b>；zhazha 主力已前压至渣渣首都。</div>
    `;
  }

  /* ------------------------------------------------------------ natar card */
  function buildNatar() {
    const total = sum(natarV.map((v) => v.nat));
    const withTroops = natarV.filter((v) => v.nat > 0);
    const sorted = withTroops.map((v) => v.nat).sort((a, b) => a - b);
    const median = sorted.length ? sorted[Math.floor(sorted.length / 2)] : 0;
    const taken = 1;
    const remain = treasure.size;

    // 90 天活动
    const end = Math.floor(now() / 86400) * 86400;
    const start = end - 89 * 86400;
    const daily = new Map(DATA.natarDaily.map(([d, n]) => [d, n]));
    const last = DATA.natarDaily.length ? Math.max(...DATA.natarDaily.map((d) => d[0])) : 0;
    const dormant = last ? Math.floor((now() - last) / 86400) : 0;
    const maxDay = Math.max(1, ...DATA.natarDaily.map((d) => d[1]));

    let bars = "";
    let lastMonth = "";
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

    // 守军分布（对数）
    let dots = "";
    let idx = 0;
    const gx = (g) => 15 + (Math.log10(Math.max(10000, g)) - 4) / 3 * 302;
    for (const v of withTroops) {
      const x = gx(v.nat);
      const y = 18 + ((idx * 13) % 25);
      idx += 1;
      if (treasure.has(v.id)) {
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
    const calloutA = gx(1009800);
    const calloutB = gx(3300000);

    const small = withTroops.filter((v) => v.nat < 50000).length;
    const mid = withTroops.filter((v) => v.nat >= 50000 && v.nat < 500000).length;

    // 图纸控制
    const t11 = DATA.artefacts.filter((a) => a.type === 11);
    const groups = [
      { key: "natar", n: 0, c: CC.natar, label: "娜塔族" },
      { key: "us", n: 0, c: "#4fd1c5", label: "我方" },
      { key: "ally", n: 0, c: "#a78bfa", label: "盟友" },
      { key: "other", n: 0, c: "#5b8def", label: "其他" },
    ];
    for (const a of t11) {
      if (a.owner === 3) groups[0].n++;
      else if (a.owner === 7) groups[1].n++;
      else if (MEMBERS[a.owner]) groups[2].n++;
      else groups[3].n++;
    }
    const total11 = groups.reduce((a, g) => a + g.n, 0);
    const R = 33;
    const CIRC = 2 * Math.PI * R;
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
      <div class="nstatus"><i></i><b>休眠</b><span class="sep"></span>最后行动 ${last ? md(last) : "—"} · ${dormant} 天未主动出兵</div>
      <div class="nstats">
        <div><b>${natarV.length}</b><span>据点</span></div>
        <div><b>${fmtCN(total)}</b><span>守军</span></div>
        <div><b>${remain}</b><span>图纸宝库</span></div>
      </div>
      <svg class="strip" viewBox="0 0 330 58" preserveAspectRatio="none">
        <text x="15" y="9" fill="#7f949a" font-size="7.5">${small} 座 ≈ 1.9 万</text>
        <text x="${gx(150000).toFixed(1)}" y="9" text-anchor="middle" fill="#a97672" font-size="7.5">${mid} 座 10–28 万</text>
        <text x="${(calloutA - 5).toFixed(1)}" y="9" text-anchor="end" fill="#b98f4a" font-size="7.5">100万级</text>
        <text x="${calloutB.toFixed(1)}" y="9" text-anchor="end" fill="#f0a29b" font-size="7.5">主城 330万</text>
        <line x1="14" y1="44" x2="318" y2="44" stroke="#1e3035"/>
        ${ticks}
        ${dots}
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
      </div>
      <div class="note-line">娜塔族只在<b>世界奇迹开工后</b>发起波次；当前 ${remain} 座图纸宝库待清剿（已取 ${taken}），其中 1 座守军约 100 万。</div>
    `;
  }

  /* ------------------------------------------------------------ wonder strip */
  function buildWonder() {
    const me = DATA.myww || {};
    const lvl = me.level || 0;
    const building = (DATA.ww || []).some((w) => w.vref === WW_SITE);
    const rival = (DATA.wonders || [])
      .filter((w) => w.owner !== 7 && w.level > 0)
      .sort((a, b) => b.level - a.level)[0];
    const staleDays = rival && rival.updated
      ? Math.floor((DATA.now - rival.updated) / 86400) : 0;
    const rivalName = rival ? cleanName(rival.user || "") : "";
    $("#wonder").innerHTML = `
      <div class="ww-lead">
        <div class="ring" style="--p:${Math.min(100, lvl)}">
          <div class="ring-txt"><b>${lvl}</b><span>奇迹等级</span></div>
        </div>
        <div class="ww-copy">
          <div class="ww-job">世界奇迹 · <em>新都</em></div>
          <div class="ww-meta">Lv ${lvl} / 100 · ${building ? "建造中" : "等待资源"} · 28 | 6</div>
          <span class="tag gold" id="actCount">—</span>
        </div>
      </div>
      <div class="ww-steps">
        <div class="wstep ok"><i>✓</i><b>选址</b><span>新都 · 城防 20</span></div>
        <div class="wstep ok"><i>✓</i><b>主图纸</b><span>已激活</span></div>
        <div class="wstep ok"><i>✓</i><b>盟友图纸</b><span>zhazha</span></div>
        <div class="wstep ok"><i>✓</i><b>Lv1 建成</b><span>04:43 开工</span></div>
        <div class="wstep ${building ? "ok" : "wait"}"><i>${building ? "✓" : "◷"}</i><b>Lv${lvl + 1}</b><span>${building ? "建造中" : "等木料"}</span></div>
      </div>
      <div class="ww-def">
        <div class="dl"><span>防御储备</span><b>${fmtInt(defense)} / 100,000</b></div>
        <div class="dbar"><i style="width:${Math.min(100, defense / 1000)}%"></i></div>
        <div class="dnote">${rivalName
          ? `${rivalName} Lv${rival.level} · 停滞 ${staleDays} 天`
          : "邻邦咸阳 21.2 万 · 7 格外 · 非目标"}</div>
      </div>`;
  }

  /* ------------------------------------------------------------ map */
  const wrap = $("#mapWrap");
  const canvas = $("#map");
  const ctx = canvas.getContext("2d");
  const tip = $("#tip");
  const inspect = $("#inspect");
  let W = 800, H = 600, DPR = 1, FIT = 1;
  const view = { s: 1, tx: 0, ty: 0, ready: false };
  const layers = { territory: true, natar: true, neighbors: true, moves: true, labels: true };
  let hover = null, selected = null;
  const mouse = { x: 0, y: 0, inside: false };
  let drag = null, moved = 0;

  const px = (x) => view.tx + (x + 100.5) * view.s;
  const py = (y) => view.ty + (y + 100.5) * view.s;
  const ux = (sx) => (sx - view.tx) / view.s - 100.5;
  const uy = (sy) => (sy - view.ty) / view.s - 100.5;

  // 地形离屏画布
  const TS = 8;
  const TERR = document.createElement("canvas");
  TERR.width = 201 * TS;
  TERR.height = 201 * TS;
  const tctx = TERR.getContext("2d");
  const TCOL = {
    ".": "#091412", "0": "#0b1714", "1": "#0c1915", "2": "#0a1612",
    "3": "#0d1a16", "4": "#0b1613", "5": "#0d1b16", "6": "#0b1714",
    "7": "#0c1815", "8": "#0a1512",
  };
  const oases = [];
  for (let gy = 0; gy < 201; gy++) {
    const row = DATA.terrain[gy] || "";
    for (let gx = 0; gx < 201; gx++) {
      const ch = row[gx] || ".";
      if (ch === "O" || ch === "P") {
        oases.push({ x: gx - 100, y: gy - 100, big: ch === "P" });
        tctx.fillStyle = TCOL["."];
      } else {
        tctx.fillStyle = TCOL[ch] || TCOL["."];
      }
      tctx.fillRect(gx * TS, gy * TS, TS, TS);
      if ((gx + gy) % 2 === 0) {
        tctx.fillStyle = "rgba(180,255,225,0.012)";
        tctx.fillRect(gx * TS, gy * TS, TS, TS);
      }
    }
  }

  function resize() {
    const r = wrap.getBoundingClientRect();
    W = Math.max(240, r.width);
    H = Math.max(240, r.height);
    DPR = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.round(W * DPR);
    canvas.height = Math.round(H * DPR);
    canvas.style.width = W + "px";
    canvas.style.height = H + "px";
    FIT = Math.min((W - 68) / 201, (H - 68) / 201);
    if (!view.ready) {
      view.s = FIT;
      view.tx = (W - 201 * FIT) / 2;
      view.ty = (H - 201 * FIT) / 2;
      view.ready = true;
    } else {
      view.s = Math.max(FIT, Math.min(view.s, FIT * 8));
      clampView();
    }
  }

  function clampView() {
    const pad = 16;
    const w = 201 * view.s;
    const h = 201 * view.s;
    if (w <= W - 2 * pad) view.tx = (W - w) / 2;
    else view.tx = Math.min(pad, Math.max(W - w - pad, view.tx));
    if (h <= H - 2 * pad) view.ty = (H - h) / 2;
    else view.ty = Math.min(pad, Math.max(H - h - pad, view.ty));
  }

  function hull(pts) {
    if (pts.length < 3) return pts;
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
    lower.pop();
    upper.pop();
    return lower.concat(upper);
  }

  function drawHull(pts, color) {
    if (pts.length < 3) return;
    const h = hull(pts);
    if (h.length < 3) return;
    const cx = sum(h.map((p) => p.x)) / h.length;
    const cy = sum(h.map((p) => p.y)) / h.length;
    const pad = 5.5;
    const ex = h.map((p) => {
      const dx = p.x - cx, dy = p.y - cy;
      const d = Math.hypot(dx, dy) || 1;
      return { x: px(p.x + (dx / d) * pad), y: py(p.y + (dy / d) * pad) };
    });
    const mid = (a, b) => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });
    ctx.beginPath();
    let m0 = mid(ex[ex.length - 1], ex[0]);
    ctx.moveTo(m0.x, m0.y);
    for (let i = 0; i < ex.length; i++) {
      const p = ex[i];
      const m = mid(p, ex[(i + 1) % ex.length]);
      ctx.quadraticCurveTo(p.x, p.y, m.x, m.y);
    }
    ctx.closePath();
    ctx.fillStyle = rgba(color, 0.055);
    ctx.fill();
    ctx.strokeStyle = rgba(color, 0.22);
    ctx.lineWidth = 1;
    ctx.setLineDash([4, 5]);
    ctx.stroke();
    ctx.setLineDash([]);
    const c = { x: px(cx), y: py(cy) };
    const member = MEMBERS[pts.ownerId];
    if (member && view.s > FIT * 1.32) {
      ctx.font = "500 9px -apple-system, 'PingFang SC', sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      const label = `${member.short} · ${pts.length} 村`;
      ctx.lineWidth = 3;
      ctx.strokeStyle = "rgba(5,11,13,.85)";
      ctx.strokeText(label, c.x, c.y);
      ctx.fillStyle = rgba(color, 0.72);
      ctx.fillText(label, c.x, c.y);
    }
  }

  function markerRadius(v) {
    if (v.owner === 3) {
      return Math.min(20, 3 + Math.max(0, Math.log10(Math.max(1, v.nat)) - 4.2) * 7);
    }
    return Math.min(17, 2.8 + Math.sqrt(v.stationed) / 31);
  }

  function drawSupply(x1, y1, x2, y2, color, alpha, t) {
    const dx = x2 - x1, dy = y2 - y1;
    const dist = Math.hypot(dx, dy);
    if (dist < 14) return;
    const cx = (x1 + x2) / 2 - dy * 0.16;
    const cy = (y1 + y2) / 2 + dx * 0.16;
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.quadraticCurveTo(cx, cy, x2, y2);
    ctx.strokeStyle = rgba(color, alpha);
    ctx.lineWidth = 1;
    ctx.setLineDash([2, 5]);
    ctx.lineDashOffset = -((t * 0.012) % 7);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.lineDashOffset = 0;
    // 箭头
    const tx = x2 - cx, ty = y2 - cy;
    const a = Math.atan2(ty, tx);
    ctx.save();
    ctx.translate(x2, y2);
    ctx.rotate(a);
    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.lineTo(-5, 2.6);
    ctx.lineTo(-5, -2.6);
    ctx.closePath();
    ctx.fillStyle = rgba(color, Math.min(0.6, alpha + 0.12));
    ctx.fill();
    ctx.restore();
  }

  const KEY_LABELS = {
    19023: { c: CC.goldSoft, pri: 10 },
    201: { c: "#f08b81", pri: 8 },
    25201: { c: "#c4b2ff", pri: 6 },
    20402: { c: "#7de6dc", pri: 5 },
    18212: { c: "#9bb6ff", pri: 4 },
    2738: { c: "#9bb6ff", pri: 3 },
  };

  let labelRects = [];

  function measureBox(text, x, y, align, size) {
    ctx.font = `500 ${size}px -apple-system, 'PingFang SC', sans-serif`;
    const w = ctx.measureText(text).width;
    const h = size * 1.3;
    const x0 = align === "left" ? x : align === "right" ? x - w : x - w / 2;
    return { x: x0 - 4, y: y - h / 2 - 2, w: w + 8, h: h + 4 };
  }

  function labelFree(box) {
    return !labelRects.some((r) =>
      !(box.x + box.w < r.x || box.x > r.x + r.w || box.y + box.h < r.y || box.y > r.y + r.h));
  }

  function label(text, x, y, color, align, size, force) {
    size = size || 9.5;
    const box = measureBox(text, x, y, align, size);
    if (!force && !labelFree(box)) return;
    labelRects.push(box);
    ctx.font = `500 ${size}px -apple-system, 'PingFang SC', sans-serif`;
    ctx.textAlign = align || "left";
    ctx.textBaseline = "middle";
    ctx.lineWidth = 3;
    ctx.strokeStyle = "rgba(4,9,10,.9)";
    ctx.strokeText(text, x, y);
    ctx.fillStyle = color;
    ctx.fillText(text, x, y);
  }

  function labelAround(text, x, y, color, size, r, priority) {
    const leftFirst = x > W - 150;
    const tries = [];
    const sides = leftFirst ? ["right", "left"] : ["left", "right"];
    for (const side of sides) {
      const dx = side === "left" ? r + 6 : -r - 6;
      tries.push([x + dx, y - r - 6, side]);
      tries.push([x + dx, y + r + 10, side]);
      tries.push([x + dx, y + 1, side]);
    }
    tries.push([x, y - r - 14, "center"]);
    tries.push([x, y + r + 18, "center"]);
    for (const [lx, ly, align] of tries) {
      if (lx < 8 || lx > W - 8) continue;
      if (ly < 8 || ly > H - 8) continue;
      if (labelFree(measureBox(text, lx, ly, align, size))) {
        label(text, lx, ly, color, align, size, true);
        return;
      }
    }
    if (priority) label(text, x + r + 6, y - r - 6, color, "left", size, true);
  }

  function draw(t) {
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    ctx.clearRect(0, 0, W, H);
    labelRects = [];
    ctx.fillStyle = "#050b0a";
    ctx.fillRect(0, 0, W, H);
    ctx.imageSmoothingEnabled = true;
    ctx.drawImage(TERR, view.tx, view.ty, 201 * view.s, 201 * view.s);

    // 暗角
    const vg = ctx.createRadialGradient(W * 0.5, H * 0.45, Math.min(W, H) * 0.25, W * 0.5, H * 0.5, Math.max(W, H) * 0.78);
    vg.addColorStop(0, "rgba(0,0,0,0)");
    vg.addColorStop(1, "rgba(2,6,7,.62)");
    ctx.fillStyle = vg;
    ctx.fillRect(0, 0, W, H);

    // 网格
    for (let g = -100; g <= 100; g += 10) {
      const x = view.tx + (g + 100) * view.s;
      const y = view.ty + (g + 100) * view.s;
      ctx.strokeStyle = g % 50 === 0 ? "rgba(105,205,185,.07)" : "rgba(105,205,185,.028)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(x, view.ty);
      ctx.lineTo(x, view.ty + 201 * view.s);
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(view.tx, y);
      ctx.lineTo(view.tx + 201 * view.s, y);
      ctx.stroke();
    }

    // 绿洲
    for (const o of oases) {
      const x = px(o.x), y = py(o.y);
      if (x < -6 || x > W + 6 || y < -6 || y > H + 6) continue;
      const r = Math.max(1.1, view.s * (o.big ? 0.52 : 0.34));
      ctx.beginPath();
      ctx.moveTo(x, y - r);
      ctx.lineTo(x + r, y);
      ctx.lineTo(x, y + r);
      ctx.lineTo(x - r, y);
      ctx.closePath();
      ctx.fillStyle = o.big ? "rgba(72,166,110,.42)" : "rgba(60,140,96,.3)";
      ctx.fill();
    }

    // 疆域
    if (layers.territory) {
      for (const id of Object.keys(MEMBERS)) {
        const pts = allyV.filter((v) => v.owner === Number(id));
        if (pts.length >= 5) {
          pts.ownerId = Number(id);
          drawHull(pts, MEMBERS[id].c);
        }
      }
    }

    // 增援调动
    if (layers.moves) {
      for (const e of DATA.enforcement) {
        const a = BY.get(e.from), b = BY.get(e.to);
        if (!a || !b) continue;
        if (a.owner === 3 || b.owner === 3) continue;
        const color = MEMBERS[a.owner] ? MEMBERS[a.owner].c : a.owner === 8 ? CC.rival : null;
        if (!color) continue;
        drawSupply(px(a.x), py(a.y), px(b.x), py(b.y), color, a.owner === 8 ? 0.1 : 0.26, t);
      }
    }

    // 娜塔族光晕
    if (layers.natar) {
      ctx.save();
      ctx.globalCompositeOperation = "lighter";
      for (const v of natarV) {
        if (!v.nat) continue;
        const x = px(v.x), y = py(v.y);
        if (x < -40 || x > W + 40 || y < -40 || y > H + 40) continue;
        const r = Math.min(30, 7 + Math.max(0, Math.log10(v.nat) - 4) * 5);
        const g = ctx.createRadialGradient(x, y, 0, x, y, r * 2);
        g.addColorStop(0, "rgba(224,90,78,.10)");
        g.addColorStop(1, "rgba(224,90,78,0)");
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.arc(x, y, r * 2, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
    }

    // 其他玩家
    if (layers.neighbors) {
      for (const v of otherV) {
        const x = px(v.x), y = py(v.y);
        if (x < -12 || x > W + 12 || y < -12 || y > H + 12) continue;
        const r = markerRadius(v);
        const color = v.owner === 8 ? CC.rival : v.owner === 17 ? CC.neutral : CC.other;
        ctx.beginPath();
        ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.fillStyle = rgba(color, v.owner === 8 || v.owner === 17 ? 0.62 : 0.4);
        ctx.fill();
        if (v.owner === 8) {
          ctx.strokeStyle = "rgba(91,141,239,.5)";
          ctx.lineWidth = 1;
          ctx.stroke();
        }
      }
    }

    // 娜塔族
    if (layers.natar) {
      for (const v of natarV) {
        const x = px(v.x), y = py(v.y);
        if (x < -14 || x > W + 14 || y < -14 || y > H + 14) continue;
        const r = markerRadius(v);
        const strong = v.nat > 100000;
        ctx.save();
        ctx.translate(x, y);
        ctx.rotate(Math.PI / 4);
        const side = Math.max(3, r * 1.35);
        ctx.fillStyle = strong ? "rgba(224,90,78,.24)" : "rgba(224,90,78,.1)";
        ctx.strokeStyle = strong ? "rgba(224,90,78,.95)" : "rgba(224,90,78,.55)";
        ctx.lineWidth = 1;
        ctx.fillRect(-side / 2, -side / 2, side, side);
        ctx.strokeRect(-side / 2, -side / 2, side, side);
        ctx.restore();
        if (treasure.has(v.id)) {
          ctx.beginPath();
          ctx.arc(x, y, r + 3.8, 0, Math.PI * 2);
          ctx.strokeStyle = "rgba(242,193,78,.85)";
          ctx.lineWidth = 1;
          ctx.setLineDash([2, 2.5]);
          ctx.stroke();
          ctx.setLineDash([]);
        }
        if (v.id === 201) {
          ctx.beginPath();
          ctx.arc(x, y, r + 6, 0, Math.PI * 2);
          ctx.strokeStyle = "rgba(224,90,78,.28)";
          ctx.lineWidth = 1;
          ctx.stroke();
        }
      }
    }

    // 联盟成员
    for (const v of allyV) {
      const x = px(v.x), y = py(v.y);
      if (x < -16 || x > W + 16 || y < -16 || y > H + 16) continue;
      const r = markerRadius(v);
      const color = MEMBERS[v.owner].c;
      ctx.beginPath();
      ctx.arc(x, y, r + 7.5, 0, Math.PI * 2);
      ctx.fillStyle = rgba(color, 0.045);
      ctx.fill();
      ctx.beginPath();
      ctx.arc(x, y, r + 2.2, 0, Math.PI * 2);
      ctx.fillStyle = rgba(color, 0.12);
      ctx.fill();
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.fillStyle = rgba(color, 0.88);
      ctx.fill();
      ctx.strokeStyle = "rgba(4,10,11,.7)";
      ctx.lineWidth = 1.2;
      ctx.stroke();
      if (v.cap) {
        ctx.beginPath();
        ctx.arc(x, y, Math.max(1.5, r * 0.28), 0, Math.PI * 2);
        ctx.fillStyle = "rgba(5,12,14,.75)";
        ctx.fill();
      }
    }

    // 奇迹选址
    if (wwSite) {
      const x = px(wwSite.x), y = py(wwSite.y);
      const glow = ctx.createRadialGradient(x, y, 0, x, y, 34);
      glow.addColorStop(0, "rgba(242,193,78,.16)");
      glow.addColorStop(1, "rgba(242,193,78,0)");
      ctx.fillStyle = glow;
      ctx.beginPath();
      ctx.arc(x, y, 34, 0, Math.PI * 2);
      ctx.fill();
      const pr = 11 + Math.sin(t / 520) * 2.2;
      ctx.beginPath();
      ctx.arc(x, y, pr, 0, Math.PI * 2);
      ctx.strokeStyle = "rgba(242,193,78,.95)";
      ctx.lineWidth = 1.5;
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(x, y, pr + 6, 0, Math.PI * 2);
      ctx.strokeStyle = "rgba(242,193,78,.22)";
      ctx.lineWidth = 1;
      ctx.stroke();
      ctx.strokeStyle = "rgba(242,193,78,.55)";
      for (let k = 0; k < 4; k++) {
        const a = (Math.PI / 2) * k;
        ctx.beginPath();
        ctx.moveTo(x + Math.cos(a) * (pr + 2), y + Math.sin(a) * (pr + 2));
        ctx.lineTo(x + Math.cos(a) * (pr + 8), y + Math.sin(a) * (pr + 8));
        ctx.stroke();
      }
    }

    // 常驻标签
    if (layers.labels) {
      const ids = Object.keys(KEY_LABELS).sort((a, b) => KEY_LABELS[b].pri - KEY_LABELS[a].pri);
      for (const id of ids) {
        const v = BY.get(Number(id));
        if (!v) continue;
        const x = px(v.x), y = py(v.y);
        if (x < -40 || x > W + 40 || y < -20 || y > H + 20) continue;
        const r = markerRadius(v);
        labelAround(displayName(v), x, y, KEY_LABELS[id].c,
          id === "19023" ? 10.5 : 9.5, r, true);
      }
      if (view.s > FIT * 2.2) {
        for (const v of allyV) {
          if (KEY_LABELS[v.id]) continue;
          const x = px(v.x), y = py(v.y);
          if (x < 0 || x > W || y < 0 || y > H) continue;
          const r = markerRadius(v);
          label(displayName(v), x + r + 4, y + 1, rgba(MEMBERS[v.owner].c, 0.72), "left", 8.5);
        }
      }
    }

    // 悬停 / 选中
    if (hover && hover !== selected) {
      const x = px(hover.x), y = py(hover.y);
      const r = markerRadius(hover) + 4;
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.strokeStyle = "rgba(235,250,250,.55)";
      ctx.lineWidth = 1;
      ctx.setLineDash([3, 3]);
      ctx.stroke();
      ctx.setLineDash([]);
    }
    if (selected) {
      const x = px(selected.x), y = py(selected.y);
      const r = markerRadius(selected) + 7;
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.strokeStyle = "rgba(242,193,78,.85)";
      ctx.lineWidth = 1.2;
      ctx.setLineDash([3, 3]);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.strokeStyle = "rgba(242,193,78,.4)";
      ctx.beginPath();
      ctx.moveTo(x - r - 5, y);
      ctx.lineTo(x - r + 1, y);
      ctx.moveTo(x + r - 1, y);
      ctx.lineTo(x + r + 5, y);
      ctx.moveTo(x, y - r - 5);
      ctx.lineTo(x, y - r + 1);
      ctx.moveTo(x, y + r - 1);
      ctx.lineTo(x, y + r + 5);
      ctx.stroke();
    }
    drawRulers();
  }

  function drawRulers() {
    const x0 = view.tx, y0 = view.ty;
    const x1 = x0 + 201 * view.s, y1 = y0 + 201 * view.s;
    ctx.save();
    ctx.strokeStyle = "rgba(110,205,185,.2)";
    ctx.lineWidth = 1;
    ctx.strokeRect(x0, y0, 201 * view.s, 201 * view.s);
    ctx.font = "500 8px -apple-system, 'PingFang SC', sans-serif";
    ctx.fillStyle = "rgba(140,172,177,.55)";
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    for (let g = -100; g <= 100; g += 20) {
      const x = px(g), y = py(g);
      if (x >= x0 - 1 && x <= x1 + 1) {
        ctx.strokeStyle = "rgba(110,205,185,.16)";
        ctx.beginPath(); ctx.moveTo(x, y0 - 3); ctx.lineTo(x, y0); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(x, y1); ctx.lineTo(x, y1 + 3); ctx.stroke();
        ctx.fillText(g, x, y0 - 13);
        ctx.fillText(g, x, y1 + 6);
      }
      if (y >= y0 - 1 && y <= y1 + 1) {
        ctx.beginPath(); ctx.moveTo(x0 - 3, y); ctx.lineTo(x0, y); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(x1, y); ctx.lineTo(x1 + 3, y); ctx.stroke();
        ctx.textAlign = "right";
        ctx.textBaseline = "middle";
        ctx.fillText(g, x0 - 7, y);
        ctx.textAlign = "left";
        ctx.fillText(g, x1 + 7, y);
        ctx.textAlign = "center";
        ctx.textBaseline = "top";
      }
    }
    ctx.fillStyle = "rgba(120,150,155,.32)";
    ctx.textBaseline = "top";
    ctx.textAlign = "left";
    ctx.fillText("WORLD 201 × 201", x0, y1 + 19);
    ctx.textAlign = "right";
    ctx.fillText("TRAVIANZ · SNAPSHOT", x1, y1 + 19);
    ctx.restore();
  }

  function pick(mx, my) {
    let best = null;
    let bd = Infinity;
    for (const v of V) {
      if (v.owner === 3) {
        if (!layers.natar) continue;
      } else if (!MEMBERS[v.owner]) {
        if (!layers.neighbors) continue;
      }
      const dx = px(v.x) - mx;
      const dy = py(v.y) - my;
      const d = Math.hypot(dx, dy);
      const reach = Math.max(9, markerRadius(v) + 4);
      if (d <= reach && d < bd) {
        bd = d;
        best = v;
      }
    }
    return best;
  }

  function tagsFor(v) {
    const tags = [];
    const T = (cls, txt) => tags.push(`<span class="tag ${cls}">${txt}</span>`);
    if (v.id === 19023) T("gold", "奇迹选址");
    if (v.owner === 3) {
      if (v.id === 201) T("red", "娜塔族主城");
      else if (v.nat >= 500000) T("red", "重兵据点");
      else if (!treasure.has(v.id)) T("red", "娜塔族据点");
    } else if (v.owner === 7) {
      T("cyan", "本号");
    } else if (MEMBERS[v.owner]) {
      T("violet", MEMBERS[v.owner].tag);
    } else if (v.owner === 8 || v.owner === 17) {
      T("blue", "非攻击目标");
    }
    if (v.cap) T("", "首都");
    return tags.join("");
  }

  function tipBody(v) {
    const isN = v.owner === 3;
    const dist = Math.max(Math.abs(v.x - WW_TARGET.x), Math.abs(v.y - WW_TARGET.y));
    const owner = isN ? "娜塔族" : (cleanName(v.user) || "-");
    return `<div class="tt-head"><b>${esc(displayName(v))}</b>${tagsFor(v)}</div>
      <div class="tt-sub">${esc(owner)} · ${v.x} | ${v.y}</div>
      <div class="tt-grid">
        <div><span>${isN ? "守军" : "驻军"}</span><b>${fmtInt(isN ? v.nat : v.stationed)}</b></div>
        <div><span>人口</span><b>${fmtInt(v.pop)}</b></div>
        ${isN
          ? `<div><span>距新都</span><b>${dist} 格</b></div><div><span>类型</span><b>${treasure.has(v.id) ? "图纸" : v.id === 201 ? "主城" : "据点"}</b></div>`
          : `<div><span>本土</span><b>${fmtInt(v.home)}</b></div><div><span>增援</span><b>${fmtInt(v.in)}</b></div>
             <div><span>驻外</span><b>${fmtInt(v.out)}</b></div><div><span>距新都</span><b>${dist} 格</b></div>`}
      </div>`;
  }

  function showTip(v) {
    tip.innerHTML = tipBody(v);
    tip.classList.add("show");
  }
  function hideTip() {
    tip.classList.remove("show");
  }
  function placeTip(mx, my) {
    const tw = tip.offsetWidth || 228;
    const th = tip.offsetHeight || 120;
    let L = mx + 16;
    let T = my + 16;
    if (L + tw > W - 8) L = mx - tw - 16;
    if (T + th > H - 8) T = my - th - 16;
    if (L < 8) L = 8;
    if (T < 8) T = 8;
    tip.style.transform = `translate(${Math.round(L)}px,${Math.round(T)}px)`;
  }

  function select(v) {
    selected = v;
    if (!v) {
      inspect.classList.remove("show");
      inspect.innerHTML = "";
      return;
    }
    const isN = v.owner === 3;
    const dist = Math.max(Math.abs(v.x - WW_TARGET.x), Math.abs(v.y - WW_TARGET.y));
    const grid = isN
      ? `<div><span>守军</span><b>${fmtInt(v.nat)}</b></div>
         <div><span>人口</span><b>${fmtInt(v.pop)}</b></div>
         <div><span>距新都</span><b>${dist} 格</b></div>
         <div><span>类型</span><b>${treasure.has(v.id) ? "图纸" : v.id === 201 ? "主城" : "据点"}</b></div>`
      : `<div><span>驻军</span><b>${fmtInt(v.stationed)}</b></div>
         <div><span>人口</span><b>${fmtInt(v.pop)}</b></div>
         <div><span>本土</span><b>${fmtInt(v.home)}</b></div>
         <div><span>增援</span><b>${fmtInt(v.in)}</b></div>
         <div><span>驻外</span><b>${fmtInt(v.out)}</b></div>
         <div><span>距新都</span><b>${dist} 格</b></div>`;
    inspect.innerHTML = `<button class="x" title="关闭">✕</button>
      <div class="tt-head"><b>${esc(displayName(v))}</b></div>
      <div class="tt-sub">${esc(isN ? "娜塔族" : cleanName(v.user) || "-")} · ${v.x} | ${v.y}</div>
      <div class="tt-tags">${tagsFor(v)}</div>
      <div class="tt-grid">${grid}</div>`;
    inspect.classList.add("show");
    inspect.querySelector(".x").onclick = () => select(null);
  }

  /* ------------------------------------------------------------ events */
  wrap.addEventListener("mousemove", (e) => {
    const r = wrap.getBoundingClientRect();
    mouse.x = e.clientX - r.left;
    mouse.y = e.clientY - r.top;
    mouse.inside = true;
    if (drag) return;
    const v = pick(mouse.x, mouse.y);
    if (v !== hover) {
      hover = v;
      if (v && v !== selected) showTip(v);
      else hideTip();
    }
    if (v && v !== selected) placeTip(mouse.x, mouse.y);
    const wx = Math.round(ux(mouse.x));
    const wy = Math.round(uy(mouse.y));
    $("#coords").textContent =
      Math.abs(wx) <= 100 && Math.abs(wy) <= 100 ? `${wx} | ${wy}` : "—";
  });

  wrap.addEventListener("mouseleave", () => {
    mouse.inside = false;
    hover = null;
    hideTip();
    $("#coords").textContent = "—";
  });

  wrap.addEventListener("mousedown", (e) => {
    if (e.button !== 0) return;
    drag = { x: e.clientX, y: e.clientY, tx: view.tx, ty: view.ty };
    moved = 0;
    wrap.classList.add("dragging");
    hideTip();
  });

  window.addEventListener("mousemove", (e) => {
    if (!drag) return;
    const dx = e.clientX - drag.x;
    const dy = e.clientY - drag.y;
    if (Math.hypot(dx, dy) > 3) moved = 1;
    view.tx = drag.tx + dx;
    view.ty = drag.ty + dy;
    clampView();
  });

  window.addEventListener("mouseup", (e) => {
    if (!drag) return;
    wrap.classList.remove("dragging");
    const wasMoved = moved;
    drag = null;
    if (!wasMoved && e.target === canvas) {
      const r = wrap.getBoundingClientRect();
      const v = pick(e.clientX - r.left, e.clientY - r.top);
      select(v || null);
    } else if (!wasMoved && e.target !== canvas) {
      // 点在遮罩层上不处理
    }
  });

  wrap.addEventListener("wheel", (e) => {
    e.preventDefault();
    const r = wrap.getBoundingClientRect();
    const mx = e.clientX - r.left;
    const my = e.clientY - r.top;
    const f = Math.exp(-e.deltaY * 0.0014);
    zoomAt(mx, my, f);
  }, { passive: false });

  function zoomAt(mx, my, f) {
    const ns = Math.max(FIT * 0.9, Math.min(FIT * 8, view.s * f));
    const k = ns / view.s;
    view.tx = mx - (mx - view.tx) * k;
    view.ty = my - (my - view.ty) * k;
    view.s = ns;
    clampView();
  }

  $("#zin").onclick = () => zoomAt(W / 2, H / 2, 1.35);
  $("#zout").onclick = () => zoomAt(W / 2, H / 2, 1 / 1.35);
  $("#zreset").onclick = () => {
    view.s = FIT;
    view.tx = (W - 201 * FIT) / 2;
    view.ty = (H - 201 * FIT) / 2;
    select(null);
  };

  document.querySelectorAll("#layers button").forEach((b) => {
    b.onclick = () => {
      const k = b.dataset.layer;
      layers[k] = !layers[k];
      b.classList.toggle("on", layers[k]);
      if (!layers[k] && selected) {
        if (k === "natar" && selected.owner === 3) select(null);
        if (k === "neighbors" && !MEMBERS[selected.owner] && selected.owner !== 3) select(null);
      }
    };
  });

  /* ------------------------------------------------------------ boot */
  buildTicker();
  buildLegend();
  buildWorldStats();
  buildForce();
  buildNatar();
  buildWonder();
  tickClock();
  setInterval(tickClock, 1000);

  const ro = new ResizeObserver(() => resize());
  ro.observe(wrap);
  resize();
  select(wwSite);

  let lastFrame = 0;
  function frame(t) {
    if (t - lastFrame > 33) {
      draw(t);
      lastFrame = t;
    }
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
})();

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""末盘监控：武安君洛邑（2738）世界奇迹进度 + 娜塔反扑预警。

每 15 分钟：
  - 读 f99 / bdata，发现奇迹升级完成 → 立刻发邮件（8 小时后娜塔两波）
  - 估算洛邑防御 vs 下一波娜塔进攻，给出“要不要增援”的结论
  - 奇迹停滞超过 72 小时 → 提醒一次

只读数据库，唯一副作用是发邮件。
"""
import json
import os
import subprocess
import sys
import time

TAG = "s4343_"
WW_WID = 2738               # 洛邑 24|87，武安君的奇迹村
WW_OWNER = 8
STATE = "/data/travian-agent/endgame-state.json"
LOG = "/data/travian-agent/endgame.log"

# 娜塔族兵种：攻击力 / 玩家的步防、骑防
ATK = {41: 20, 42: 65, 43: 100, 44: 0, 45: 155, 46: 170}
DI = {1: 35, 2: 65, 3: 40, 4: 20, 5: 65, 6: 80, 7: 30, 8: 60, 9: 40, 10: 80}
DC = {1: 50, 2: 35, 3: 25, 4: 10, 5: 50, 6: 105, 7: 75, 8: 10, 9: 30, 10: 80}

# Automation.php 里的固定编成：[u41..u46] × 2 波
WAVES = {
    80: [[21857, 24180, 27147, 28914, 97, 0], [551, 0, 1898, 839, 202, 132]],
    85: [[22476, 25007, 27928, 29876, 100, 0], [560, 0, 1933, 855, 205, 134]],
    90: [[31345, 35053, 38963, 41843, 141, 0], [771, 0, 2668, 1180, 281, 184]],
    95: [[31720, 35635, 39443, 42506, 144, 0], [771, 0, 2671, 1181, 281, 184]],
    96: [[32885, 37007, 40897, 44130, 150, 0], [795, 0, 2757, 1219, 289, 190]],
    97: [[32940, 37099, 40968, 44235, 150, 0], [794, 0, 2755, 1219, 289, 190]],
    98: [[33521, 37691, 41686, 44953, 152, 0], [812, 0, 2816, 1246, 296, 194]],
    99: [[36251, 40861, 45089, 48714, 165, 0], [872, 0, 3025, 1338, 317, 208]],
}
NAMES = {41: "娜塔步兵", 42: "娜塔弓兵", 43: "娜塔重步", 44: "娜塔侦察", 45: "娜塔骑兵", 46: "娜塔重骑"}


def sql(q):
    p = subprocess.run(
        ["docker", "exec", "travianz-db", "mariadb", "-utravianz", "-ptravianzpass",
         "-h127.0.0.1", "travian", "-N", "-B", "-e", q],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    if p.returncode != 0:
        print(p.stderr, file=sys.stderr)
        return []
    return [line.split("\t") for line in p.stdout.splitlines()]


def num(x):
    try:
        return float(x)
    except Exception:
        return 0.0


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, path)


def log(msg):
    line = "%s  %s" % (time.strftime("%m-%d %H:%M:%S"), msg)
    print(line)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def mail(subject, body):
    try:
        sys.path.insert(0, "/data/travian-agent")
        import keeper
        keeper.send_mail(subject, body)
        log("已发邮件：" + subject)
    except Exception as exc:
        log("邮件失败：%s" % exc)


def wave_troops(level):
    """返回这一级娜塔两波的兵力与进攻力。"""
    if level not in WAVES:
        return None
    total = 0
    offense = 0
    detail = []
    for w in WAVES[level]:
        for i, cnt in enumerate(w):
            unit = 41 + i
            total += cnt
            offense += cnt * ATK.get(unit, 0)
        detail.append(w)
    return {"level": level, "troops": total, "offense": offense, "waves": detail}


def defense_of(vid):
    """村里的守军（含驻外增援）+ 城墙加成。罗马城墙 1.03^等级。"""
    rows = sql("SELECT " + ",".join("u%d" % i for i in range(1, 11)) + " FROM %sunits WHERE vref=%d;" % (TAG, vid))
    dp = dcp = 0.0
    if rows:
        for i, v in enumerate(rows[0]):
            n = int(num(v))
            dp += n * DI.get(i + 1, 0)
            dcp += n * DC.get(i + 1, 0)
    enf = sql("SELECT " + ",".join("u%d" % i for i in range(1, 11)) + " FROM %senforcement WHERE vref=%d;" % (TAG, vid))
    for row in enf or []:
        for i, v in enumerate(row):
            n = int(num(v))
            dp += n * DI.get(i + 1, 0)
            dcp += n * DC.get(i + 1, 0)
    # 城墙：找 31/32/33 号建筑
    fr = sql("SELECT CONCAT_WS(','," + ",".join("f%dt" % i for i in range(19, 41)) + "),"
             "CONCAT_WS(','," + ",".join("f%d" % i for i in range(19, 41)) + ") "
             "FROM %sfdata WHERE vref=%d;" % (TAG, vid))
    wall = 0
    if fr:
        types = [int(num(x)) for x in fr[0][0].split(",")]
        levels = [int(num(x)) for x in fr[0][1].split(",")]
        for t_, l_ in zip(types, levels):
            if t_ in (31, 32, 33):
                wall = max(wall, l_)
    factor = 1.03 ** wall if wall else 1.0
    return {"inf": dp, "cav": dcp, "wall": wall, "factor": factor}



# ===================== 世界终结结算 =====================
VICTORY_HTML = "/data/profile/trstatus/victory.html"
VICTORY_JSON = "/data/profile/trstatus/victory.json"


def _datajs():
    """读前端快照 data.js，避免重复查询。"""
    try:
        with open("/data/profile/trstatus/data.js", encoding="utf-8") as f:
            s = f.read()
        s = s.split("window.DATA=", 1)[1].rstrip().rstrip(";")
        return json.loads(s)
    except Exception:
        return None


def _fmt(n):
    n = int(n)
    if n >= 100000000:
        return "%.2f 亿" % (n / 1e8)
    if n >= 10000:
        return "%.1f 万" % (n / 1e4)
    return "{:,}".format(n)


def natars_eta(vid):
    """Automation.php 会把娜塔反扑的出发时间写进 ww_attacks，直接用真值。"""
    r = sql("SELECT MIN(attack_time) FROM %sww_attacks WHERE vid=%d;" % (TAG, vid))
    try:
        v = int(num(r[0][0])) if r and r[0] and r[0][0] not in ("NULL", "") else 0
    except Exception:
        v = 0
    return v


def victory_check(st):
    # 只认 WW_WID（武安君的洛邑）。以前是"所有奇迹村里取最高级"，
    # 一次手动测试写进 state 后，真到 100 级反而会被跳过。
    rows = sql("SELECT f.vref,v.name,v.owner,f.f99,w.x,w.y "
               "FROM %sfdata f JOIN %svdata v ON v.wref=f.vref "
               "JOIN %swdata w ON w.id=f.vref WHERE f.vref=%d;" % (TAG, TAG, TAG, WW_WID))
    if not rows:
        return
    vref, vname, owner, level, x, y = rows[0]
    level = int(num(level))
    if level < 100:
        return
    if st.get("victory"):
        return
    data = _datajs()
    if not data:
        return
    owner = int(num(owner))
    user = next((u for u in data.get("users", []) if u["id"] == owner), None)
    ali = next((a for a in data.get("alliances", []) if a["id"] == (user or {}).get("alliance")), None)
    uname = (user or {}).get("name") or "?"
    aname = (ali or {}).get("name") or ""
    days = int((time.time() - time.mktime(time.strptime("2026-04-08", "%Y-%m-%d"))) / 86400)

    # ---- 统计各联盟 ----
    vby = {v["id"]: v for v in data.get("villages", [])}
    uby = {u["id"]: u for u in data.get("users", [])}
    aub = {u["id"]: u.get("alliance", 0) for u in data.get("users", [])}
    stats = {}
    for v in data.get("villages", []):
        u = uby.get(v["owner"])
        if not u or v["owner"] == 3:
            continue
        key = u.get("alliance") or 0
        st_ = stats.setdefault(key, {"villages": 0, "pop": 0, "troops": 0, "members": set()})
        st_["villages"] += 1
        st_["pop"] += v.get("pop", 0)
        st_["members"].add(v["owner"])
        uu = (data.get("units") or {}).get(str(v["id"])) or {}
        st_["troops"] += sum(uu.get("troops") or [])
    for e in data.get("enforcement", []):
        src = vby.get(e["from"])
        if not src:
            continue
        u = uby.get(src["owner"])
        if not u or u["id"] == 3:
            continue
        key = u.get("alliance") or 0
        if key in stats:
            stats[key]["troops"] += e.get("n", 0)

    ald = {a["id"]: a for a in data.get("alliances", [])}
    order = sorted(stats.items(), key=lambda kv: -kv[1]["pop"])[:3]

    def aname_of(k):
        a = ald.get(k)
        return a["name"] if a else "无联盟"

    win_alli = (user or {}).get("alliance")
    rows_html = ""
    for i, (k, v) in enumerate(order):
        cls = " class='us'" if k == win_alli else ""
        nm = aname_of(k) + (" ★ 胜者" if k == win_alli else "")
        rows_html += ("<tr%s><td>%d</td><td>%s</td><td>%d</td><td>%s</td><td>%s</td><td>%s</td></tr>"
                      % (cls, i + 1, nm, len(v["members"]),
                         "{:,}".format(v["villages"]), "{:,}".format(v["pop"]), _fmt(v["troops"])))

    players = []
    for u in data.get("users", []):
        if u["id"] == 3:
            continue
        vv = [v for v in data.get("villages", []) if v["owner"] == u["id"]]
        if not vv:
            continue
        players.append({"name": u["name"], "alliance": aname_of(u.get("alliance") or 0),
                        "pop": sum(v.get("pop", 0) for v in vv), "villages": len(vv)})
    players.sort(key=lambda p: -p["pop"])
    p_html = ""
    for i, p in enumerate(players[:10]):
        p_html += ("<tr><td>%d</td><td>%s</td><td>%s</td><td>%s</td><td>%d</td></tr>"
                   % (i + 1, p["name"], p["alliance"], "{:,}".format(p["pop"]), p["villages"]))

    nat = [v for v in data.get("villages", []) if v["owner"] == 3]
    nat_troops = sum(sum(((data.get("units") or {}).get(str(v["id"])) or {}).get("natar") or [])
                     for v in nat)
    arts = len(data.get("artefacts", []))
    total_v = len(data.get("villages", []))

    html = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>世界终结 · %(uname)s</title>
<style>
:root{--bg:#070f11;--card:#0d191c;--line:#1b2d31;--txt:#dce9ea;--dim:#7f949a;--dim2:#5b6f75;--gold:#f2c14e;--teal:#4fd1c5}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(1200px 700px at 50%% -10%%,#132a2e,transparent 60%%),var(--bg);color:var(--txt);
font:14px/1.6 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;min-height:100vh}
.wrap{max-width:960px;margin:0 auto;padding:48px 22px 60px}
.kicker{font-size:11px;letter-spacing:.28em;color:var(--dim2);text-align:center}
h1{font-size:34px;margin:10px 0 6px;text-align:center;letter-spacing:.06em}
h1 em{font-style:normal;color:var(--gold)}
.sub{text-align:center;color:var(--dim);margin-bottom:34px}
.hero{display:flex;gap:22px;align-items:center;background:linear-gradient(160deg,#122326,#0b1719);border:1px solid #2a4548;
border-radius:16px;padding:22px 26px;margin-bottom:22px;box-shadow:0 20px 60px rgba(0,0,0,.35)}
.medal{width:92px;height:92px;border-radius:50%%;flex:0 0 auto;display:grid;place-items:center;font-size:34px;font-weight:700;color:#1a1405;
background:conic-gradient(#f6d98a,#b8862f,#f6d98a);box-shadow:0 0 0 6px rgba(242,193,78,.12),0 0 40px rgba(242,193,78,.25)}
.hero .t{font-size:26px;font-weight:700}
.hero .t em{font-style:normal;color:var(--gold)}
.hero .m{color:var(--dim);font-size:12px;margin-top:4px}
.hero .m b{color:var(--txt);font-weight:500}
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:22px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px}
.kpi b{display:block;font-size:20px;font-variant-numeric:tabular-nums}
.kpi span{font-size:10px;color:var(--dim2);letter-spacing:.08em}
h2{font-size:13px;letter-spacing:.14em;color:var(--dim);margin:26px 0 10px;font-weight:600}
table{width:100%%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:hidden}
th,td{padding:9px 12px;font-size:12px;text-align:left;border-bottom:1px solid rgba(27,45,49,.7)}
th{font-size:10px;color:var(--dim2);letter-spacing:.08em;font-weight:500;background:#0b1618}
tr:last-child td{border-bottom:0}
tr.us td{background:rgba(79,209,197,.06)}
tr.us td:first-child{color:var(--teal)}
.foot{margin-top:34px;color:var(--dim2);font-size:11px;text-align:center}
</style></head><body><div class="wrap">
<div class="kicker">TRAVIANZ · 第 1 世界 · 终章</div>
<h1>世界奇迹 <em>100 级</em> 落成</h1>
<div class="sub">%(day)s · 开服 %(days)d 天</div>

<div class="hero">
  <div class="medal">100</div>
  <div>
    <div class="t"><em>%(uname)s</em> 赢得了这个世界</div>
    <div class="m">联盟 <b>%(aname)s</b> · 奇迹村 <b>%(vname)s</b> (%(x)d|%(y)d) · 100 级</div>
  </div>
</div>

<div class="grid">
  <div class="kpi"><b>%(days)d</b><span>开服天数</span></div>
  <div class="kpi"><b>%(villages)d</b><span>全服村庄</span></div>
  <div class="kpi"><b>%(natro)s</b><span>娜塔族守军</span></div>
  <div class="kpi"><b>%(arts)d</b><span>神器 / 图纸</span></div>
</div>

<h2>联盟终榜</h2>
<table><thead><tr><th>#</th><th>联盟</th><th>成员</th><th>村庄</th><th>人口</th><th>兵力</th></tr></thead>
<tbody>%(alliances)s</tbody></table>

<h2>玩家终榜 · 人口前十</h2>
<table><thead><tr><th>#</th><th>玩家</th><th>联盟</th><th>人口</th><th>村庄</th></tr></thead>
<tbody>%(players)s</tbody></table>

<div class="foot">本页由世界态势图自动生成 · 数据截止 %(day)s<br>
下一个世界见。</div>
</div></body></html>""" % {
        "uname": uname, "aname": aname, "vname": vname, "x": int(num(x)), "y": int(num(y)),
        "day": time.strftime("%Y-%m-%d %H:%M"), "days": days,
        "villages": total_v, "natro": _fmt(nat_troops), "arts": arts,
        "alliances": rows_html, "players": p_html,
    }
    with open(VICTORY_HTML, "w", encoding="utf-8") as f:
        f.write(html)
    with open(VICTORY_JSON, "w", encoding="utf-8") as f:
        json.dump({"winner": uname, "alliance": aname, "village": vname, "x": int(num(x)),
                   "y": int(num(y)), "level": level, "day": time.strftime("%Y-%m-%d %H:%M"),
                   "days": days}, f, ensure_ascii=False)
    st["victory"] = time.strftime("%Y-%m-%d %H:%M")
    save(STATE, st)
    log("世界终结：%s 的 %s 建成 100 级" % (uname, vname))
    mail("[Travian] 世界终结：%s 建成 100 级奇迹" % uname,
         "%s（%s）的 %s 建成 100 级世界奇迹，本世界结束。\n结算页：https://www.rbthusky.cn/trstatus/victory.html"
         % (uname, aname, vname))


def main():
    st = load(STATE, {})
    try:
        victory_check(st)
    except Exception as exc:
        log("victory check failed: %s" % exc)
    rows = sql("SELECT f99 FROM %sfdata WHERE vref=%d;" % (TAG, WW_WID))
    level = int(num(rows[0][0])) if rows else 0
    bd = sql("SELECT level,UNIX_TIMESTAMP(timestamp) FROM %sbdata WHERE wid=%d AND type=40;" % (TAG, WW_WID))
    building = int(num(bd[0][0])) if bd else 0
    started = int(num(bd[0][1])) if bd else 0   # bdata.timestamp = 计划完成时刻
    now = int(time.time())
    if building and started > now:
        st["pred_end"] = started
        st["pred_level"] = building

    prev = int(st.get("level", -1))
    st["level"] = level
    st["building"] = building
    st["checked"] = now

    # 1) 升级完成 → 立刻预警
    pred = int(st.get("pred_end") or 0)
    if pred and prev >= 0 and level > prev:
        early = pred - now
        st["last_shift_min"] = int(early / 60)
        if early > 20 * 60:
            log("⚠ 洛邑 Lv%d 比计划早 %.0f 分钟完成（计划 %s，实际 ~%s）"
                % (level, early / 60.0,
                   time.strftime("%m-%d %H:%M", time.localtime(pred)),
                   time.strftime("%m-%d %H:%M", time.localtime(now))))
        else:
            log("洛邑 Lv%d 按计划完成（计划 %s，实际 ~%s）"
                % (level, time.strftime("%m-%d %H:%M", time.localtime(pred)),
                   time.strftime("%m-%d %H:%M", time.localtime(now))))
        st.pop("pred_end", None)

    if prev >= 0 and level > prev:
        log("洛邑 奇迹 Lv%d → Lv%d" % (prev, level))
        w = wave_troops(level)
        d = defense_of(WW_WID)
        if w:
            eta = natars_eta(WW_WID) or (now + 8 * 3600)
            ratio = w["offense"] / max(1.0, d["inf"] * d["factor"])
            body = [
                "洛邑 奇迹刚刚升到 Lv%d。" % level,
                "娜塔两波约 %s 兵，进攻力 %.0f 万，预计 %s 到。" %
                ("{:,}".format(w["troops"]), w["offense"] / 1e4,
                 time.strftime("%m-%d %H:%M", time.localtime(eta))),
                "洛邑当前防御：步 %.0f 万 / 骑 %.0f 万（城墙 Lv%d，×%.2f）" %
                (d["inf"] / 1e4, d["cav"] / 1e4, d["wall"], d["factor"]),
                "攻防比 %.2f —— %s" % (ratio, verdict(ratio)),
            ]
            need = need_help(w["offense"], d)
            if need:
                body.append(need)
            mail("[Travian] 洛邑 Lv%d 完成，娜塔 8 小时后到" % level, "\n".join(body))
        else:
            mail("[Travian] 洛邑 Lv%d 完成" % level,
                 "这一级不触发娜塔反扑（只有 5 的倍数和 96-99 触发）。")
        st["last_wave_level"] = level

    # 2) 每天 09:00 一份现状
    today = time.strftime("%Y-%m-%d")
    if st.get("daily") != today and time.localtime().tm_hour >= 9:
        d = defense_of(WW_WID)
        nxt = next_trigger(level)
        lines = [
            "洛邑 武安君 奇迹 Lv%d%s" % (level, "（正在升 Lv%d）" % building if building else ""),
            "洛邑防御：步 %.1f 万 / 骑 %.1f 万，城墙 Lv%d（×%.2f）" %
            (d["inf"] / 1e4, d["cav"] / 1e4, d["wall"], d["factor"]),
        ]
        if nxt:
            w = wave_troops(nxt)
            if w:
                lines.append("下一个触发等级 Lv%d：约 %s 兵 / 进攻力 %.0f 万" %
                             (nxt, "{:,}".format(w["troops"]), w["offense"] / 1e4))
                lines.append("按当前防御，攻防比 %s —— %s" %
                             ("%.2f" % (w["offense"] / max(1.0, d["inf"] * d["factor"])),
                              verdict(w["offense"] / max(1.0, d["inf"] * d["factor"]))))
                need = need_help(w["offense"], d)
                if need:
                    lines.append(need)
        if level >= 100:
            lines.append("⚠ 奇迹已到 100 级：全服建造队列会被清空，别再排大工程。")
        mail("[Travian] 末盘日报 · 洛邑 Lv%d" % level, "\n".join(lines))
        st["daily"] = today

    # 3) 停滞 72 小时提醒（每天最多一次）
    if building == 0 and level < 100:
        last = int(st.get("last_level_time") or 0)
        if level != prev or not last:
            st["last_level_time"] = now
        elif now - last > 72 * 3600 and st.get("stall_notified") != today:
            mail("[Travian] 武安君的奇迹停了 3 天",
                 "洛邑 奇迹停在 Lv%d 已超过 72 小时，没有在建造。\n"
                 "可能是资源不够或被娜塔打崩了，建议问一句。" % level)
            st["stall_notified"] = today

    save(STATE, st)


def next_trigger(level):
    n = level + 1
    while n <= 100:
        if n % 5 == 0 or n > 95:
            return n
        n += 1
    return None


def verdict(ratio):
    if ratio < 0.75:
        return "稳（能守住，损失不大）"
    if ratio < 0.95:
        return "吃紧（会掉很多兵）"
    return "危险（可能被打穿，投石车会砸建筑）"


def need_help(offense, d):
    """按“攻防比 0.75”反推需要补多少防御点数，折算成帝骑。"""
    target = offense / 0.75
    cur = d["inf"] * d["factor"]
    if cur >= target:
        return ""
    gap = target - cur
    cav = int(gap / (DI[5] * d["factor"]))
    return ("建议增援：还需约 %s 防御点，≈ %s 帝骑（从新都到洛邑约 1 小时 42 分，"
            "从渣渣副村约 3 小时 22 分）" % ("{:,}".format(int(gap)), "{:,}".format(cav)))


if __name__ == "__main__":
    main()

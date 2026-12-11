#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""世界态势图导出器（只读）。

在服务器上运行：读 s4343_* 表，输出
  /data/travian-agent/out/situation.json   完整快照
  /data/travian-agent/out/viz_history.json 历史存档（增量帧，供 24h 变化 / 7 天趋势）
  /data/profile/trstatus/data.js           前端数据（兼容 v1）

设计原则
- 不写任何游戏表。
- v1 页面忽略新增字段，v2 页面使用它们。
- 所有新功能都包在 try/except 里，失败只会少字段，不会打断主快照。
"""
import json
import os
import re
import subprocess
import sys
import time

TAG = "s4343_"
ALLY = {7, 10, 11, 15, 23}          # 我方 + 托管 + 盟友
MY_UID = 7
SPD = {1: 6, 2: 5, 3: 7, 4: 16, 5: 14, 6: 10, 7: 4, 8: 3, 9: 5, 10: 5, 11: 7}
DIRS = [(0, -1, "北"), (1, -1, "东北"), (1, 0, "东"), (1, 1, "东南"),
        (0, 1, "南"), (-1, 1, "西南"), (-1, 0, "西"), (-1, -1, "西北")]


def sql(q):
    p = subprocess.run(
        ["docker", "exec", "travianz-db", "mariadb", "-utravianz", "-ptravianzpass",
         "-h127.0.0.1", "travian", "-N", "-B", "-e", q],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    if p.returncode != 0:
        print(p.stderr, file=sys.stderr)
        raise SystemExit(1)
    return [line.split("\t") for line in p.stdout.splitlines()]


def num(x):
    try:
        return float(x)
    except Exception:
        return 0.0


def ints(seq):
    return [int(num(v)) for v in seq]


def human(n):
    n = int(n)
    if n >= 100000000:
        return "%.2f亿" % (n / 1e8)
    if n >= 10000:
        return "%.1f万" % (n / 1e4)
    return "{:,}".format(n)


out = {}

# ---- 地形：201x201，字符编码地形图 / 绿洲
rows = sql("SELECT x,y,image,oasistype FROM %swdata;" % TAG)
grid = [["." for _ in range(201)] for _ in range(201)]
for x, y, img, o in rows:
    x, y = int(x), int(y)
    img = img.strip()
    if o and o != "0":
        code = "O" if int(o) <= 9 else "P"      # 小绿洲 / 大绿洲
    elif img.startswith("t") and img[1:].isdigit():
        code = img[1:]
    else:
        code = "."
    grid[y + 100][x + 100] = code
out["terrain"] = ["".join(r) for r in grid]

# ---- 村庄
vs = sql("SELECT v.wref,v.name,v.owner,v.pop,v.capital,v.natar,w.x,w.y,"
         "u.username,IFNULL(u.alliance,0),IFNULL(u.tribe,0),"
         "v.wood,v.clay,v.iron,v.crop,v.maxstore,v.maxcrop "
         "FROM %svdata v JOIN %swdata w ON w.id=v.wref "
         "LEFT JOIN %susers u ON u.id=v.owner ORDER BY v.wref;" % (TAG, TAG, TAG))
villages = []
for r in vs:
    villages.append({
        "id": int(r[0]), "name": r[1], "owner": int(r[2]), "pop": int(num(r[3])),
        "cap": int(num(r[4])), "natar": int(num(r[5])), "x": int(r[6]), "y": int(r[7]),
        "user": r[8], "alliance": int(num(r[9])), "tribe": int(num(r[10])),
        "res": ints(r[11:15]), "maxstore": int(num(r[15])), "maxcrop": int(num(r[16])),
    })
out["villages"] = villages
village_ids = {v["id"] for v in villages}
by_id = {v["id"]: v for v in villages}

# ---- 驻军（u1..u10 玩家，u41..u50 娜塔族）
us = sql("SELECT vref," + ",".join("u%d" % i for i in range(1, 11)) +
         "," + ",".join("u%d" % i for i in range(41, 51)) + ",hero FROM %sunits;" % TAG)
units = {}
for r in us:
    if int(r[0]) not in village_ids:
        continue      # 绿洲 / Nature 的行不需要
    units[r[0]] = {"troops": ints(r[1:11]), "natar": ints(r[11:21]), "hero": int(num(r[21]))}
out["units"] = units


def troops_of(vid):
    u = units.get(str(vid)) or units.get(vid)
    if not u:
        return 0
    return sum(u["troops"]) + sum(u["natar"])


# ---- 玩家 / 联盟
users = []
for r in sql("SELECT id,username,IFNULL(alliance,0),IFNULL(tribe,0),IFNULL(cp,0),"
             "IFNULL(ap,0),IFNULL(dp,0) FROM %susers "
             "WHERE id IN (7,8,10,11,12,14,15,17,23,3);" % TAG):
    users.append({"id": int(r[0]), "name": r[1], "alliance": int(num(r[2])),
                  "tribe": int(num(r[3])), "cp": int(num(r[4])),
                  "ap": int(num(r[5])), "dp": int(num(r[6]))})
out["users"] = users
out["alliances"] = [{"id": int(r[0]), "tag": r[1], "name": r[2]}
                    for r in sql("SELECT id,tag,name FROM %salidata;" % TAG)]

# ---- 神器 / 图纸
arts = []
for r in sql("SELECT id,vref,owner,type,size,active,conquered,name FROM %sartefacts;" % TAG):
    arts.append({"id": int(r[0]), "vref": int(r[1]), "owner": int(r[2]), "type": int(r[3]),
                 "size": int(r[4]), "active": int(num(r[5])),
                 "conquered": int(num(r[6])), "name": r[7]})
out["artefacts"] = arts

# ---- 驻外增援
enf = []
for r in sql("SELECT `from`,vref," + "+".join("u%d" % i for i in range(1, 11)) +
             " FROM %senforcement;" % TAG):
    n = sum(int(num(v)) for v in r[2:])
    if n:
        enf.append({"from": int(r[0]), "to": int(r[1]), "n": n})
out["enforcement"] = enf

# ---- 兵力口径：power = 本土 + 派出去的增援；stationed = 本土 + 驻进来的增援
enf_out = {}
enf_in = {}
for e in enf:
    enf_out[e["from"]] = enf_out.get(e["from"], 0) + e["n"]
    enf_in[e["to"]] = enf_in.get(e["to"], 0) + e["n"]
power_map = {}
for v in villages:
    if v["owner"]:
        power_map[v["owner"]] = power_map.get(v["owner"], 0) + troops_of(v["id"]) + enf_out.get(v["id"], 0)
out["power"] = [[int(k), int(val)] for k, val in sorted(power_map.items())]


def stationed(vid):
    return troops_of(vid) + enf_in.get(vid, 0)


# ---- 在路上
mov = []
for r in sql("SELECT moveid,sort_type,`from`,`to`,endtime,proc FROM %smovement WHERE proc=0;" % TAG):
    mov.append({"id": int(r[0]), "type": int(r[1]), "from": int(r[2]), "to": int(r[3]),
                "end": int(r[4]), "proc": int(r[5])})
out["movement"] = mov

# ---- 来袭预警：非我方发起的、目标是我方村庄的行军
incoming = []
try:
    rows = sql("SELECT m.moveid,m.`from`,m.`to`,m.sort_type,m.endtime,"
               + ",".join("IFNULL(a.t%d,0)" % i for i in range(1, 12))
               + ",IFNULL(a.attack_type,0) FROM %smovement m "
                 "LEFT JOIN %sattacks a ON a.id=m.ref "
                 "WHERE m.proc=0 AND m.sort_type IN (3,4);" % (TAG, TAG))
    for r in rows:
        to_v = by_id.get(int(num(r[2])))
        if not to_v or to_v["owner"] not in ALLY:
            continue
        fr = by_id.get(int(num(r[1])))
        if fr and fr["owner"] in ALLY:
            continue
        n = sum(int(num(x)) for x in r[5:16])
        if n <= 0:
            continue
        incoming.append({
            "from": (fr["name"] if fr else "?").strip(),
            "fromOwner": int(fr["owner"]) if fr else 0,
            "to": to_v["name"], "toId": int(to_v["id"]),
            "eta": int(num(r[4])), "type": int(num(r[3])), "n": n,
            "natar": bool(fr and int(fr["owner"]) == 3),
        })
    incoming.sort(key=lambda x: x["eta"])
except Exception as exc:
    print("warn: incoming failed:", exc, file=sys.stderr)
out["incoming"] = incoming

# ---- 世界奇迹
out["ww"] = [{"id": int(r[0]), "vref": int(r[1]), "level": int(num(r[3])), "type": int(r[2])}
             for r in sql("SELECT id,wid,type,level FROM %sbdata WHERE type=40;" % TAG)]

# ---- 世界奇迹进度（fdata.f99 才是真实等级；bdata 只表示“正在造”）
wonders = []
for r in sql("SELECT f.vref,v.owner,IFNULL(u.username,''),f.f99,f.f99t,f.ww_lastupdate "
             "FROM %sfdata f JOIN %svdata v ON v.wref=f.vref "
             "LEFT JOIN %susers u ON u.id=v.owner WHERE f.f99t=40;" % (TAG, TAG, TAG)):
    wonders.append({"vref": int(r[0]), "owner": int(r[1]), "user": r[2],
                    "level": int(num(r[3])), "updated": int(num(r[5]))})
out["wonders"] = wonders
out["myww"] = next((w for w in wonders if w["owner"] == MY_UID), None)

# ---- 娜塔族行动（按天，最近 90 天）
rows = sql("SELECT FLOOR(n.time/86400)*86400 d,COUNT(*) FROM %sndata n "
           "WHERE n.topic LIKE 'Natars%%' AND n.time>UNIX_TIMESTAMP()-90*86400 "
           "GROUP BY d ORDER BY d;" % TAG)
out["natarDaily"] = [[int(r[0]), int(r[1])] for r in rows]

# ---- 我方对娜塔族村庄的攻击（按小时，最近 7 天）
rows = sql("SELECT FLOOR(n.time/3600)*3600 h,COUNT(*) FROM %sndata n "
           "JOIN %svdata v ON v.wref=n.toWref WHERE v.owner=3 "
           "AND n.time>UNIX_TIMESTAMP()-7*86400 GROUP BY h ORDER BY h;" % (TAG, TAG))
out["natarActivity"] = [[int(r[0]), int(r[1])] for r in rows]

# ---- 最近动态
feed = sql("SELECT n.time,n.topic,v.owner FROM %sndata n "
           "LEFT JOIN %svdata v ON v.wref=n.toWref ORDER BY n.time DESC LIMIT 40;" % (TAG, TAG))
out["feed"] = [{"t": int(r[0]), "topic": r[1], "owner": int(num(r[2]))} for r in feed]

# ---- 作战计划沙盘数据：读 strike-plan + ops-extra，异常安全（失败=缺省 None）
def _ops_load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _ops_eta(wref, x, y, units_, uid):
    """复刻 strike.py 的 ETA 公式：mins = dist*20/speed（SPEED_DIV=3 已折算）。"""
    r = sql("SELECT w.x,w.y FROM %swdata w WHERE w.id=%d;" % (TAG, int(wref)))
    if not r:
        return None
    d = ((int(r[0][0]) - int(x)) ** 2 + (int(r[0][1]) - int(y)) ** 2) ** 0.5
    speeds = []
    for k, v in units_.items():
        if int(v) <= 0:
            continue
        if int(k) == 11:
            h = sql("SELECT unit FROM %shero WHERE uid=%d AND dead=0 ORDER BY level DESC LIMIT 1;" % (TAG, int(uid)))
            speeds.append(SPD.get(int(num(h[0][0])) if h else 5, 5))
        else:
            speeds.append(SPD.get(int(k), 7))
    if not speeds:
        return None
    speed = float(min(speeds))
    cols_t = ",".join("f.f%dt" % i for i in range(1, 41))
    cols_l = ",".join("f.f%d" % i for i in range(1, 41))
    fr = sql("SELECT CONCAT_WS(',',%s),CONCAT_WS(',',%s) FROM %sfdata f WHERE f.vref=%d;" % (cols_t, cols_l, TAG, int(wref)))
    if fr and d >= 20:
        types = [int(float(v)) for v in fr[0][0].split(",")]
        levels = [int(float(v)) for v in fr[0][1].split(",")]
        for t_, l_ in zip(types, levels):
            if t_ == 14 and l_ > 0:
                speed *= (100 + 10 * l_) / 100.0
                break
    return d * 20.0 / speed


def _ops_troops_txt(units_):
    names = {1: "罗马步兵", 2: "禁卫", 3: "帝国兵", 4: "侦察骑士", 5: "帝骑", 6: "凯撒骑士",
             7: "冲车", 8: "火投", 9: "投石手", 10: "官员", 11: "英雄"}
    parts = []
    for k in sorted(units_, key=lambda x: int(x)):
        v = int(units_[k])
        if int(k) == 11:
            parts.append("英雄")
        elif v >= 10000:
            parts.append("%.2f万%s" % (v / 1e4, names.get(int(k), "兵")))
        else:
            parts.append("%d%s" % (v, names.get(int(k), "兵")))
    return "+".join(parts) or "?"


def build_ops():
    plan = _ops_load("/data/travian-agent/strike-plan.json")
    extra = _ops_load("/data/travian-agent/ops-extra.json")
    state = _ops_load("/data/travian-agent/strike-state.json")
    jobs_in = []
    for j in (plan.get("jobs") or []):
        if j.get("mode") not in ("attack", "raid"):
            continue
        uid = int(j.get("uid") or 7)
        jobs_in.append({"id": str(j.get("id")), "side": "zz" if uid == 11 else "me", "uid": uid,
                        "wref": int(j["wref"]), "x": int(j["x"]), "y": int(j["y"]),
                        "at": str(j["at"]), "units": j.get("units") or {}})
    for j in (extra.get("jobs") or []):
        jobs_in.append({"id": str(j.get("id")), "side": str(j.get("side") or "wj"), "uid": int(j.get("uid") or 0),
                        "wref": int(j.get("wref") or 0), "x": int(j["x"]), "y": int(j["y"]),
                        "at": str(j["at"]), "units": j.get("units") or {},
                        "fx": j.get("fx"), "fy": j.get("fy"), "from": j.get("from"),
                        "mins": j.get("mins"), "troops": j.get("troops"), "hero": j.get("hero")})
    if not jobs_in:
        return None
    _pend = [j for j in jobs_in if not (state.get(j["id"]) or {}).get("done")]
    _cur = _pend[-1] if _pend else jobs_in[-1]
    tx, ty = _cur["x"], _cur["y"]
    r = sql("SELECT v.wref FROM %svdata v JOIN %swdata w ON w.id=v.wref WHERE w.x=%d AND w.y=%d;" % (TAG, TAG, tx, ty))
    if not r:
        return None
    vid = int(num(r[0][0]))
    defenders = 0
    u = sql("SELECT " + ",".join("u%d" % i for i in range(41, 51)) + " FROM %sunits WHERE vref=%d;" % (TAG, vid))
    if u:
        defenders = sum(ints(u[0]))
    vmap = {(v["x"], v["y"]): v["id"] for v in villages}
    jobs = []
    for j in jobs_in:
        fx, fy, name = j.get("fx"), j.get("fy"), j.get("from")
        mins, troops, hero = j.get("mins"), j.get("troops"), j.get("hero")
        if fx is None:
            info = sql("SELECT w.x,w.y,v.name FROM %swdata w JOIN %svdata v ON v.wref=w.id WHERE w.id=%d;" % (TAG, TAG, j["wref"]))
            if not info:
                continue
            fx, fy, name = int(info[0][0]), int(info[0][1]), info[0][2]
        if not mins:
            mins = _ops_eta(j["wref"], j["x"], j["y"], j.get("units") or {}, j.get("uid") or 7)
            if not mins:
                continue
            mins = int(round(mins))
        units_ = {k: int(v) for k, v in (j.get("units") or {}).items() if int(v) > 0}
        if not troops:
            troops = _ops_troops_txt(units_)
        if hero is None:
            hero = 1 if units_.get("11") else 0
        st = state.get(j["id"]) or {}
        jobs.append({"id": j["id"], "side": j["side"], "from": name, "vid": vmap.get((fx, fy)),
                     "fx": int(fx), "fy": int(fy),
                     "dep": j["at"].replace(" ", "T") + ":00+08:00", "mins": int(mins),
                     "troops": troops, "hero": int(hero), "sent": 1 if st.get("done") else 0})
    if not jobs:
        return None
    return {"target": {"vid": vid, "x": tx, "y": ty, "defenders": defenders}, "jobs": jobs}


try:
    out["ops"] = build_ops()
except Exception as exc:
    print("warn: build_ops failed:", exc, file=sys.stderr)
    out["ops"] = None

try:
    import json as _json_s
    out["strategy"] = _json_s.load(open("/data/travian-agent/strategy.json", encoding="utf-8"))
except Exception as exc:
    print("warn: strategy load failed:", exc, file=sys.stderr)
    out["strategy"] = None

now = int(time.time())
out["gold"] = int(num(sql("SELECT gold FROM %susers WHERE id=7;" % TAG)[0][0]))

# =====================================================================
# 以下为 v2 增强字段：轨迹 / 威胁热力 / 战略摘要 / 历史回放
# 任何一块失败都只影响它自己，不影响上面的主快照。
# =====================================================================

# ---- 近期调动轨迹（最近 8 小时的战报；含被侦察/被攻击）
try:
    trails = []
    rows = sql("SELECT n.time,n.topic,n.data,n.toWref FROM %sndata n "
               "WHERE n.time>%d AND n.topic LIKE '%% attacks %%' "
               "ORDER BY n.time DESC LIMIT 40;" % (TAG, now - 8 * 3600))
    for r in rows:
        parts = (r[2] or "").split(",")
        if len(parts) < 30:
            continue
        try:
            frm = int(num(parts[1]))
            toowner = int(num(parts[28]))
            to = int(num(parts[29])) or int(num(r[3]))
            sent = sum(int(num(parts[i])) for i in range(3, 14))
        except Exception:
            continue
        trails.append({"t": int(num(r[0])), "from": frm, "to": to,
                       "n": sent, "toOwner": toowner})
    out["trails"] = trails
except Exception as exc:
    print("warn: trails failed:", exc, file=sys.stderr)
    out["trails"] = []

# ---- 威胁热力：敌方兵力在网格上的分布 + 我方最暴露的村
try:
    CELL = 10
    heat = {}
    enemy_v = [v for v in villages if v["owner"] not in ALLY and v["owner"] != 3]
    for v in enemy_v:
        n = stationed(v["id"])
        if n <= 0:
            continue
        cx = int((v["x"] + 100) // CELL)
        cy = int((v["y"] + 100) // CELL)
        heat[(cx, cy)] = heat.get((cx, cy), 0) + n
    # 最近 8 小时打到我方村庄的攻击，加倍计入目标格
    for t in out.get("trails") or []:
        if t.get("toOwner") in ALLY:
            v = by_id.get(t["to"])
            if not v:
                continue
            cx = int((v["x"] + 100) // CELL)
            cy = int((v["y"] + 100) // CELL)
            heat[(cx, cy)] = heat.get((cx, cy), 0) + t.get("n", 0) * 2
    mx = max(heat.values()) if heat else 0
    cells = []
    for (cx, cy), w in heat.items():
        if mx <= 0:
            continue
        nw = (w / mx) ** 0.5
        if nw >= 0.06:
            cells.append([cx, cy, round(nw, 3)])
    cells.sort(key=lambda c: -c[2])
    cells = cells[:240]

    # 暴露度：距离 25 格内的敌军兵力 / (距离+1)
    my_v = [v for v in villages if v["owner"] in ALLY and v["owner"] == MY_UID]
    expo = []
    for v in my_v:
        score = 0.0
        vx = vy = 0.0
        for e in enemy_v:
            d = ((e["x"] - v["x"]) ** 2 + (e["y"] - v["y"]) ** 2) ** 0.5
            if d > 25:
                continue
            n = stationed(e["id"])
            if n <= 0:
                continue
            w = n / (d + 1.0)
            score += w
            vx += (e["x"] - v["x"]) * w
            vy += (e["y"] - v["y"]) * w
        if score > 0:
            dirn = "东" if vx > 0 else "西"
            if vy > 0:
                dirn = ("东南" if vx > 0 else "西南")
            elif vy < 0:
                dirn = ("东北" if vx > 0 else "西北")
            expo.append({"vid": v["id"], "name": v["name"], "x": v["x"], "y": v["y"],
                         "score": int(score), "dir": dirn})
    expo.sort(key=lambda e: -e["score"])
    main_dir = expo[0]["dir"] if expo else "—"
    out["threat"] = {"cell": CELL, "cells": cells, "exposure": expo[:5], "mainDir": main_dir}
except Exception as exc:
    print("warn: threat failed:", exc, file=sys.stderr)
    out["threat"] = None

# ---- 历史快照（增量帧，用于时间轴回放）
HIST = "/data/travian-agent/out/viz_history.json"
MAX_FRAMES = 288          # 15 分钟 × 3 天
cur_state = {}
for v in villages:
    cur_state[v["id"]] = [v["owner"], v["pop"], troops_of(v["id"]) + enf_out.get(v["id"], 0)]

hist = {"base": None, "frames": [], "daily": []}
try:
    with open(HIST, encoding="utf-8") as f:
        hist = json.load(f)
except Exception:
    pass
if not isinstance(hist, dict):
    hist = {"base": None, "frames": [], "daily": []}
hist.setdefault("frames", [])
hist.setdefault("daily", [])


def hist_state(h):
    st = {}
    base = h.get("base") or {}
    for row in base.get("v") or []:
        st[int(row[0])] = [int(row[1]), int(row[2]), int(row[3])]
    for fr in h.get("frames") or []:
        for row in fr.get("c") or []:
            st[int(row[0])] = [int(row[1]), int(row[2]), int(row[3])]
    return st


ally_res = [0, 0, 0, 0]
for v in villages:
    if v["owner"] in ALLY:
        for i in range(4):
            ally_res[i] += v["res"][i]
my_lv = int((out.get("myww") or {}).get("level") or 0)

try:
    prev = hist_state(hist) if hist.get("base") else {}
    if not hist.get("base"):
        hist["base"] = {"t": now, "v": [[vid, s[0], s[1], s[2]] for vid, s in sorted(cur_state.items())],
                        "a": ally_res, "w": my_lv}
        prev = dict(cur_state)
    changed = []
    for vid in sorted(cur_state):
        a = prev.get(vid)
        b = cur_state[vid]
        if a != b:
            changed.append([vid, b[0], b[1], b[2]])
    # 兵力变动不一定变 pop/owner，所以还要单独比较
    # a = 我方四种资源总量，w = 我的奇迹等级（回归摘要要用）
    hist["frames"].append({"t": now, "c": changed, "a": ally_res, "w": my_lv})
    while len(hist["frames"]) > MAX_FRAMES:
        # 把最老的一帧并进 base，保证 base + frames 始终可重建
        old = hist["frames"].pop(0)
        base_map = {int(r[0]): r for r in hist["base"]["v"]}
        for row in old.get("c") or []:
            base_map[int(row[0])] = row
        hist["base"]["v"] = [base_map[k] for k in sorted(base_map)]
        hist["base"]["t"] = old["t"]
    with open(HIST, "w", encoding="utf-8") as f:
        json.dump(hist, f, ensure_ascii=False, separators=(",", ":"))
except Exception as exc:
    print("warn: history failed:", exc, file=sys.stderr)

# =====================================================================
# 最近战报（M4）：解码 ndata 的攻击报告
# =====================================================================
def _s(parts, a, b):
    tot = 0
    for x in parts[a:b]:
        try:
            tot += int(float(x))
        except Exception:
            pass
    return tot


def _parse_battle(data):
    """ndata.data 的布局（Automation.php:2273）：
       0 uid 1 村 2 部落 | 3-12 出兵 13-22 阵亡 | 23-26 缴获 | 27 bounty
       28 防守方 uid 29 村 30 名 | 34 防守部落 | 之后 6 组「10 兵 + 10 死 + 1 标记」
    """
    p = (data or "").split(",")
    if len(p) < 56:
        return None
    try:
        atk = _s(p, 3, 13)
        atk_dead = _s(p, 13, 23)
        loot = [_s(p, 23 + i, 24 + i) for i in range(4)]
        d_owner = int(float(p[28]))
        d_wref = int(float(p[29]))
        d_name = p[30].strip()
    except Exception:
        return None
    d_sum = d_dead = 0
    for k in range(6):
        base = 35 + k * 21
        d_sum += _s(p, base, base + 10)
        d_dead += _s(p, base + 10, base + 20)
    return {"atk": atk, "atkDead": atk_dead, "loot": loot,
            "dOwner": d_owner, "dWref": d_wref, "dName": d_name,
            "def": d_sum, "defDead": d_dead}


battles = []
try:
    ally = ",".join(str(u) for u in ALLY)
    rows = sql("SELECT n.topic,n.time,n.data FROM %sndata n "
               "WHERE n.uid IN (%s) AND n.topic LIKE '%%attacks%%' "
               "ORDER BY n.time DESC LIMIT 40;" % (TAG, ally))
    seen = set()
    for topic, t, data in rows:
        key = (int(t) // 60, topic)
        if key in seen:
            continue
        b = _parse_battle(data)
        if not b:
            continue
        # 报告是发给"参战的一方"，所以 uid 过滤已保证其中一方是我们；
        # 用数据里的攻方 uid 判断方向。
        f_owner = None
        try:
            f_owner = int(float(data.split(",")[0]))
        except Exception:
            pass
        side = "atk" if f_owner in ALLY else "def"
        if side == "atk":
            mine, mine_dead, theirs, theirs_dead = b["atk"], b["atkDead"], b["def"], b["defDead"]
            fv = by_id.get(int(float(data.split(",")[1]))) if data else None
            fname = fv["name"] if fv else topic.split(" attacks ")[0]
            tname = b["dName"] or topic.split(" attacks ")[-1]
            tvid = b["dWref"]
        else:
            mine, mine_dead, theirs, theirs_dead = b["def"], b["defDead"], b["atk"], b["atkDead"]
            dv = by_id.get(b["dWref"])
            fowner_v = by_id.get(int(float(data.split(",")[1])))
            fname = fowner_v["name"] if fowner_v else topic.split(" attacks ")[0]
            tname = dv["name"] if dv else b["dName"]
            tvid = b["dWref"]
        if not mine and not theirs:
            continue
        loot_sum = sum(b["loot"])
        if theirs and theirs_dead >= theirs:
            res = "全歼"
        elif not theirs:
            res = "空村" if loot_sum else "无守军"
        elif mine and mine_dead / float(mine) < 0.15:
            res = "大胜"
        elif mine and mine_dead / float(mine) < 0.4:
            res = "惨胜"
        elif loot_sum:
            res = "得手"
        else:
            res = "失利"
        tv = by_id.get(tvid) or {}
        battles.append({
            "id": len(battles) + 1, "t": int(t), "topic": topic,
            "from": fname, "to": tname, "x": tv.get("x"), "y": tv.get("y"),
            "side": side, "my": mine, "myDead": mine_dead,
            "their": theirs, "theirDead": theirs_dead,
            "loot": b["loot"], "res": res,
        })
        seen.add(key)
        if len(battles) >= 5:
            break
except Exception as exc:
    print("warn: battles failed:", exc, file=sys.stderr)
out["battles"] = battles

# =====================================================================
# 回归摘要 / 下一步 / 任务链（M0 / M1 / M5）
# =====================================================================
LOG_DIR = "/data/travian-agent"


def _series(key):
    """历史里某个标量随时间的变化：[(t, value)]。"""
    pts = []
    base = hist.get("base") or {}
    if key in base:
        pts.append((int(base.get("t") or 0), base[key]))
    for fr in hist.get("frames") or []:
        if key in fr:
            pts.append((int(fr["t"]), fr[key]))
    pts.sort()
    return pts


def _at(pts, ts):
    val = None
    for t, v in pts:
        if t <= ts:
            val = v
        else:
            break
    return val


def _state_at(ts):
    st = {}
    base = hist.get("base") or {}
    if int(base.get("t") or 0) <= ts:
        for row in base.get("v") or []:
            st[int(row[0])] = row
    for fr in hist.get("frames") or []:
        if int(fr["t"]) > ts:
            break
        for row in fr.get("c") or []:
            st[int(row[0])] = row
    return st


def _log_since(path, t0, needle=None):
    """按 'MM-DD HH:MM:SS' 前缀过滤日志，返回命中行（时间戳, 行）。"""
    hits = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                m = re.match(r"^(\d\d-\d\d \d\d:\d\d:\d\d)", line)
                if not m:
                    continue
                try:
                    t = int(time.mktime(time.strptime("2026-" + m.group(1), "%Y-%m-%d %H:%M:%S")))
                except Exception:
                    continue
                if t < t0:
                    continue
                if needle and needle not in line:
                    continue
                hits.append((t, line))
    except Exception:
        pass
    return hits


def _supply_since(t0):
    trips = 0
    acc = [0, 0, 0]
    for _, line in _log_since(os.path.join(LOG_DIR, "ww-supply.log"), t0):
        m = re.search(r"本轮共发 木 ([\d,]+) / 泥 ([\d,]+) / 铁 ([\d,]+)，去 (\d+) 个村", line)
        if not m:
            continue
        acc[0] += int(m.group(1).replace(",", ""))
        acc[1] += int(m.group(2).replace(",", ""))
        acc[2] += int(m.group(3).replace(",", ""))
        trips += int(m.group(4))
    return {"trips": trips, "wood": acc[0], "clay": acc[1], "iron": acc[2]}


def _idle_since(t0):
    """奇迹等料的小时数（按小时去重，日志每 10 分钟一条会重复）+ 最近一次成功排产。"""
    hours = set()
    for t, _ in _log_since(os.path.join(LOG_DIR, "ww.log"), t0, "差料"):
        hours.add(t // 3600)
    last_ok = None
    for t, _ in _log_since(os.path.join(LOG_DIR, "ww.log"), 0, "已排产"):
        last_ok = t
    return len(hours), last_ok


def _ww_level_series():
    """反推奇迹等级时间线。

    三个来源：
    - fdata.ww_lastupdate：本级完成的时间点（最可靠）
    - ww.log「已排产 LvN，预计 ... 完成」：在造期间是 N-1
    - 当前等级
    """
    pts = [(now, my_lv)]
    lu = int((out.get("myww") or {}).get("updated") or 0)
    if 0 < lu < now:
        pts.append((lu, my_lv))
        pts.append((0, max(0, my_lv - 1)))
    for t, line in _log_since(os.path.join(LOG_DIR, "ww.log"), 0, "已排产"):
        m = re.search(r"已排产 Lv(\d+)", line)
        if not m:
            continue
        n = int(m.group(1))
        pts.append((t, n - 1))
        m2 = re.search(r"预计 (\d\d-\d\d \d\d:\d\d) 完成", line)
        if m2:
            try:
                t2 = int(time.mktime(time.strptime("2026-" + m2.group(1), "%Y-%m-%d %H:%M")))
                pts.append((t2, n))
            except Exception:
                pass
    pts.sort()
    return pts


def _mil_since(t0):
    ally = ",".join(str(u) for u in ALLY)
    inc = sql("SELECT COUNT(*) FROM %sndata n JOIN %svdata v ON v.wref=n.toWref "
              "WHERE v.owner IN (%s) AND n.topic LIKE '%%attacks%%' AND n.time>%d;"
              % (TAG, TAG, ally, t0))
    outg = sql("SELECT COUNT(*) FROM %sndata n JOIN %svdata v ON v.wref=n.toWref "
               "WHERE v.owner IN (3,12) AND n.topic LIKE '%%attacks%%' AND n.time>%d;"
               % (TAG, TAG, t0))
    return int(num(inc[0][0])), int(num(outg[0][0]))


res_series = _series("a")
ww_series = _series("w")
ww_pts = _ww_level_series()
res_now = [sum(v["res"][i] for v in villages if v["owner"] in ALLY) for i in range(4)]
now_tr = sum(power_map.get(u, 0) for u in ALLY)

digest = {"now": {"res": res_now, "ww": my_lv, "troops": now_tr}, "win": []}
for h in (3, 6, 12, 24):
    t0 = now - h * 3600
    a0 = _at(res_series, t0)
    w0 = _at(ww_series, t0)
    if w0 is None:
        w0 = _at(ww_pts, t0)
    st0 = _state_at(t0)
    old_tr = sum(int(r[3]) for r in st0.values() if int(r[1]) in ALLY) if st0 else None
    inc, outg = _mil_since(t0)
    idle, last_ok = _idle_since(t0)
    digest["win"].append({
        "h": h,
        "ww": {"from": w0 if w0 is not None else None, "to": my_lv},
        "res": ([res_now[i] - a0[i] for i in range(4)] if a0 else None),
        "supply": _supply_since(t0),
        "mil": {"in": inc, "out": outg, "troopsFrom": old_tr, "troopsNow": now_tr},
        "idle": idle,
        "lastBuild": last_ok,
    })
out["digest"] = digest


def _cost(level):
    php = ('include "/var/www/html/GameEngine/Data/buidata.php";'
           'echo json_encode($bid40[%d]);' % int(level))
    try:
        p = subprocess.run(["docker", "exec", "travianz-web", "php", "-r", php],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           universal_newlines=True)
        d = json.loads(p.stdout)
        return [int(d["wood"]), int(d["clay"]), int(d["iron"])]
    except Exception:
        return None


def _ww_slots(vid):
    """奇迹村仓库：[(等级, 是否仓库)]，返回已满 Lv20 的仓库数。"""
    cols_t = ",".join("f%d" % i + "t" for i in range(19, 41))
    cols_l = ",".join("f%d" % i for i in range(19, 41))
    r = sql("SELECT CONCAT_WS(',',%s),CONCAT_WS(',',%s) FROM %sfdata WHERE vref=%d;"
            % (cols_t, cols_l, TAG, int(vid)))
    if not r:
        return 0, 0
    ty = [int(float(x)) for x in r[0][0].split(",")]
    lv = [int(float(x)) for x in r[0][1].split(",")]
    wh = [(l, t, i + 19) for i, (t, l) in enumerate(zip(ty, lv)) if t == 10 and l > 0]
    return sum(1 for l, _, _ in wh if l >= 20), len(wh)


nxt = {"primary": None, "secondary": None}
try:
    wv = int((out.get("myww") or {}).get("vref") or 0)
    if wv:
        vv = by_id.get(wv) or {}
        cost = _cost(my_lv + 1) if my_lv < 100 else None
        stock = (vv.get("res") or [0, 0, 0, 0])[:3]
        fly = sql("SELECT IFNULL(SUM(s.wood),0),IFNULL(SUM(s.clay),0),IFNULL(SUM(s.iron),0) "
                  "FROM %ssend s JOIN %smovement m ON m.ref=s.id AND m.sort_type=0 AND m.proc=0 "
                  "WHERE m.`to`=%d;" % (TAG, TAG, wv))[0]
        fly = [int(num(x)) for x in fly]
        q = sql("SELECT level,timestamp FROM %sbdata WHERE wid=%d AND field=99;" % (TAG, wv))
        wh20, whn = _ww_slots(wv)
        if my_lv >= 100:
            nxt["primary"] = {"kind": "done", "title": "奇迹已到 100",
                              "detail": "本世界结束，去写战报吧。", "auto": True}
        elif q:
            eta = int(num(q[0][1]))
            nxt["primary"] = {
                "kind": "wait",
                "title": "等 Lv%s 造完" % q[0][0],
                "detail": "队列里排着奇迹，预计 %s 完成。这期间不用做任何事。"
                          % time.strftime("%H:%M", time.localtime(eta)),
                "auto": True}
        elif cost and all(stock[i] + fly[i] >= cost[i] for i in range(3)):
            miss = [max(0, cost[i] - stock[i] - fly[i]) for i in range(3)]
            nxt["primary"] = {
                "kind": "auto",
                "title": "开造 Lv%d" % (my_lv + 1),
                "detail": "料已够（木 %s / 泥 %s / 铁 %s），ww_up 每 10 分钟检查，最迟 10 分钟内自动开造。"
                          % tuple(human(x) for x in cost),
                "auto": True}
        elif cost:
            miss = [max(0, cost[i] - stock[i] - fly[i]) for i in range(3)]
            names = ["木", "泥", "铁"]
            lack = "、".join("%s %s" % (names[i], human(miss[i])) for i in range(3) if miss[i] > 0)
            nxt["primary"] = {
                "kind": "supply",
                "title": "补运 %s" % lack,
                "detail": "新都库存 木 %s / 泥 %s / 铁 %s，在途 木 %s / 泥 %s / 铁 %s；ww_supply 每 10 分钟按缺口发车。"
                          % (human(stock[0]), human(stock[1]), human(stock[2]),
                             human(fly[0]), human(fly[1]), human(fly[2])),
                "auto": True,
                "cmd": "python3 /data/travian-agent/ww_supply.py"}
        # 备选：只给"不占奇迹时间"的事
        if whn and wh20 < whn and not q:
            nxt["secondary"] = {"kind": "queue", "title": "空档升仓库 %d/%d 已满 Lv20" % (wh20, whn),
                                "detail": "奇迹此刻没在造，正好把这几个小时用掉；有料时自动让路。",
                                "auto": True}
        elif vv and vv.get("maxcrop") and vv["res"][3] >= vv["maxcrop"] * 0.9:
            nxt["secondary"] = {"kind": "crop", "title": "粮仓 %d%%，溢出外运中"
                                % round(vv["res"][3] * 100.0 / vv["maxcrop"]),
                                "detail": "crop_overflow 每 2 小时往外运一次，不用管。", "auto": True}
except Exception as exc:
    print("warn: next failed:", exc, file=sys.stderr)
out["next"] = nxt

quests = []
try:
    d6 = next((w for w in digest["win"] if w["h"] == 6), None)
    d24 = next((w for w in digest["win"] if w["h"] == 24), None)
    supply24 = (d24["supply"]["wood"] + d24["supply"]["clay"] + d24["supply"]["iron"]) if d24 else 0
    wh20, whn = _ww_slots(int((out.get("myww") or {}).get("vref") or 0)) if out.get("myww") else (0, 0)
    idle24 = d24["idle"] if d24 else 0

    def _q(qid, title, done, note, cur=None, goal=None):
        prog = None
        if cur is not None and goal:
            prog = max(0.0, min(1.0, float(cur) / float(goal)))
        quests.append({"id": qid, "title": title, "done": bool(done), "note": note,
                       "prog": round(prog, 3) if prog is not None else (1.0 if done else 0.0)})

    _q("lv20", "新都 Lv6 → 20", my_lv >= 20, "12-12 05:39", min(my_lv, 20) - 6, 14)
    _q("supply", "运力 > 100 万/天", supply24 >= 1000000,
       "24h 实发 %s" % human(supply24), supply24, 1000000)
    _q("lv50", "Lv20 → 50", my_lv >= 50, "12-15 11:24", min(my_lv, 50) - 20, 30)
    _q("wh", "仓库 5 槽 Lv20", wh20 >= whn and whn > 0, "%d/%d" % (wh20, whn), wh20, whn)
    _q("idle", "零空转 24h", idle24 == 0 and my_lv > 0, "等料 %d 小时" % idle24,
       1 if idle24 == 0 else 0, 1)
    _q("lv70", "Lv50 → 70", my_lv >= 70, "12-19 04:42", min(my_lv, 70) - 50, 20)
    _q("lv100", "Lv70 → 100", my_lv >= 100, "12-28 04:00", max(0, my_lv - 70), 30)
except Exception as exc:
    print("warn: quests failed:", exc, file=sys.stderr)
out["quests"] = quests
out["questNow"] = next((q["id"] for q in quests if not q["done"]), None)

# ---- 24 小时变化（从历史里重建 24h 前的状态）
delta = {"hours": 24, "troops": {}, "villages": {}}
try:
    target = now - 86400
    st = {}
    base = hist.get("base") or {}
    for row in base.get("v") or []:
        st[int(row[0])] = [int(row[1]), int(row[2]), int(row[3])]
    for fr in hist.get("frames") or []:
        if fr["t"] <= target:
            for row in fr.get("c") or []:
                st[int(row[0])] = [int(row[1]), int(row[2]), int(row[3])]
    now_tr, old_tr, now_v, old_v = {}, {}, {}, {}
    for v in villages:
        if not v["owner"]:
            continue
        now_tr[v["owner"]] = now_tr.get(v["owner"], 0) + troops_of(v["id"]) + enf_out.get(v["id"], 0)
        now_v[v["owner"]] = now_v.get(v["owner"], 0) + 1
        row = st.get(v["id"])
        if row and row[0] == v["owner"]:
            old_tr[v["owner"]] = old_tr.get(v["owner"], 0) + row[2]
            old_v[v["owner"]] = old_v.get(v["owner"], 0) + 1
    for uid in set(list(now_tr) + list(old_tr)):
        if uid in ALLY or uid == 8 or uid == 17:
            delta["troops"][str(uid)] = [now_tr.get(uid, 0), old_tr.get(uid, 0)]
            delta["villages"][str(uid)] = [now_v.get(uid, 0), old_v.get(uid, 0)]
except Exception as exc:
    print("warn: delta failed:", exc, file=sys.stderr)
out["delta"] = delta

# ---- 7 天趋势（每天一条）
try:
    today = int(now // 86400 * 86400)
    friend = set(ALLY) | {8, 17}
    ally_tr = sum(power_map.get(u, 0) for u in friend)
    my_pop = sum(v["pop"] for v in villages if v["owner"] == MY_UID)
    rival_tr = sum(val for u, val in power_map.items() if u not in friend and u != 3)
    row = [today, ally_tr, rival_tr, my_pop]
    if hist["daily"] and hist["daily"][-1][0] == today:
        hist["daily"][-1] = row          # 当天数据每轮刷新，避免首帧口径残留
    else:
        hist["daily"].append(row)
        hist["daily"] = hist["daily"][-30:]
    with open(HIST, "w", encoding="utf-8") as f:
        json.dump(hist, f, ensure_ascii=False, separators=(",", ":"))
    out["trend"] = hist["daily"]
except Exception as exc:
    print("warn: trend failed:", exc, file=sys.stderr)
    out["trend"] = []

# ---- 战略摘要（规则生成，不编造）
try:
    friend = set(ALLY) | {8, 17}
    ally_tr = sum(power_map.get(u, 0) for u in friend)
    rival_tr = sum(val for u, val in power_map.items() if u not in friend and u != 3)
    ratio = ally_tr / float(rival_tr) if rival_tr else 9.9
    if ratio >= 1.3:
        stance = "稳中偏强"
    elif ratio >= 0.9:
        stance = "势均力敌"
    else:
        stance = "处于劣势"

    tdir = (out.get("threat") or {}).get("mainDir") or "—"

    # 瓶颈：仓储将满 or 最缺的资源
    names = ["木材", "泥砖", "铁", "粮食"]
    totals = [0, 0, 0, 0]
    boom = []
    for v in villages:
        if v["owner"] != MY_UID:
            continue
        for i in range(4):
            totals[i] += v["res"][i]
        cap = v["maxstore"] if v["maxstore"] else 1
        if v["res"][0] >= cap * 0.95 or v["res"][1] >= cap * 0.95 or v["res"][2] >= cap * 0.95:
            boom.append(v["name"])
    if boom:
        bottle = "仓储将满：%s" % "、".join(boom[:2])
    else:
        i = min(range(4), key=lambda k: totals[k])
        bottle = "最紧的是%s（合计 %s）" % (names[i], human(totals[i]))

    # 今日重点
    focus = ""
    ops = out.get("ops")
    if ops and ops.get("jobs"):
        sent = sum(1 for j in ops["jobs"] if j.get("sent"))
        import datetime as _dt
        arr = max(_dt.datetime.strptime(j["dep"][:19], "%Y-%m-%dT%H:%M:%S").timestamp() + j["mins"] * 60 for j in ops["jobs"])
        focus = "%s 多路合击：已发 %d/%d" % (time.strftime("%H:%M", time.localtime(arr)), sent, len(ops["jobs"]))
    elif out.get("myww"):
        focus = "新都奇迹 Lv%d，等资源冲下一级" % out["myww"]["level"]
    else:
        focus = "维持训练与资源周转"

    out["summary"] = {
        "stance": stance, "ratio": round(ratio, 2),
        "ally": ally_tr, "rival": rival_tr,
        "threatDir": tdir, "bottleneck": bottle, "focus": focus,
    }
except Exception as exc:
    print("warn: summary failed:", exc, file=sys.stderr)
    out["summary"] = None

out["now"] = now

# ---- 落盘
with open("/data/travian-agent/out/situation.json", "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, separators=(",", ":"))

static_dir = "/data/profile/trstatus"
try:
    os.makedirs(static_dir, exist_ok=True)
    tmp = os.path.join(static_dir, ".data.js.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("window.DATA=" + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";\n")
    os.replace(tmp, os.path.join(static_dir, "data.js"))
except Exception as exc:
    print("warn: failed to write static files:", exc, file=sys.stderr)

print("ok", {k: (len(v) if hasattr(v, "__len__") else v) for k, v in out.items()})

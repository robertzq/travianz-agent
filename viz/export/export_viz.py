#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""世界态势图导出器（只读）。

在服务器上运行：读 s4343_* 表，输出
  /data/travian-agent/out/situation.json   完整快照
  /data/travian-agent/out/viz_history.json 回放历史（增量帧）
  /data/profile/trstatus/data.js           前端数据（兼容 v1）
  /data/profile/trstatus/history.json      前端回放数据

设计原则
- 不写任何游戏表。
- v1 页面忽略新增字段，v2 页面使用它们。
- 所有新功能都包在 try/except 里，失败只会少字段，不会打断主快照。
"""
import json
import os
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


try:
    prev = hist_state(hist) if hist.get("base") else {}
    if not hist.get("base"):
        hist["base"] = {"t": now, "v": [[vid, s[0], s[1], s[2]] for vid, s in sorted(cur_state.items())]}
        prev = dict(cur_state)
    changed = []
    for vid in sorted(cur_state):
        a = prev.get(vid)
        b = cur_state[vid]
        if a != b:
            changed.append([vid, b[0], b[1], b[2]])
    # 兵力变动不一定变 pop/owner，所以还要单独比较
    hist["frames"].append({"t": now, "c": changed})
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
    # 回放数据单独一个文件，避免 data.js 太大
    tmp2 = os.path.join(static_dir, ".history.json.tmp")
    with open(tmp2, "w", encoding="utf-8") as f:
        json.dump(hist, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp2, os.path.join(static_dir, "history.json"))
except Exception as exc:
    print("warn: failed to write static files:", exc, file=sys.stderr)

print("ok", {k: (len(v) if hasattr(v, "__len__") else v) for k, v in out.items()})

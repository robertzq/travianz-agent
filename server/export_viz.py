#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""导出世界态势图所需的只读快照。

在服务器上运行（需要能 docker exec travianz-db），输出
/data/travian-agent/out/situation.json，供 viz/index.html 使用。
不写任何游戏表。
"""
import json
import os
import subprocess
import sys
import time

TAG = "s4343_"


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

# ---- 驻军（u1..u10 玩家，u41..u50 娜塔族）
us = sql("SELECT vref," + ",".join("u%d" % i for i in range(1, 11)) +
         "," + ",".join("u%d" % i for i in range(41, 51)) + ",hero FROM %sunits;" % TAG)
units = {}
for r in us:
    if int(r[0]) not in village_ids:
        continue      # 绿洲 / Nature 的行不需要
    units[r[0]] = {"troops": ints(r[1:11]), "natar": ints(r[11:21]), "hero": int(num(r[21]))}
out["units"] = units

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
out["myww"] = next((w for w in wonders if w["owner"] == 7), None)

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

out["gold"] = int(num(sql("SELECT gold FROM %susers WHERE id=7;" % TAG)[0][0]))
out["now"] = int(time.time())

with open("/data/travian-agent/out/situation.json", "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, separators=(",", ":"))

# 同步生成静态页数据，写临时文件后原子替换，避免访问到半截 data.js
static_dir = "/data/profile/trstatus"
try:
    os.makedirs(static_dir, exist_ok=True)
    tmp = os.path.join(static_dir, ".data.js.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("window.DATA=" + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";\n")
    os.replace(tmp, os.path.join(static_dir, "data.js"))
except Exception as exc:
    print("warn: failed to write data.js:", exc, file=sys.stderr)

print("ok", {k: (len(v) if hasattr(v, "__len__") else v) for k, v in out.items()})

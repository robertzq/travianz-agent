#!/usr/bin/env python3
"""新都(19023) 仓库槽 20/29/35 自动升到 Lv20。cron 每 2 分钟。
奇迹村 f99t=40，金币完工/NPC置换均被服务端禁用，只能靠自然时间排队。"""
import json
import os
import re
import shlex
import subprocess
import time

BASE = "https://travian.rbthusky.cn"
JAR = "/data/travian-agent/cookies.txt"
WID = 19023
SLOTS = [20, 29, 35]
TARGET = 20
DB = "travian"
PFX = "s4343_"
LOG = "/data/travian-agent/wh_upgrade.log"

def sh(cmd, timeout=90):
    try:
        r = subprocess.run(cmd, shell=True, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=timeout)
        return r.stdout.decode("utf-8", "replace").strip()
    except Exception:
        return ""

_SEQ = [0]


def sql(q):
    # 临时文件名带 PID+序号：固定 /tmp/wh.sql 在同机并发时会互相覆盖（keeper.py 踩过）
    _SEQ[0] += 1
    tmp = "/tmp/wh-%d-%d.sql" % (os.getpid(), _SEQ[0])
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(q)
    out = sh("docker exec -i travianz-db mariadb -utravianz -ptravianzpass "
             "-h127.0.0.1 --default-character-set=utf8mb4 -N -B " + DB + " < " + tmp +
             "; rm -f " + tmp)
    return [l.split("\t") for l in out.splitlines() if l.strip()]

def log(m):
    line = time.strftime("%Y-%m-%d %H:%M:%S") + " " + m
    print(line)
    try:
        with open(LOG, "a") as f:
            f.write(line + "\n")
    except Exception:
        pass

def get_checker():
    sid = sh("awk '/PHPSESSID/{print $7}' " + JAR + " | tail -1")
    if not sid:
        return None
    raw = sh('docker exec travianz-web sh -c "cat /tmp/sess_' + sid + '"')
    m = re.search(r'(?<![a-z])checker\|s:\d+:"([^"]*)"', raw)
    return m.group(1) if m else None

def ww_state():
    """(奇迹等级, 库存[木泥铁], 下一级成本[木泥铁] 或 None)。"""
    r = sql("SELECT f99 FROM " + DB + "." + PFX + "fdata WHERE vref=" + str(WID))
    if not r:
        return None, None, None
    lv = int(float(r[0][0]))
    s = sql("SELECT ROUND(wood),ROUND(clay),ROUND(iron) FROM " + DB + "." + PFX +
            "vdata WHERE wref=" + str(WID))[0]
    stock = [int(float(x)) for x in s]
    if lv >= 100:
        return lv, stock, None
    php = ('include "/var/www/html/GameEngine/Data/buidata.php";'
           'echo json_encode($bid40[%d]);' % (lv + 1))
    out = sh("docker exec travianz-web php -r " + shlex.quote(php))
    try:
        d = json.loads(out)
        return lv, stock, [int(d["wood"]), int(d["clay"]), int(d["iron"])]
    except Exception:
        return lv, stock, None


def main():
    busy = set()
    for row in sql("SELECT field FROM " + DB + "." + PFX + "bdata WHERE wid=" + str(WID)):
        try:
            busy.add(int(row[0]))
        except Exception:
            pass

    # 队列纪律：奇迹和仓库共用 3 个建造槽（BASIC 1 + INNER 1 + PLUS 1），
    # 建造时间已经是这条赛道的物理下限，仓库绝不能抢奇迹的槽。
    lv, stock, cost = ww_state()
    if lv is None:
        log("ERR 读不到奇迹状态")
        return
    if 99 in busy:
        log("奇迹 Lv%d 正在建造，仓库让路" % lv)
        return
    if cost and all(stock[i] >= cost[i] for i in range(3)):
        log("奇迹 Lv%d 料已够（%s），仓库让路" % (lv, "/".join("{:,}".format(x) for x in stock)))
        return
    if len(busy) >= 2:
        log("已有 %d 个建造任务，留槽给奇迹，跳过" % len(busy))
        return
    if busy & set(SLOTS):
        log("仓库已在队列（%s），不并行" % ",".join(str(x) for x in sorted(busy)))
        return

    sh('curl -s -k -b ' + JAR + ' -c ' + JAR + ' -o /dev/null "' + BASE + '/dorf2.php?newdid=' + str(WID) + '"')
    ck = get_checker()
    if not ck:
        log("ERR 无 checker，需要重新登录")
        return
    cols = ",".join("f%d,f%dt" % (s, s) for s in SLOTS)
    r = sql("SELECT " + cols + " FROM " + DB + "." + PFX + "fdata WHERE vref=" + str(WID))
    if not r:
        log("ERR 读 fdata 失败")
        return
    st = r[0]
    done = 0
    for i, s in enumerate(SLOTS):
        lv, t = int(st[i * 2]), int(st[i * 2 + 1])
        if lv >= TARGET:
            done += 1
            continue
        if s in busy:
            log("槽%d Lv%d type%d 队列中" % (s, lv, t))
            continue
        if lv == 0 and t == 0:
            sh('curl -s -k -b ' + JAR + ' -c ' + JAR + ' -o /dev/null "' + BASE + '/dorf2.php?id=' + str(s) + '&a=10&c=' + ck + '"')
            log("槽%d 发起建仓库" % s)
            ck = get_checker() or ck
        elif t == 10:
            sh('curl -s -k -b ' + JAR + ' -c ' + JAR + ' -o /dev/null "' + BASE + '/dorf2.php?a=' + str(s) + '&c=' + ck + '"')
            log("槽%d 发起 Lv%d -> Lv%d" % (s, lv, lv + 1))
            ck = get_checker() or ck
        else:
            log("槽%d Lv%d type%d 状态异常，跳过" % (s, lv, t))
    if done == len(SLOTS):
        log("DONE 3 个仓库全部 Lv%d" % TARGET)

if __name__ == "__main__":
    main()

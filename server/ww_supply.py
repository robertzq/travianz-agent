#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把木/泥/铁持续送进奇迹村（新都 19023）。

为什么需要：新都只有 1 块木田（2,400/h），升级材料全靠商队运。之前是手工
一趟趟发，Lv7 就因为缺 4.4 万木空等了一夜。这条赛道上**建造时间是物理下限**，
任何一小时的空转都是纯亏损。

规则：
- 只运木/泥/铁，粮由 crop_overflow.py 往外运
- 目标 = 仓库上限 × 95%（库存 + 在途 一起算），填满即停，不多运
- 出发村按距离从近到远，各自保留 5,000 底仓
- 每次每个出发村最多一批（市场剩余运力内）

由 cron 每 10 分钟跑一次：
  */10 * * * * flock -n /var/lock/travian-supply.lock python3 /data/travian-agent/ww_supply.py
"""
import math
import sys
import time

sys.path.insert(0, "/data/travian-agent")
import keeper  # noqa: E402
import strike  # noqa: E402

TAG = keeper.TAG
LOG = "/data/travian-agent/ww-supply.log"

KEEP_BACK = 5000          # 出发村每种资源保留的底仓
FILL = 0.95               # 目的村最多填到仓库上限的 95%
MAX_DONORS = 16           # 单次最多发几个村，控制单次运行时长
MIN_TRIP = 1500           # 小于这个量不值得发一趟


def log(msg):
    line = "%s  %s" % (time.strftime("%m-%d %H:%M:%S"), msg)
    print(line)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def one(q):
    r = keeper.sql(q)
    return r[0][0] if r and r[0] else None


def my_uids():
    return sorted(int(u) for u in strike.ACCOUNTS)


def find_ww():
    """我方等级最高的奇迹村。"""
    rows = keeper.sql(
        "SELECT f.vref, f.f99 FROM %s_fdata f JOIN %s_vdata v ON v.wref=f.vref "
        "WHERE f.f99t=40 AND v.owner IN (%s) ORDER BY f.f99 DESC LIMIT 1;"
        % (TAG, TAG, ",".join(str(u) for u in my_uids())))
    if not rows:
        return None, 0
    return int(rows[0][0]), int(float(rows[0][1]))


def ww_cost(level):
    """bid40[level] 的木/泥/铁（游戏自己的表）。"""
    php = ('include "/var/www/html/GameEngine/Data/buidata.php";'
           'echo json_encode($bid40[%d]);' % int(level))
    out = keeper.sh('docker exec travianz-web php -r %s'
                    % ("'" + php.replace("'", "'\\''") + "'"))
    import json
    try:
        d = json.loads(out)
        return int(d["wood"]), int(d["clay"]), int(d["iron"])
    except Exception:
        return None


def market_of(wref):
    """返回 (槽位, 等级)；没有市场返回 (None, 0)。"""
    cols_t = ",".join("f.f%dt" % i for i in range(19, 41))
    cols_l = ",".join("f.f%d" % i for i in range(19, 41))
    r = keeper.sql("SELECT CONCAT_WS(',',%s),CONCAT_WS(',',%s) FROM %s_fdata f "
                   "WHERE f.vref=%d;" % (cols_t, cols_l, TAG, int(wref)))
    if not r:
        return None, 0
    ty = [int(float(x)) for x in r[0][0].split(",")]
    lv = [int(float(x)) for x in r[0][1].split(",")]
    for i, t in enumerate(ty):
        if t == 17 and lv[i] > 0:
            return 19 + i, lv[i]
    return None, 0


def merchants_out(wref):
    used = one("SELECT IFNULL(SUM(s.merchant),0) FROM %s_send s "
               "JOIN %s_movement m ON m.ref=s.id AND m.sort_type=0 AND m.proc=0 "
               "AND m.`from`=%d;" % (TAG, TAG, int(wref)))
    return int(float(used or 0))


def inflight_to(ww):
    r = keeper.sql("SELECT IFNULL(SUM(s.wood),0),IFNULL(SUM(s.clay),0),IFNULL(SUM(s.iron),0) "
                   "FROM %s_send s JOIN %s_movement m ON m.ref=s.id AND m.sort_type=0 "
                   "AND m.proc=0 WHERE m.`to`=%d;" % (TAG, TAG, int(ww)))
    if not r:
        return [0, 0, 0]
    return [int(float(x)) for x in r[0]]


def send(from_wref, slot, ww, amounts):
    before = int(float(one("SELECT IFNULL(MAX(moveid),0) FROM %s_movement;" % TAG) or 0))
    keeper.curl('-b %s -c %s -L -o /dev/null "%s/dorf1.php?newdid=%d"'
                % (keeper.JAR, keeper.JAR, keeper.BASE, from_wref))
    data = {"id": slot, "ft": "mk1", "getwref": ww,
            "r1": amounts[0], "r2": amounts[1], "r3": amounts[2], "r4": 0,
            "send3": 1, "s1": "ok"}
    parts = " ".join('--data-urlencode "%s=%s"' % (k, v) for k, v in data.items())
    keeper.curl('-b %s -c %s -L -X POST "%s/build.php" %s'
                % (keeper.JAR, keeper.JAR, keeper.BASE, parts), timeout=90)
    after = int(float(one("SELECT IFNULL(MAX(moveid),0) FROM %s_movement;" % TAG) or 0))
    return after > before


def main():
    dry = "--dry-run" in sys.argv
    ww, level = find_ww()
    if not ww:
        log("找不到我方奇迹村，退出")
        return
    if level >= 100:
        log("奇迹已 100 级，退出")
        return

    row = keeper.sql("SELECT ROUND(wood),ROUND(clay),ROUND(iron),ROUND(maxstore) "
                     "FROM %s_vdata WHERE wref=%d;" % (TAG, ww))
    if not row:
        return
    stock = [int(float(x)) for x in row[0][:3]]
    maxstore = int(float(row[0][3] or 0))
    if maxstore <= 0:
        log("仓库上限为 0，退出")
        return

    nxt = ww_cost(level + 1)
    if not nxt:
        log("取 Lv%d 造价失败" % (level + 1))
        return

    fly = inflight_to(ww)
    target = int(maxstore * FILL)
    deficit = [max(0, target - stock[i] - fly[i]) for i in range(3)]
    if sum(deficit) < MIN_TRIP:
        log("Lv%d 库存 %s + 在途 %s 已够（上限 %s），不发货"
            % (level, "/".join("{:,}".format(x) for x in stock),
               "/".join("{:,}".format(x) for x in fly), "{:,}".format(maxstore)))
        return

    names = ("木", "泥", "铁")
    log("Lv%d 库存 %s，在途 %s，缺口 木 %s / 泥 %s / 铁 %s（下 1 级需 木 %s 泥 %s 铁 %s）"
        % (level, "/".join("{:,}".format(x) for x in stock),
           "/".join("{:,}".format(x) for x in fly),
           "{:,}".format(deficit[0]), "{:,}".format(deficit[1]), "{:,}".format(deficit[2]),
           "{:,}".format(nxt[0]), "{:,}".format(nxt[1]), "{:,}".format(nxt[2])))

    # 我方所有村（排除奇迹村本身），带坐标与库存
    owners = ",".join(str(u) for u in my_uids())
    rows = keeper.sql(
        "SELECT v.wref,v.owner,w.x,w.y,ROUND(v.wood),ROUND(v.clay),ROUND(v.iron) "
        "FROM %s_vdata v JOIN %s_wdata w ON w.id=v.wref "
        "WHERE v.owner IN (%s) AND v.wref<>%d;" % (TAG, TAG, owners, ww))
    wwpos = keeper.sql("SELECT w.x,w.y FROM %s_wdata w WHERE w.id=%d;" % (TAG, ww))[0]
    wx, wy = int(wwpos[0]), int(wwpos[1])

    cands = []
    for r in rows:
        wref, owner = int(r[0]), int(r[1])
        x, y, st = int(r[2]), int(r[3]), [int(float(r[4])), int(float(r[5])), int(float(r[6]))]
        avail = [max(0, st[i] - KEEP_BACK) for i in range(3)]
        if sum(avail) < MIN_TRIP:
            continue
        cands.append((math.hypot(x - wx, y - wy), wref, owner, avail))
    cands.sort()

    sent = 0
    total = [0, 0, 0]
    for dist, wref, owner, avail in cands:
        if sum(deficit) < MIN_TRIP or sent >= MAX_DONORS:
            break
        if not strike.use_account({"uid": owner}) or not keeper.ensure_login():
            log("账号 %d 登录失败，跳过" % owner)
            continue
        slot, lvl = market_of(wref)
        if not slot:
            continue
        cap = max(0, lvl - merchants_out(wref)) * 1500
        if cap < MIN_TRIP:
            continue

        # 一辆车三种资源混装：按缺口比例分，避免"先把泥运满、木还饿着"
        amounts = [0, 0, 0]
        room = cap
        dsum = float(sum(deficit))
        for i in range(3):
            take = min(avail[i], deficit[i], int(room * deficit[i] / dsum) if dsum else 0)
            amounts[i] = int(take // 500) * 500
        # 分完还有空位（取整损耗 / 某村缺某种料），按剩余缺口补齐
        room = cap - sum(amounts)
        for i in sorted(range(3), key=lambda k: -deficit[k]):
            if room < 500:
                break
            take = min(avail[i] - amounts[i], deficit[i] - amounts[i], room)
            take = int(take // 500) * 500
            if take >= 500:
                amounts[i] += take
                room -= take
        total_amt = sum(amounts)
        if total_amt < MIN_TRIP:
            continue
        desc = " ".join("%s %s" % (names[i], "{:,}".format(amounts[i]))
                        for i in range(3) if amounts[i])
        if dry:
            log("[DRY] %d(%d 格) → %d：%s" % (wref, round(dist), ww, desc))
        elif send(wref, slot, ww, amounts):
            log("✓ %d(%d 格) → %d：%s（%d 商人）"
                % (wref, round(dist), ww, desc, total_amt // 1500))
            sent += 1
            for i in range(3):
                deficit[i] = max(0, deficit[i] - amounts[i])
                total[i] += amounts[i]
        else:
            log("✗ %d → %d 发货失败（市场槽 %d，运力 %d）" % (wref, ww, slot, cap))

    if any(total):
        log("本轮共发 木 %s / 泥 %s / 铁 %s，去 %d 个村"
            % ("{:,}".format(total[0]), "{:,}".format(total[1]),
               "{:,}".format(total[2]), sent))


if __name__ == "__main__":
    main()

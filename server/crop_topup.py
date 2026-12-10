#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""存兵村粮食补给：把粮从"粮多到浪费"的村运给"兵多吃空"的村。

背景：渣渣（uid 11）有 6.9 万帝骑驻在 34254/34228 两个资源村，
这两个村粮产不到 2k/h、消耗 15 万/h，粮仓天天见底，兵会饿死。
其余十几个村粮仓是满的（1.4M~2.0M）在白白溢出。

规则：
  1. 找出驻兵村（u1..u10 合计 > TROOP_MIN），粮 < LOW_PCT 就补；
  2. 补给源按"粮最多、且超过 HIGH_PCT"挑，一次最多市场一批（30k）；
  3. 只在本账号内运（跨账号要切 session，交给别的脚本）。
"""
import json
import os
import re
import sys
import time

sys.path.insert(0, "/data/travian-agent")
import keeper  # noqa: E402

TAG = keeper.TAG
AGENT = "/data/travian-agent"
LOG = "/data/travian-agent/crop-topup.log"
TROOP_MIN = 3000        # 兵数超过这个就算"存兵村"
LOW_PCT = 0.35          # 存兵村粮低于 35% 就补
WATCH = {34228, 34254}  # 兵出去打野、回来前也要预备粮的村
WATCH_LOW = 0.55        # 这些村低于 55% 就补（回来的兵会立刻吃）
HIGH_PCT = 0.70         # 粮源村粮高于 70% 才肯出
BATCH = 30000           # 市场 Lv20 一批


def log(msg):
    line = "%s  %s" % (time.strftime("%m-%d %H:%M:%S"), msg)
    print(line)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def setup_account(uid):
    """切到某个账号的会话；DB 前缀/站点仍用主配置（keeper.CFG）。"""
    creds = AGENT + "/.config/zhazha.json"
    try:
        a = json.load(open(AGENT + "/.config/alt_accounts.json", encoding="utf-8")).get("zhazha")
        if a:
            obj = {"username": a["username"], "password": a["password"],
                   "host": keeper.CFG.get("travian_host", ""), "uid": a["uid"]}
            with open(creds, "w", encoding="utf-8") as f:
                json.dump(obj, f, ensure_ascii=False)
            os.chmod(creds, 0o600)
    except Exception:
        pass
    keeper.MY_UID = int(uid)
    keeper.CREDS = creds
    keeper.JAR = AGENT + "/zhazha/cookies.txt"
    try:
        os.makedirs(AGENT + "/zhazha", exist_ok=True)
        os.chmod(AGENT + "/zhazha", 0o700)
    except Exception:
        pass


def market_level(wref):
    cols_t = ",".join("f.f%dt" % i for i in range(19, 41))
    cols_l = ",".join("f.f%d" % i for i in range(19, 41))
    r = keeper.sql("SELECT CONCAT_WS(',',%s),CONCAT_WS(',',%s) FROM %s_fdata f WHERE f.vref=%d;"
                   % (cols_t, cols_l, TAG, int(wref)))
    if not r:
        return 0
    ty = [int(float(x)) for x in r[0][0].split(",")]
    lv = [int(float(x)) for x in r[0][1].split(",")]
    for t, l in zip(ty, lv):
        if t == 17:
            return l
    return 0


def free_merchants(wref, level):
    used = keeper.sql("SELECT IFNULL(SUM(s.merchant),0) FROM %s_send s "
                      "JOIN %s_movement m ON m.ref=s.id AND m.sort_type=0 AND m.proc=0 "
                      "AND m.`from`=%d;" % (TAG, TAG, int(wref)))
    used = int(float(used[0][0])) if used else 0
    return max(0, level - used)


def main():
    setup_account(11)          # 存兵村都在渣渣（uid 11）
    troops = ",".join("u%d" % i for i in range(1, 11))
    rows = keeper.sql(
        "SELECT v.wref,v.name,ROUND(v.crop),v.maxcrop,%s FROM %s_units u "
        "JOIN %s_vdata v ON v.wref=u.vref WHERE v.owner=%d;"
        % (("ROUND(" + "+".join("u.%s" % c for c in troops.split(",")) + ")"),
           TAG, TAG, keeper.MY_UID))
    if not rows:
        return
    store, sources = [], []
    for r in rows:
        wref, name = int(r[0]), r[1]
        crop, cap = int(float(r[2])), int(float(r[3]))
        if not cap:
            continue
        n = int(float(r[4]))
        pct = crop / float(cap)
        if n >= TROOP_MIN and pct < LOW_PCT:
            store.append((wref, name, crop, cap, n, pct))
        elif wref in WATCH and pct < WATCH_LOW:
            store.append((wref, name, crop, cap, n, pct))
        elif pct >= HIGH_PCT:
            sources.append((wref, name, crop, cap, pct))
    if not store:
        return
    sources.sort(key=lambda s: -s[2])

    if not keeper.ensure_login():
        log("登录失败")
        return

    moved = 0
    for wref, name, crop, cap, n, pct in store:
        need = int(cap * 0.75) - crop
        if need < 5000:
            continue
        for sw, sname, scrop, scap, spct in sources:
            if sw == wref or scrop < 100000:
                continue
            lvl = market_level(sw)
            if lvl <= 0:
                continue
            m = free_merchants(sw, lvl)
            if m <= 0:
                continue
            amount = min(BATCH, m * 1500, need, scrop - int(scap * HIGH_PCT))
            amount = int(amount // 100 * 100)
            if amount < 1000:
                continue
            before = keeper.sql("SELECT IFNULL(MAX(moveid),0) FROM %s_movement;" % TAG)[0][0]
            keeper.curl('-b %s -c %s -L -o /dev/null "%s/dorf1.php?newdid=%d"'
                        % (keeper.JAR, keeper.JAR, keeper.BASE, sw))
            slot = None
            cols = ",".join("f%d" % i for i in range(19, 41))
            cols_t = ",".join("f%dt" % i for i in range(19, 41))
            r2 = keeper.sql("SELECT CONCAT_WS(',',%s),CONCAT_WS(',',%s) FROM %s_fdata WHERE vref=%d;"
                            % (cols_t, cols, TAG, sw))
            ty = [int(float(x)) for x in r2[0][0].split(",")]
            for i, t in enumerate(ty):
                if t == 17:
                    slot = 19 + i
                    break
            if not slot:
                continue
            data = {"id": slot, "ft": "mk1", "getwref": wref,
                    "r1": 0, "r2": 0, "r3": 0, "r4": amount, "send3": 1, "s1": "ok"}
            parts = " ".join('--data-urlencode "%s=%s"' % (k, v) for k, v in data.items())
            html = keeper.curl('-b %s -c %s -L -X POST "%s/build.php" %s'
                               % (keeper.JAR, keeper.JAR, keeper.BASE, parts), timeout=90)
            after = keeper.sql("SELECT IFNULL(MAX(moveid),0) FROM %s_movement;" % TAG)[0][0]
            if int(float(after)) > int(float(before)):
                log("补粮 %s(%s, %d%%) ← %s：%s 粮"
                    % (name, wref, round(pct * 100), sname, "{:,}".format(amount)))
                need -= amount
                moved += 1
            else:
                errs = [re.sub(r"<[^>]+>", "", e).strip()
                        for e in re.findall(r'class="error"[^>]*>(.*?)</(?:span|div)>', html, re.S)]
                log("补粮失败 %s ← %s：%s" % (name, sname,
                                           "; ".join(e for e in errs[:2] if e) or "未查到行军"))
            if need < 5000:
                break
            time.sleep(1)
    if moved == 0:
        log("没有需要补的存兵村")


if __name__ == "__main__":
    main()

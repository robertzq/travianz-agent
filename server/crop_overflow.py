#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""奇迹村粮仓溢出 → 把多余的粮运给最缺粮的自家村。

背景：新都（奇迹村）15 块粮田、只有 1 块木田，粮长期顶在 960,000 上限，
每小时白白浪费约 9k。这里在粮 ≥90% 时，用市场把粮运出去。

只做一件事：市场运粮（build.php ft=mk1），不花金币。
"""
import json
import os
import re
import sys
import time

sys.path.insert(0, "/data/travian-agent")
import keeper  # noqa: E402

TAG = keeper.TAG
STATE = "/data/travian-agent/crop-overflow-state.json"
LOG = "/data/travian-agent/crop-overflow.log"
THRESHOLD = 0.90          # 粮 ≥90% 才开始运
MAX_TRIPS = 1             # 每次最多一批（市场容量内）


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
    return r[0][0] if r else None


def market_slot(wref):
    cols_t = ",".join("f.f%dt" % i for i in range(19, 41))
    cols_l = ",".join("f.f%d" % i for i in range(19, 41))
    r = keeper.sql("SELECT CONCAT_WS(',',%s),CONCAT_WS(',',%s) FROM %s_fdata f WHERE f.vref=%d;"
                   % (cols_t, cols_l, TAG, int(wref)))
    if not r:
        return None, 0
    ty = [int(float(x)) for x in r[0][0].split(",")]
    lv = [int(float(x)) for x in r[0][1].split(",")]
    for t, l in zip(ty, lv):
        if t == 17 and l > 0:
            return 19 + ty.index(t), l
    return None, 0


def merchant_capacity(wref):
    slot, lvl = market_slot(wref)
    if not lvl:
        return 0
    used = one("SELECT IFNULL(SUM(s.merchant),0) FROM %s_send s "
               "JOIN %s_movement m ON m.ref=s.id AND m.sort_type=0 AND m.proc=0 "
               "AND m.`from`=%d;" % (TAG, TAG, int(wref)))
    used = int(float(used or 0))
    return max(0, lvl - used) * 1500


def main():
    ww = keeper.sql("SELECT f.vref FROM %s_fdata f JOIN %s_vdata v ON v.wref=f.vref "
                    "WHERE f.f99t=40 AND v.owner=%d;" % (TAG, TAG, keeper.MY_UID))
    if not ww:
        log("没有奇迹村，退出")
        return
    wref = int(ww[0][0])
    r = keeper.sql("SELECT ROUND(crop),maxcrop FROM %s_vdata WHERE wref=%d;" % (TAG, wref))
    crop, cap = int(float(r[0][0])), int(float(r[0][1]))
    if not cap:
        return
    ratio = crop / float(cap)
    if ratio < THRESHOLD:
        return
    if not keeper.ensure_login():
        log("登录失败")
        return

    # 目的村：自家、非奇迹村、粮仓剩余空间最大、粮比例最低
    rows = keeper.sql(
        "SELECT v.wref,v.name,ROUND(v.crop),v.maxcrop FROM %s_vdata v "
        "JOIN %s_fdata f ON f.vref=v.wref "
        "WHERE v.owner=%d AND v.wref<>%d AND f.f99t<>40 AND v.maxcrop>0 "
        "ORDER BY (v.maxcrop-v.crop) DESC LIMIT 6;" % (TAG, TAG, keeper.MY_UID, wref))
    if not rows:
        return
    dst = None
    for row in rows:
        d_id, d_name = int(row[0]), row[1]
        room = int(float(row[3])) - int(float(row[2]))
        if room >= 1500:
            dst = (d_id, d_name, room)
            break
    if not dst:
        return

    slot, lvl = market_slot(wref)
    if not slot:
        log("奇迹村没有市场，跳过")
        return
    cap_tr = merchant_capacity(wref)
    amount = min(cap_tr, dst[2], max(0, crop - int(cap * THRESHOLD)))
    amount = int(amount // 1500 * 1500)
    if amount < 1500:
        log("可运量不足（市场 %d / 对方空间 %d / 溢出 %d）"
            % (cap_tr, dst[2], crop - int(cap * THRESHOLD)))
        return

    before = int(float(one("SELECT IFNULL(MAX(moveid),0) FROM %s_movement;" % TAG) or 0))
    keeper.curl('-b %s -c %s -L -o /dev/null "%s/dorf1.php?newdid=%d"'
                % (keeper.JAR, keeper.JAR, keeper.BASE, wref))
    data = {"id": slot, "ft": "mk1", "getwref": dst[0],
            "r1": 0, "r2": 0, "r3": 0, "r4": amount, "send3": 1, "s1": "ok"}
    parts = " ".join('--data-urlencode "%s=%s"' % (k, v) for k, v in data.items())
    html = keeper.curl('-b %s -c %s -L -X POST "%s/build.php" %s'
                       % (keeper.JAR, keeper.JAR, keeper.BASE, parts), timeout=90)
    after = int(float(one("SELECT IFNULL(MAX(moveid),0) FROM %s_movement;" % TAG) or 0))
    if after > before:
        log("运粮 %s（%d%%）→ %s：%s 粮（%d 商人）"
            % (wref, round(ratio * 100), dst[1], "{:,}".format(amount), amount // 1500))
    else:
        errs = [re.sub(r"<[^>]+>", "", e).strip()
                for e in re.findall(r'class="error"[^>]*>(.*?)</(?:span|div)>', html, re.S)]
        log("运粮失败：%s" % ("; ".join(e for e in errs[:2] if e) or "未查到行军"))


if __name__ == "__main__":
    main()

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


def main():
    st = load(STATE, {})
    rows = sql("SELECT f99 FROM %sfdata WHERE vref=%d;" % (TAG, WW_WID))
    level = int(num(rows[0][0])) if rows else 0
    bd = sql("SELECT level,UNIX_TIMESTAMP(timestamp) FROM %sbdata WHERE wid=%d AND type=40;" % (TAG, WW_WID))
    building = int(num(bd[0][0])) if bd else 0
    started = int(num(bd[0][1])) if bd else 0
    now = int(time.time())

    prev = int(st.get("level", -1))
    st["level"] = level
    st["building"] = building
    st["checked"] = now

    # 1) 升级完成 → 立刻预警
    if prev >= 0 and level > prev:
        log("洛邑 奇迹 Lv%d → Lv%d" % (prev, level))
        w = wave_troops(level)
        d = defense_of(WW_WID)
        if w:
            eta = now + 8 * 3600          # 86400 / INCREASE_SPEED(3)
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

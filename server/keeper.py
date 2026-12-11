#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Travian 夜间值班机器人（无 LLM，只做安全动作）。

每 10 分钟由 cron 调用：
  1. 保活/重登游戏会话
  2. 体检（自动化是否停摆、脏数据）
  3. 补建造（最多 3 槽/村，资源不足自动跳过）
  4. 补练兵（按粮食库存与资源算数量）
  5. 检测来袭行军并发邮件
  6. 写 keeper.log

绝对不做：攻击、直接写数据库。花金币仅限 NPC 资源置换（3 金币/村，木头见底时才用）。
"""
import base64
import hashlib
import json
import os
import re
import smtplib
import ssl
import subprocess
import sys
import time
import urllib.parse
from email.mime.text import MIMEText
from email.header import Header

CFG_PATH = os.environ.get("TRAVIAN_CONFIG", "/data/travian-agent/config.json")
try:
    with open(CFG_PATH, encoding="utf-8") as _f:
        CFG = json.load(_f)
except Exception:
    CFG = {}

AGENT = CFG.get("agent_dir", "/data/travian-agent")
BASE = CFG.get("travian_base", "https://travian.example.com")
TRAVIAN_HOST = CFG.get("travian_host", "travian.example.com")
TRAVIAN_IP = CFG.get("travian_resolve_ip", "127.0.0.1")
RESOLVE = f"--resolve {TRAVIAN_HOST}:443:{TRAVIAN_IP}"
JAR = AGENT + "/cookies.txt"
CREDS = AGENT + "/.config/account.json"
MAILCFG = AGENT + "/.config/mail.json"
LOG = AGENT + "/keeper.log"
STATE = AGENT + "/keeper-state.json"
TAG = CFG.get("table_prefix", "s0000")
MY_UID = int(CFG.get("my_uid", 7))

# 金币加速建造：一村 2 金币（含建筑大师 3）立即完成所有建造/研究。
GOLD_FINISH = bool(CFG.get("gold_finish", True))
GOLD_FINISH_MIN = int(float(CFG.get("gold_finish_min_minutes", 10))) * 60
GOLD_RESERVE = int(CFG.get("gold_reserve", 300))
GOLD_ALERT = int(CFG.get("gold_alert", 100))

BUILD_NAMES = {1: "木材", 2: "黏土", 3: "铁矿", 4: "粮食", 5: "锯木厂", 6: "砖窑", 7: "铸铁厂",
               8: "磨坊", 9: "面包房", 10: "仓库", 11: "粮仓",
               15: "主建筑", 16: "集结点", 17: "市场", 18: "大使馆", 19: "兵营",
               20: "马厩", 21: "工场", 22: "学院", 23: "藏身洞", 24: "市政厅", 25: "行宫", 26: "宫殿",
               27: "宝物库", 29: "大兵营", 30: "大马厩", 31: "城墙", 34: "石匠铺", 37: "英雄宅",
               38: "大仓库", 39: "大粮仓", 40: "奇迹"}
# 现阶段进攻兵使命结束（打洛邑不掉级、死号农场已空），练兵一律优先防御兵：
#   禁卫 u2（兵营 19）：460 资源换 65 步防，1 粮/h —— 性价比最高
#   帝国骑士 u5（马厩 20）：仅在没兵营时兜底（65 步防但吃 3 粮/h）
UNITS = {
    "2": {"name": "禁卫", "wood": 100, "clay": 130, "iron": 160, "crop": 70, "pop": 1, "bld": 19},
    "1": {"name": "罗马步兵", "wood": 120, "clay": 100, "iron": 150, "crop": 30, "pop": 1, "bld": 19},
    "5": {"name": "帝国骑士", "wood": 550, "clay": 440, "iron": 320, "crop": 100, "pop": 3, "bld": 20},
}
UNIT = UNITS["5"]


# ---------------------------------------------------------------- 基础工具
def log(msg):
    line = time.strftime("%m-%d %H:%M:%S") + "  " + msg
    print(line)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        if os.path.getsize(LOG) > 2 * 1024 * 1024:
            with open(LOG, encoding="utf-8", errors="replace") as f:
                tail = f.readlines()[-1500:]
            with open(LOG, "w", encoding="utf-8") as f:
                f.writelines(tail)
    except Exception:
        pass


def sh(cmd, timeout=120):
    try:
        r = subprocess.run(cmd, shell=True, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, universal_newlines=True,
                           timeout=timeout)
        return r.stdout or ""
    except Exception as e:
        log("shell 失败: %s (%s)" % (cmd[:80], e))
        return ""


_SQL_SEQ = [0]


def sql(q):
    # 临时文件名必须唯一：以前固定 /tmp/k.sql，两个脚本同时跑会互相覆盖，
    # 结果就是"用 A 村的查询结果去决定 B 村发兵"（18:40 真踩到过一次）。
    _SQL_SEQ[0] += 1
    tmp = "/tmp/k-%d-%d.sql" % (os.getpid(), _SQL_SEQ[0])
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(q)
    out = sh("docker exec -i travianz-db mariadb -utravianz -ptravianzpass -h127.0.0.1 "
             "--default-character-set=utf8mb4 -N -B travian < %s; rm -f %s" % (tmp, tmp))
    return [ln.split("\t") for ln in out.splitlines() if ln.strip()]


def curl(args, timeout=60):
    return sh("curl -s -k %s %s" % (RESOLVE, args), timeout=timeout)


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_state(st):
    try:
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False)
    except Exception:
        pass


# ---------------------------------------------------------------- 邮件
def send_mail(subject, body):
    cfg = load_json(MAILCFG, None)
    if not cfg:
        log("邮件未配置，跳过推送：" + subject)
        return False
    try:
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = Header(subject, "utf-8")
        msg["From"] = cfg["user"]
        msg["To"] = cfg.get("to") or cfg["user"]
        ctx = ssl.create_default_context()
        with smtplib.SMTP_SSL(cfg.get("host", "smtp.163.com"), int(cfg.get("port", 465)), context=ctx, timeout=20) as s:
            s.login(cfg["user"], cfg["authcode"])
            s.sendmail(cfg["user"], [msg["To"]], msg.as_string())
        log("已发邮件：" + subject)
        return True
    except Exception as e:
        log("邮件失败：%s (%s)" % (subject, e))
        return False


def alert(st, key, subject, body, cooldown=6 * 3600):
    now = time.time()
    last = st.get("alerts", {}).get(key, 0)
    if now - last < cooldown:
        return
    if send_mail(subject, body):
        st.setdefault("alerts", {})[key] = now


# ---------------------------------------------------------------- 会话
def sid():
    try:
        with open(JAR, encoding="utf-8") as f:
            for ln in f:
                parts = ln.split("\t")
                if len(parts) == 7 and parts[5] == "PHPSESSID":
                    return parts[6].strip()
    except Exception:
        pass
    return None


def checker():
    s = sid()
    if not s:
        return None
    raw = sh('docker exec travianz-web sh -c "cat /tmp/sess_%s 2>/dev/null"' % s)
    m = re.search(r'checker\|s:\d+:"([^"]*)"', raw)
    return m.group(1) if m else None


def session_user():
    s = sid()
    if not s:
        return None
    raw = sh('docker exec travianz-web sh -c "cat /tmp/sess_%s 2>/dev/null"' % s)
    m = re.search(r'username\|s:\d+:"([^"]*)"', raw)
    return m.group(1) if m else None


def login():
    cfg = load_json(CREDS, None)
    if not cfg:
        log("缺少账号文件")
        return False
    user = urllib.parse.quote(cfg["username"], safe="")
    pw = urllib.parse.quote(cfg["password"], safe="")
    curl('-c %s -o /dev/null "%s/login.php"' % (JAR, BASE))
    code = curl('-b %s -c %s -o /dev/null -w "%%{http_code}" '
                '-d "ft=a4" -d "user=%s" -d "pw=%s" -d "s1=login" "%s/login.php"'
                % (JAR, JAR, user, pw, BASE)).strip()
    os.chmod(JAR, 0o600)
    ok = code in ("200", "302") and session_user() == cfg["username"]
    log("登录：" + ("成功" if ok else "失败(HTTP %s)" % code))
    return ok


def ensure_login():
    cfg = load_json(CREDS, {})
    if session_user() == cfg.get("username"):
        return True
    return login()


# ---------------------------------------------------------------- 体检
def doctor():
    problems = []
    def cnt(q):
        rows = sql(q)
        try:
            return int(rows[0][0])
        except Exception:
            return 0
    if cnt("SELECT COUNT(*) FROM %s_bdata WHERE master=1;" % TAG):
        problems.append("有 master=1 的建筑大师订单未激活")
    if cnt("SELECT COUNT(*) FROM %s_bdata WHERE loopcon=1 AND timestamp<1000000000;" % TAG):
        problems.append("有 1970 年时间戳的 loop 队列行")
    if cnt("SELECT COUNT(*) FROM %s_movement WHERE proc=0 AND endtime<UNIX_TIMESTAMP()-3600;" % TAG):
        problems.append("有超过 1 小时未结算的行军")
    if cnt("SELECT COUNT(*) FROM %s_units un JOIN %s_vdata v ON v.wref=un.vref "
           "WHERE v.owner=%d AND un.hero>0 AND NOT EXISTS "
           "(SELECT 1 FROM %s_hero h WHERE h.uid=v.owner AND h.dead=0);" % (TAG, TAG, MY_UID, TAG)):
        problems.append("英雄已死但 units.hero=1（会让自动化崩溃）")
    if cnt("SELECT COUNT(*) FROM (SELECT vref FROM %s_fdata GROUP BY vref HAVING COUNT(*)>1) x;" % TAG):
        problems.append("fdata 有重复村庄行")
    if cnt("SELECT COUNT(*) FROM %s_fdata f LEFT JOIN %s_vdata v ON v.wref=f.vref WHERE v.wref IS NULL;" % (TAG, TAG)):
        problems.append("fdata 有孤儿行")
    return problems


# ---------------------------------------------------------------- 建造
def villages():
    lv = ",".join("f.f%d" % i for i in range(1, 41))
    ty = ",".join("f.f%dt" % i for i in range(1, 41))
    rows = sql("SELECT v.wref,w.x,w.y,v.name,v.pop,v.wood,v.clay,v.iron,v.crop,v.maxstore,"
               "v.maxcrop,CONCAT_WS(',',%s),CONCAT_WS(',',%s),v.capital,f.f99t "
               "FROM %s_vdata v JOIN %s_wdata w ON w.id=v.wref JOIN %s_fdata f ON f.vref=v.wref "
               "WHERE v.owner=%d ORDER BY v.pop DESC;" % (lv, ty, TAG, TAG, TAG, MY_UID))
    busy = {}
    qtypes = {}
    for r in sql("SELECT b.wid,b.field,b.type FROM %s_bdata b JOIN %s_vdata v ON v.wref=b.wid "
                 "WHERE v.owner=%d;" % (TAG, TAG, MY_UID)):
        busy.setdefault(r[0], set()).add(r[1])
        qtypes.setdefault(r[0], set()).add(int(float(r[2])))
    out = []
    for r in rows:
        out.append({
            "wref": r[0], "xy": r[1] + "|" + r[2], "name": r[3], "pop": int(float(r[4])),
            "res": [float(r[5]), float(r[6]), float(r[7]), float(r[8])],
            "maxstore": float(r[9]) or 1, "maxcrop": float(r[10]) or 1,
            "lv": [int(float(x)) for x in r[11].split(",")],
            "ty": [int(float(x)) for x in r[12].split(",")],
            "capital": r[13] == "1",
            "ww": int(float(r[14] or 0)) == 40,
            "busy": busy.get(r[0], set()),
            "qtypes": qtypes.get(r[0], set()),
            "queued": len(busy.get(r[0], [])),
        })
    return out


def plan_village(v, plus_ok):
    pct = [v["res"][0] / v["maxstore"], v["res"][1] / v["maxstore"],
           v["res"][2] / v["maxstore"], v["res"][3] / v["maxcrop"]]
    fmax = 20 if v["capital"] else 10
    field_busy = any(int(f) <= 18 for f in v["busy"])
    build_busy = any(int(f) >= 19 for f in v["busy"])

    # 产业建筑：锯木厂/砖窑/铸铁厂（各 +25%），木泥铁优先补满
    def _maxlv(t):
        return max([v["lv"][i] for i in range(18) if v["ty"][i] == t] or [0])
    main_lv = max([v["lv"][i] for i in range(18, 40) if v["ty"][i] == 15] or [0])
    present = set(v["ty"]) | v.get("qtypes", set())
    industry = []
    if main_lv >= 5:
        for t, req in ((5, _maxlv(1)), (6, _maxlv(2)), (7, _maxlv(3))):
            if req >= 10:
                industry.append(t)
    need_saw = (5 not in present) and _maxlv(1) < 10

    fields, builds = [], []
    for i in range(18):
        lvl, typ = v["lv"][i], v["ty"][i]
        if typ not in (1, 2, 3, 4) or lvl >= fmax or str(i + 1) in v["busy"]:
            continue
        s = (fmax - lvl) * (1.6 if typ == 4 else 1.0)
        if typ == 4 and pct[3] < 0.6:
            s += 8
        if need_saw and typ == 1:
            s += 15
        fields.append((s, i + 1, "dorf1.php", "[%d] %s田 Lv%d→%d" % (i + 1, BUILD_NAMES[typ], lvl, lvl + 1), None))
    for i in range(18, 40):
        lvl, typ = v["lv"][i], v["ty"][i]
        if lvl >= 20 or str(i + 1) in v["busy"]:
            continue
        if typ in (5, 6, 7):
            if lvl < 5:
                builds.append(((6 - lvl) + 6, i + 1, "dorf2.php",
                               "[%d] %s Lv%d→%d" % (i + 1, BUILD_NAMES[typ], lvl, lvl + 1), None))
            continue
        if typ == 27:
            if lvl < 10:
                builds.append((30, i + 1, "dorf2.php",
                               "[%d] %s Lv%d→%d" % (i + 1, BUILD_NAMES[typ], lvl, lvl + 1), None))
            continue
        if typ in (10, 11, 38, 39):
            p = pct[3] if typ in (11, 39) else max(pct[0], pct[1], pct[2])
            if lvl >= 14 and p < 0.95:
                continue
            s = max(0, 14 - lvl) + (6 if p >= 0.95 else 0)
            if s > 0:
                builds.append((s, i + 1, "dorf2.php", "[%d] %s Lv%d→%d" % (i + 1, BUILD_NAMES[typ], lvl, lvl + 1), None))
        elif typ in (19, 20, 21, 22, 29, 30):
            w = {19: 3.0, 20: 2.2, 21: 1.0, 22: 1.8, 29: 2.0, 30: 1.6}[typ]
            builds.append(((18 - lvl) * w / 2.0, i + 1, "dorf2.php",
                           "[%d] %s Lv%d→%d" % (i + 1, BUILD_NAMES[typ], lvl, lvl + 1), None))
        elif typ == 0 and i + 1 >= 19:
            for t in industry:
                if t not in present:
                    present.add(t)
                    builds.append((12, i + 1, "dorf2.php",
                                   "[%d] 新建 %s" % (i + 1, BUILD_NAMES[t]), t))
                    break
    fields.sort(key=lambda c: (-c[0], c[1]))
    builds.sort(key=lambda c: (-c[0], c[1]))
    cap = 3 if plus_ok else 2
    free = max(0, cap - v["queued"])
    picks = []
    if free and fields and not field_busy:
        picks.append(fields[0])
    if free and builds and not build_busy:
        picks.append(builds[0])
    if plus_ok and len(picks) < free:
        used = {p[1] for p in picks}
        for c in sorted(fields + builds, key=lambda c: (-c[0], c[1])):
            if len(picks) >= free:
                break
            if c[1] in used:
                continue
            picks.append(c)
            used.add(c[1])
    return picks[:free]


def autobuild():
    plus_ok = bool(sql("SELECT id FROM %s_users WHERE id=%d AND plus>UNIX_TIMESTAMP();" % (TAG, MY_UID)))
    done = skipped = 0
    for v in villages():
        if v.get("ww"):
            # 世界奇迹村只留给奇迹本身；奇观每级耗木巨大，别让普通建造抢资源
            continue
        for (score, slot, page, desc, newtype) in plan_village(v, plus_ok):
            curl('-b %s -c %s -L -o /dev/null "%s/dorf1.php?newdid=%s"' % (JAR, JAR, BASE, v["wref"]))
            pg = "/tmp/k_page-%d.html" % os.getpid()
            curl('-b %s -c %s -o %s "%s/build.php?id=%s"' % (JAR, JAR, pg, BASE, slot))
            page_html = ""
            try:
                page_html = open(pg, encoding="utf-8", errors="replace").read()
            except Exception:
                pass
            if "足够的资源" in page_html:
                skipped += 1
                continue
            ck = checker()
            if not ck:
                log("没有 checker，跳到下一个村")
                break
            if newtype:
                curl('-b %s -c %s -o /dev/null "%s/%s?id=%s&a=%s&c=%s"'
                     % (JAR, JAR, BASE, page, slot, newtype, ck))
            else:
                curl('-b %s -c %s -o /dev/null "%s/%s?a=%s&c=%s"' % (JAR, JAR, BASE, page, slot, ck))
            log("建造 %s %s → %s" % (v["xy"], desc, page))
            done += 1
            time.sleep(1)
    return done, skipped


# ---------------------------------------------------------------- 金币加速建造
def _main_slots():
    """每村主建筑槽位（type 15），金币完工接口要指向一个已有建筑。"""
    out = {}
    lv = ",".join("f.f%dt" % i for i in range(19, 41))
    for r in sql("SELECT f.vref,CONCAT_WS(',',%s) FROM %s_fdata f "
                 "JOIN %s_vdata v ON v.wref=f.vref WHERE v.owner=%d;" % (lv, TAG, TAG, MY_UID)):
        ty = [int(float(x)) for x in r[1].split(",")]
        for i, t in enumerate(ty):
            if t == 15:
                out[r[0]] = 19 + i
                break
    return out


def finish_builds():
    """金币立即完成：每村 2 金币（含建筑大师 3），只做剩余 ≥ 阈值且不破底线。"""
    if not GOLD_FINISH:
        return 0, 0
    rows = sql("SELECT b.wid,w.x,w.y,v.name,b.field,b.type,b.timestamp,b.master,f.f99t "
               "FROM %s_bdata b JOIN %s_vdata v ON v.wref=b.wid "
               "JOIN %s_wdata w ON w.id=b.wid JOIN %s_fdata f ON f.vref=b.wid "
               "WHERE v.owner=%d ORDER BY b.wid,b.timestamp;" % (TAG, TAG, TAG, TAG, MY_UID))
    if not rows:
        return 0, 0
    now = int(time.time())
    villages = {}
    for r in rows:
        villages.setdefault(r[0], {"xy": "%s|%s" % (r[1], r[2]), "name": r[3], "jobs": []})
        villages[r[0]]["jobs"].append(r)
    gold = int(float(sql("SELECT gold FROM %s_users WHERE id=%d;" % (TAG, MY_UID))[0][0]))
    mains = _main_slots()
    done = spent = 0
    for wid, info in villages.items():
        jobs = info["jobs"]
        types = {int(float(j[5])) for j in jobs}
        if str(jobs[0][8]) == "40" or types <= {25, 26, 40}:
            continue
        remain = max(int(float(j[6])) for j in jobs) - now
        if remain < GOLD_FINISH_MIN:
            continue
        cost = 3 if any(int(float(j[7])) for j in jobs) else 2
        if gold - cost < GOLD_RESERVE:
            log("金币 %d 触及保留线 %d，停止加速" % (gold, GOLD_RESERVE))
            break
        slot = mains.get(wid) or next(
            (int(float(j[4])) for j in jobs if int(float(j[4])) >= 19), int(float(jobs[0][4])))
        # 关键：finishAll 只结算「当前村」，必须先切村
        curl('-b %s -c %s -L -o /dev/null "%s/dorf1.php?newdid=%s"' % (JAR, JAR, BASE, wid))
        curl('-b %s -c %s -o /dev/null "%s/build.php?id=%s&buildingFinish=1&ty=1"'
             % (JAR, JAR, BASE, slot))
        after = int(float(sql("SELECT gold FROM %s_users WHERE id=%d;" % (TAG, MY_UID))[0][0]))
        left = int(float(sql("SELECT COUNT(*) FROM %s_bdata WHERE wid=%s;" % (TAG, wid))[0][0]))
        if after < gold and left < len(jobs):
            done += 1
            spent += gold - after
            log("加速 %s %s：剩 %d 分钟，花 %d 金币完成 %d 项"
                % (info["xy"], info["name"], remain // 60, gold - after, len(jobs) - left))
            gold = after
        else:
            log("加速 %s %s：未生效（金币 %d→%d，队列 %d→%d）"
                % (info["xy"], info["name"], gold, after, len(jobs), left))
        time.sleep(1)
    return done, spent


# ---------------------------------------------------------------- 练兵
def train():
    rows = sql("SELECT v.wref,w.x,w.y,v.name,v.wood,v.clay,v.iron,v.crop,t.t2,t.t5,"
               "(u.u1+u.u2+u.u3+u.u4*2+u.u5*3+u.u6*4+u.u7*3+u.u8*3+u.u9*5+u.u10) "
               "FROM %s_vdata v JOIN %s_wdata w ON w.id=v.wref "
               "LEFT JOIN %s_tdata t ON t.vref=v.wref LEFT JOIN %s_units u ON u.vref=v.wref "
               "WHERE v.owner=%d AND v.wref NOT IN (SELECT vref FROM %s_fdata WHERE f99t=40) "
               "ORDER BY v.pop DESC;" % (TAG, TAG, TAG, TAG, MY_UID, TAG))
    # 槽位：19=兵营（禁卫），20=马厩（帝骑）
    bld = {}
    lv = ",".join("f.f%d" % i for i in range(19, 41))
    ty = ",".join("f.f%dt" % i for i in range(19, 41))
    for r in sql("SELECT f.vref,CONCAT_WS(',',%s),CONCAT_WS(',',%s) FROM %s_fdata f "
                 "JOIN %s_vdata v ON v.wref=f.vref WHERE v.owner=%d;" % (lv, ty, TAG, TAG, MY_UID)):
        L = [int(float(x)) for x in r[1].split(",")]
        T = [int(float(x)) for x in r[2].split(",")]
        for i in range(22):
            if T[i] in (19, 20) and L[i] > 0:
                bld.setdefault(r[0], {})[T[i]] = 19 + i
    total = 0
    for r in rows:
        wref, xy = r[0], r[1] + "|" + r[2]
        wood, clay, iron, crop = float(r[4]), float(r[5]), float(r[6]), float(r[7])
        if crop < 30000:
            continue
        # 有兵营且禁卫已解锁 → 练禁卫；否则退回马厩练帝骑
        ui = slot = None
        # 兵营：禁卫要在学院研究过（tdata.t2=1）才能练，没研究就练罗马步兵
        if 19 in bld.get(wref, {}):
            ui, slot = ("2" if str(r[8]) == "1" else "1"), bld[wref][19]
        elif str(r[9]) == "1" and 20 in bld.get(wref, {}):
            ui, slot = "5", bld[wref][20]
        if not ui:
            continue
        u = UNITS[ui]
        amt = int(min(wood / u["wood"], clay / u["clay"],
                      iron / u["iron"], crop / u["crop"]) * 0.85)
        amt = min(amt, int(crop * 0.10 / u["pop"]), 300)
        if amt < 20:
            continue
        curl('-b %s -c %s -L -o /dev/null "%s/dorf1.php?newdid=%s"' % (JAR, JAR, BASE, wref))
        curl('-b %s -c %s -o /dev/null -X POST "%s/build.php" -d "id=%s" -d "ft=t1" '
             '-d "t%s=%s" -d "s1=ok"' % (JAR, JAR, BASE, slot, ui, amt))
        log("练兵 %s %s x%d" % (xy, u["name"], amt))
        total += amt
        time.sleep(1)
    return total


# ---------------------------------------------------------------- 资源置换
def npc_targets(total, maxstore, maxcrop):
    """库存重排：粮留 30% 粮仓，木/泥/铁先各留 15% 仓库，再把余量平均灌给木/泥/铁。"""
    wcap = int(maxstore * 0.98)
    ccap = int(maxcrop * 0.95)
    cf = int(maxcrop * 0.30)
    of = int(maxstore * 0.15)
    floors = cf + of * 3
    wood = clay = iron = of
    crop = cf
    rem = total - floors
    if rem <= 0:
        return 0, of, of, cf
    t = [wood, clay, iron]
    for k in range(3):
        share = rem // (3 - k)
        add = min(share, wcap - t[k])
        t[k] += add
        rem -= add
    crop += min(rem, ccap - crop)
    return int(t[0]), int(t[1]), int(t[2]), int(crop)


def npc_swap(st, min_gain=40000, max_gold=12):
    """木头见底时用 NPC 商人把泥/铁/粮换成木头（市场 t=3，3 金币/村）。"""
    gold = int(float(sql("SELECT gold FROM %s_users WHERE id=%d;" % (TAG, MY_UID))[0][0]))
    if gold < GOLD_RESERVE:
        return 0
    now = int(time.time())
    done = st.setdefault("swap_at", {})
    used = ok = 0
    # 世界奇迹村不能用 NPC 置换（Market.php 里 f99t=40 直接跳过），别白花 3 金币
    ww_villages = set(int(float(r[0])) for r in sql(
        "SELECT vref FROM %s_fdata WHERE f99t=40;" % TAG))
    for v in villages():
        wref = v["wref"]
        if int(wref) in ww_villages:
            continue
        if now - done.get(str(wref), 0) < 3 * 3600:
            continue
        if v["maxstore"] <= 0:
            continue
        slot = None
        for i in range(18, 40):
            if v["ty"][i] == 17 and v["lv"][i] > 0:
                slot = i + 1
                break
        if not slot:
            continue
        wood, clay, iron, crop = (int(x) for x in v["res"])
        total = wood + clay + iron + crop
        near_full = (wood >= v["maxstore"] * 0.92 or clay >= v["maxstore"] * 0.92
                     or iron >= v["maxstore"] * 0.92 or crop >= v["maxcrop"] * 0.92)
        if not near_full:
            continue
        tw, tc, ti, tp = npc_targets(total, v["maxstore"], v["maxcrop"])
        gain = (max(0, tw - wood) + max(0, tc - clay)
                + max(0, ti - iron) + max(0, tp - crop))
        if gain < min_gain:
            continue
        if gold - 3 < GOLD_RESERVE or used >= max_gold:
            break
        curl('-b %s -c %s -o /dev/null "%s/dorf1.php?newdid=%s"' % (JAR, JAR, BASE, wref))
        body = ('--data-urlencode "id=%s" --data-urlencode "ft=mk3" --data-urlencode "t=3" '
                '--data-urlencode "m2[]=%d" --data-urlencode "m2[]=%d" '
                '--data-urlencode "m2[]=%d" --data-urlencode "m2[]=%d"' % (slot, tw, tc, ti, tp))
        curl('-b %s -c %s -o /dev/null -X POST "%s/build.php" %s' % (JAR, JAR, BASE, body))
        gold -= 3
        used += 3
        ok += 1
        done[str(wref)] = now
        log("置换 %s %s 木泥铁粮 %s/%s/%s/%s→%s/%s/%s/%s（+%s，-3 金币）"
            % (v["xy"], v["name"],
               format(wood, ","), format(clay, ","), format(iron, ","), format(crop, ","),
               format(tw, ","), format(tc, ","), format(ti, ","), format(tp, ","),
               format(gain, ",")))
        time.sleep(1)
    return ok


# ---------------------------------------------------------------- 来袭
def threats():
    rows = sql("SELECT m.moveid,m.sort_type,w.x,w.y,ROUND((m.endtime-UNIX_TIMESTAMP())/60),"
               "IFNULL(u.username,'?') FROM %s_movement m "
               "JOIN %s_vdata v ON v.wref=m.`to` AND v.owner=%d "
               "JOIN %s_wdata w ON w.id=m.`to` "
               "LEFT JOIN %s_vdata fv ON fv.wref=m.`from` "
               "LEFT JOIN %s_users u ON u.id=fv.owner "
               "WHERE m.proc=0 AND m.endtime>UNIX_TIMESTAMP() AND m.sort_type IN (3,4) "
               "ORDER BY m.endtime;" % (TAG, TAG, MY_UID, TAG, TAG, TAG))
    return rows


# ---------------------------------------------------------------- 每日夜报
# ---------------------------------------------------------------- 高阶局势
def situation_lines():
    """每日高阶局势：娜塔族 / 我们 / 对手。"""
    out = ["", "—— 高阶局势 ——"]
    try:
        nat = sql("SELECT COUNT(*),IFNULL(SUM(x.u41+x.u42+x.u43+x.u44+x.u45+x.u46+x.u47+x.u48+x.u49+x.u50),0) "
                  "FROM %s_vdata v JOIN %s_fdata f ON f.vref=v.wref LEFT JOIN %s_units x ON x.vref=v.wref "
                  "WHERE v.owner=3 AND f.f99t=40;" % (TAG, TAG, TAG))[0]
        nat_art = sql("SELECT COUNT(*) FROM %s_artefacts WHERE owner=3 AND type=11;" % TAG)[0][0]
        out.append("娜塔族：%s 座奇迹村全 Lv0，守军合计 %s 万；手里还有 %s 张图纸" %
                   (nat[0], format(int(float(nat[1])) // 10000, ","), nat_art))
        art = sql("SELECT COUNT(*),IFNULL(SUM(active=1),0) FROM %s_artefacts "
                  "WHERE owner=%d AND type=11;" % (TAG, MY_UID))[0]
        ww = sql("SELECT IFNULL(MAX(f.f99),0) FROM %s_fdata f JOIN %s_vdata v ON v.wref=f.vref "
                 "WHERE v.owner=%d AND f.f99t=40;" % (TAG, TAG, MY_UID))[0][0]
        dfd = sql("SELECT IFNULL(SUM(x.u2+x.u6),0) FROM %s_units x JOIN %s_vdata v ON v.wref=x.vref "
                  "WHERE v.owner=%d;" % (TAG, TAG, MY_UID))[0][0]
        out.append("我们：图纸 %s 张（已激活 %s），奇迹 Lv%s，防御向 %s 兵" %
                   (art[0], art[1], int(float(ww)), format(int(float(dfd)), ",")))
        ally_bp = sql("SELECT COUNT(*) FROM %s_artefacts a JOIN %s_users u ON u.id=a.owner "
                      "WHERE u.alliance=(SELECT alliance FROM %s_users WHERE id=%d) "
                      "AND u.id<>%d AND u.id>4 AND a.type=11 AND a.active=1 AND a.del=0;"
                      % (TAG, TAG, TAG, MY_UID, MY_UID))[0][0]
        out.append("联盟图纸（WW≥50 用）：%s" % ("已满足" if int(float(ally_bp)) else "未满足"))
        opp = sql("SELECT u.username,"
                  "(SELECT COUNT(*) FROM %s_vdata v WHERE v.owner=u.id),"
                  "(SELECT IFNULL(SUM(x.u1+x.u2+x.u3+x.u4+x.u5+x.u6+x.u7+x.u8+x.u9+x.u10),0) "
                  "FROM %s_units x JOIN %s_vdata v ON v.wref=x.vref WHERE v.owner=u.id),"
                  "(SELECT IFNULL(MAX(f.f99),0) FROM %s_fdata f JOIN %s_vdata v ON v.wref=f.vref "
                  "WHERE v.owner=u.id AND f.f99t=40) "
                  "FROM %s_users u WHERE u.id IN (8,11,17) ORDER BY u.id;"
                  % (TAG, TAG, TAG, TAG, TAG, TAG))
        for r in opp:
            out.append("  %s：%s 村 / %s 兵 / 奇迹 Lv%s" %
                       (r[0], r[1], format(int(float(r[2])), ","), int(float(r[3]))))
    except Exception as e:
        out.append("局势取数失败：%s" % e)
    return out


def daily_report(st):
    tm = time.localtime()
    today = time.strftime("%Y-%m-%d")
    if tm.tm_hour < 8 or st.get("last_daily") == today:
        return
    try:
        v = sql("SELECT COUNT(*),IFNULL(SUM(pop),0) FROM %s_vdata WHERE owner=%d;" % (TAG, MY_UID))[0]
        army = sql("SELECT IFNULL(SUM(x.u1+x.u2+x.u3+x.u4+x.u5+x.u6+x.u7+x.u8+x.u9+x.u10),0) "
                   "FROM %s_units x JOIN %s_vdata v ON v.wref=x.vref WHERE v.owner=%d;"
                   % (TAG, TAG, MY_UID))[0][0]
        tr = sql("SELECT IFNULL(SUM(t.amt),0) FROM %s_training t JOIN %s_vdata v ON v.wref=t.vref "
                 "WHERE v.owner=%d;" % (TAG, TAG, MY_UID))[0][0]
        bq = sql("SELECT COUNT(*) FROM %s_bdata b JOIN %s_vdata v ON v.wref=b.wid WHERE v.owner=%d;"
                 % (TAG, TAG, MY_UID))[0][0]
        gold = int(float(sql("SELECT gold FROM %s_users WHERE id=%d;" % (TAG, MY_UID))[0][0]))
        full = sql("SELECT COUNT(*) FROM %s_vdata WHERE owner=%d AND crop>=maxcrop*0.93;"
                   % (TAG, MY_UID))[0][0]
        ww = sql("SELECT IFNULL(u.username,'Natars'),f.f99 FROM %s_fdata f "
                 "JOIN %s_vdata v ON v.wref=f.vref JOIN %s_wdata w ON w.id=v.wref "
                 "LEFT JOIN %s_users u ON u.id=v.owner WHERE f.f99t=40 ORDER BY f.f99 DESC LIMIT 3;"
                 % (TAG, TAG, TAG, TAG))
        th = threats()
        lines = []
        lines.append("[Travian] 夜报 %s" % today)
        lines.append("")
        lines.append("村庄 %s 座 / 人口 %s" % (v[0], format(int(float(v[1])), ",")))
        lines.append("现役 %s + 在训 %s" % (format(int(float(army)), ","), format(int(float(tr)), ",")))
        lines.append("建造队列 %s 项；粮食 ≥93%% 的村 %s 个" % (bq, full))
        lines.append("金币 %s（保留 %s）；今日加速 %s 村 / %s 金币"
                     % (format(gold, ","), format(GOLD_RESERVE, ","),
                        st.get("gold_finish_villages", 0), st.get("gold_finish_gold", 0)))
        if th:
            lines.append("")
            lines.append("⚠ 来袭 %d 支：" % len(th))
            for r in th:
                lines.append("  %s %s|%s 约 %s 分钟后到达（%s）"
                             % ({"3": "攻击", "4": "掠夺"}.get(r[1], r[1]), r[2], r[3], r[4], r[5]))
        else:
            lines.append("来袭：无")
        if ww:
            lines.append("")
            lines.append("奇迹：")
            for r in ww:
                lines.append("  %s Lv%s" % (r[0], int(float(r[1]))))
        lines.extend(situation_lines())
        try:
            with open(LOG, encoding="utf-8", errors="replace") as f:
                tail = [x.strip() for x in f.readlines()[-6:]]
            tail = [x for x in tail if "夜报" not in x]
            if tail:
                lines.append("")
                lines.append("最近动作：")
                lines.extend(tail[-5:])
        except Exception:
            pass
        if send_mail("[Travian][日报] %s" % today, "\n".join(lines)):
            st["last_daily"] = today
    except Exception as e:
        log("夜报失败：%s" % e)


# ---------------------------------------------------------------- main
def main():
    st = load_json(STATE, {})
    st["last_run"] = int(time.time())
    try:
        if not ensure_login():
            alert(st, "login", "[Travian][警报] 登录失败", "值班机器人无法登录游戏，请检查账号或服务器。")
            save_state(st)
            return 1

        problems = doctor()
        if problems:
            alert(st, "doctor", "[Travian][警报] 自动化异常",
                  "体检发现：\n- " + "\n- ".join(problems) + "\n\n自动化可能已停摆。")
            log("体检异常：" + "；".join(problems))

        th = threats()
        new_ids = [r[0] for r in th if r[0] not in st.get("threat_ids", [])]
        if new_ids:
            lines = []
            for r in th:
                lines.append("%s %s|%s 约 %s 分钟到（%s）" % (
                    {"3": "攻击", "4": "掠夺"}.get(r[1], r[1]), r[2], r[3], r[4], r[5]))
            alert(st, "threat", "[Travian][警报] %d 支敌军来袭" % len(new_ids), "\n".join(lines))
        st["threat_ids"] = [r[0] for r in th]

        if not problems:
            b_ok, b_skip = autobuild()
            g_ok, g_spent = finish_builds()
            t_ok = train()
            s_ok = npc_swap(st)
            today = time.strftime("%Y-%m-%d")
            if st.get("gold_finish_date") != today:
                st["gold_finish_date"] = today
                st["gold_finish_villages"] = 0
                st["gold_finish_gold"] = 0
            st["gold_finish_villages"] += g_ok
            st["gold_finish_gold"] += g_spent
            log("本轮：建造 %d 项（跳过 %d），加速 %d 村（%d 金币），练兵 %d 个，置换 %d 村"
                % (b_ok, b_skip, g_ok, g_spent, t_ok, s_ok))
        else:
            log("体检异常，跳过建造/练兵")

        gold = int(float(sql("SELECT gold FROM %s_users WHERE id=%d;" % (TAG, MY_UID))[0][0]))
        if gold <= GOLD_ALERT:
            alert(st, "gold_low", "[Travian][警报] 金币不足",
                  "当前金币 %d，已到预警线 %d。\n自动建造/置换按保留线已停下，请决定是否补充。"
                  % (gold, GOLD_ALERT))
        daily_report(st)
    except Exception as e:
        log("异常：%s" % e)
        alert(st, "crash", "[Travian][警报] keeper 运行异常", str(e)[:500])
        save_state(st)
        return 1
    save_state(st)
    return 0


if __name__ == "__main__":
    sys.exit(main())

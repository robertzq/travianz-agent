#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""服务器端定时出兵（无 LLM）。

计划文件 /data/travian-agent/strike-plan.json：
{
  "jobs": [
    {"id": "zz1", "at": "2026-12-10 15:09",
     "agent": "/data/travian-agent/zhazha", "creds": "/data/travian-agent/.config/zhazha.json",
     "uid": 11, "wref": 34254, "x": 70, "y": -60, "mode": "attack",
     "units": {"5": 55400}, "window_min": 6, "retries": 4}
  ]
}

cron: * * * * * flock -n /var/lock/travian-strike.lock python3 strike.py tick

子命令：
  tick      到点就出兵（cron 每分钟跑）
  check     只读体检：计划、时差、兵力、英雄、距离/ETA、目标归属（可用 --now 模拟时间）
  status    看状态文件
"""
import json
import os
import re
import sys
import time

sys.path.insert(0, "/data/travian-agent")
import keeper  # noqa: E402

AGENT = "/data/travian-agent"
PLAN = os.environ.get("STRIKE_PLAN", AGENT + "/strike-plan.json")
STATE = os.environ.get("STRIKE_STATE", AGENT + "/strike-state.json")
LOG = os.environ.get("STRIKE_LOG", AGENT + "/strike.log")

MODE_CODE = {"attack": "3", "raid": "4", "reinforce": "2"}

# 允许开火的非娜塔目标：只放"死号农场"（连续 30 天以上没登录的号）。
# 武安君(8)、Istanbul(17) 和所有活人永远不在白名单里。
FARM_UIDS = {12, 18, 21, 22, 27, 28, 29, 30, 31, 32, 33, 34, 35}
MODE_CN = {"3": "攻击", "4": "掠夺", "2": "增援"}


def log(msg):
    line = "%s  %s" % (time.strftime("%m-%d %H:%M:%S"), msg)
    print(line)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_state(st):
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def sql(q):
    rows = keeper.sql(q)
    return rows


def one(q, default=None):
    try:
        r = sql(q)
        return r[0][0] if r and r[0] else default
    except Exception:
        return default


ACCOUNTS = {
    7:  ("/data/travian-agent", "/data/travian-agent/.config/account.json"),
    10: ("/data/travian-agent/fish", "/data/travian-agent/.config/fish.json"),
    11: ("/data/travian-agent/zhazha", "/data/travian-agent/.config/zhazha.json"),
    15: ("/data/travian-agent/lucky", "/data/travian-agent/.config/lucky.json"),
}


def use_account(job):
    """把 keeper 的全局会话切到某个账号。

    以前默认回落到主号 creds，uid 没写 agent/creds 时会“用主号发小号的兵”，
    这里按 uid 显式映射，避免静默串号。
    """
    uid = int(job.get("uid") or keeper.CFG.get("my_uid", 7))
    default_agent, default_creds = ACCOUNTS.get(uid, (AGENT, AGENT + "/.config/account.json"))
    if uid not in ACCOUNTS and not job.get("creds"):
        raise SystemExit("strike: uid %d 没有账号映射，拒绝发兵（防止用错账号）" % uid)
    keeper.AGENT = job.get("agent") or default_agent
    keeper.JAR = job.get("jar") or (keeper.AGENT + "/cookies.txt")
    keeper.CREDS = job.get("creds") or default_creds
    keeper.MY_UID = uid
    return keeper.JAR


def parse_at(s):
    return int(time.mktime(time.strptime(s.strip(), "%Y-%m-%d %H:%M")))


def village_info(wref):
    r = sql("SELECT w.x,w.y,v.name,v.owner FROM %s_wdata w JOIN %s_vdata v ON v.wref=w.id "
            "WHERE w.id=%d;" % (keeper.TAG, keeper.TAG, int(wref)))
    if not r:
        return None
    return {"x": int(r[0][0]), "y": int(r[0][1]), "name": r[0][2], "owner": int(r[0][3])}


def target_wid(x, y):
    v = one("SELECT id FROM %s_wdata WHERE x=%d AND y=%d;" % (keeper.TAG, int(x), int(y)))
    return int(v) if v else None


UNIT_SPEED = {1: 6, 2: 5, 3: 7, 4: 16, 5: 14, 6: 10, 7: 4, 8: 3, 9: 5, 10: 5, 11: 7}
SPEED_DIV = 3.0        # config.php: INCREASE_SPEED = 3
TS_THRESHOLD = 20      # config.php: TS_THRESHOLD = 20


def ts_level(wref):
    """训练场（gid 14）等级。"""
    cols_t = ",".join("f.f%dt" % i for i in range(1, 41))
    cols_l = ",".join("f.f%d" % i for i in range(1, 41))
    r = sql("SELECT CONCAT_WS(',',%s),CONCAT_WS(',',%s) FROM %s_fdata f WHERE f.vref=%d;"
            % (cols_t, cols_l, keeper.TAG, int(wref)))
    if not r:
        return 0
    ty = [int(float(v)) for v in r[0][0].split(",")]
    lv = [int(float(v)) for v in r[0][1].split(",")]
    for t, l in zip(ty, lv):
        if t == 14 and l > 0:
            return l
    return 0


def eta_minutes(wref, x, y, units):
    """按游戏公式算行军时间：dist/speed*3600/INCREASE_SPEED，训练场 ≥20 格加成。"""
    a = village_info(wref)
    if not a:
        return None
    d = ((a["x"] - int(x)) ** 2 + (a["y"] - int(y)) ** 2) ** 0.5
    speeds = []
    for k, v in units.items():
        if int(v) <= 0:
            continue
        if k == "11":
            h = hero_of(keeper.MY_UID)
            speeds.append(UNIT_SPEED.get(int(h["unit"]) if h and "unit" in h else 5, 5))
        else:
            speeds.append(UNIT_SPEED.get(int(k), 7))
    if not speeds:
        return d, None
    speed = float(min(speeds))
    ts = ts_level(wref)
    if ts > 0 and d >= TS_THRESHOLD:
        speed *= (100 + 10 * ts) / 100.0
    return d, d / speed * 3600 / SPEED_DIV / 60.0


def units_at(wref):
    cols = ",".join("u%d" % i for i in range(1, 12))
    r = sql("SELECT %s,hero FROM %s_units WHERE vref=%d;" % (cols, keeper.TAG, int(wref)))
    if not r:
        return {}
    vals = [int(float(v)) for v in r[0][:11]]
    out = {str(i + 1): vals[i] for i in range(11) if vals[i] > 0}
    out["hero"] = int(float(r[0][11]))
    return out


def hero_of(uid):
    r = sql("SELECT heroid,wref,dead,level,health,unit FROM %s_hero WHERE uid=%d AND dead=0 "
            "ORDER BY level DESC LIMIT 1;" % (keeper.TAG, int(uid)))
    if not r:
        return None
    return {"id": int(r[0][0]), "wref": int(r[0][1]), "level": int(r[0][3]),
            "health": float(r[0][4]), "unit": int(r[0][5])}


def a2b(fields):
    parts = " ".join('-d "%s=%s"' % (k, v) for k, v in fields.items())
    return keeper.curl('-b %s -c %s -L -X POST "%s/a2b.php" %s'
                       % (keeper.JAR, keeper.JAR, keeper.BASE, parts), timeout=90)


def pending_move(wref, wid):
    n = one("SELECT COUNT(*) FROM %s_movement WHERE `from`=%d AND `to`=%d AND proc=0;"
            % (keeper.TAG, int(wref), int(wid)))
    return int(float(n or 0)) > 0


def do_send(job):
    """返回 (ok, msg)。"""
    uid = int(job.get("uid") or keeper.MY_UID)
    wref = int(job["wref"])
    x, y = int(job["x"]), int(job["y"])
    mode = MODE_CODE[job.get("mode", "attack")]
    units = {("t" + k): int(v) for k, v in job["units"].items() if int(v) > 0}

    wid = target_wid(x, y)
    if not wid:
        return False, "目标坐标无效 (%d|%d)" % (x, y)

    tgt = village_info(wid)
    if mode in ("3", "4"):
        owner = tgt and int(tgt["owner"])
        if owner != 3 and owner not in FARM_UIDS:
            return False, "安全拦截：目标 %d 归属 %s，既不是娜塔族(3)也不在农场白名单" % (wid, owner)
    elif tgt and tgt["owner"] != uid:
        return False, "安全拦截：增援目标归属 %s，不是本账号" % tgt["owner"]

    if pending_move(wref, wid):
        return True, "已有在途行军 %d→%d，跳过（防重复）" % (wref, wid)

    have = units_at(wref)
    for k, v in list(units.items()):
        if not k.startswith("t"):
            continue
        slot = k[1:]
        if slot == "11":
            continue
        avail = int(have.get(slot, 0))
        if avail < v:
            # 留 3% 余量：断粮/人口损耗会让“刚好等于库存”的请求被服务器拒绝
            safe = int(avail * 0.97)
            units[k] = safe
            log("  ⚠ %s 兵不够：%s 要 %d 只有 %d，按 %d 发（留 3%% 余量）"
                % (wref, k, v, avail, safe))
    if units.get("t11"):
        h = hero_of(uid)
        if not h or h["wref"] != wref:
            log("  ⚠ 英雄不在本村（%s），本波不带英雄" % (h and h["wref"]))
            units.pop("t11", None)

    if not any(k == "t11" or v > 0 for k, v in units.items()):
        return False, "本村没有可出兵力"

    if not keeper.ensure_login():
        return False, "登录失败"

    keeper.curl('-b %s -c %s -L -o /dev/null "%s/dorf1.php?newdid=%d"'
                % (keeper.JAR, keeper.JAR, keeper.BASE, wref))

    step1 = {"c": mode, "x": x, "y": y, "s1": "ok", "id": "39", "spy": "1"}
    step1.update(units)
    html = a2b(step1)
    m = re.search(r'name="timestamp_checksum" value="([^"]+)"', html)
    ck = re.search(r'name="ckey" value="([^"]+)"', html)
    if not m:
        errs = [re.sub(r"<[^>]+>", "", e).strip()
                for e in re.findall(r'class="error"[^>]*>(.*?)</span>', html, re.S)]
        return False, "第一步没有确认令牌：%s" % ("; ".join(e for e in errs[:2] if e) or "无错误文本")

    step2 = dict(step1)
    step2.update({"a": "533374", "timestamp_checksum": m.group(1),
                  "ckey": ck.group(1) if ck else ""})
    html2 = a2b(step2)
    errs = [re.sub(r"<[^>]+>", "", e).strip()
            for e in re.findall(r'class="error"[^>]*>(.*?)</span>', html2, re.S)]
    errs = [e for e in errs if e]
    if errs and "already processed" not in errs[0]:
        return False, "第二步被拒：" + "; ".join(errs[:2])

    time.sleep(2)
    if pending_move(wref, wid):
        return True, "已下发 %s→%d（%s）" % (wref, wid, MODE_CN[mode])
    txt = re.sub(r"<script.*?</script>", " ", html2, flags=re.S)
    txt = re.sub(r"<style.*?</style>", " ", txt, flags=re.S)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return False, "第二步返回正常但没查到行军，未确认（%s）" % txt[:140]


def tick(now=None):
    plan = load(PLAN, {"jobs": []})
    st = load(STATE, {})
    now = now or int(time.time())
    changed = False
    for job in plan.get("jobs", []):
        jid = str(job.get("id"))
        s = st.get(jid, {})
        if s.get("done"):
            continue
        at = parse_at(job["at"])
        window = int(job.get("window_min", 6)) * 60
        if now < at:
            continue
        if now > at + window:
            if s.get("status") != "expired":
                s.update({"status": "expired", "err": "超过时间窗未发出"})
                st[jid] = s
                changed = True
                log("✗ %s 过期未发（计划 %s）" % (jid, job["at"]))
                try:
                    keeper.send_mail("[Travian] 出兵失败：%s" % jid,
                                     "计划时间 %s，超过 %d 分钟窗口仍未发出。\n最近错误：%s"
                                     % (job["at"], window // 60, s.get("err", "无")))
                except Exception:
                    pass
            continue
        s["attempts"] = int(s.get("attempts", 0)) + 1
        use_account(job)
        ok, msg = do_send(job)
        s["at_try"] = time.strftime("%Y-%m-%d %H:%M:%S")
        s["err"] = "" if ok else msg
        if ok:
            s["done"] = True
            s["status"] = "sent"
            s["result"] = msg
            log("✓ %s %s" % (jid, msg))
            try:
                keeper.send_mail("[Travian] 出兵成功：%s" % jid, msg)
            except Exception:
                pass
        else:
            s["status"] = "retry"
            log("… %s 第 %d 次失败：%s" % (jid, s["attempts"], msg))
        st[jid] = s
        changed = True
    if changed:
        save_state(st)


def check(now=None, out=None):
    out = out if out is not None else []
    plan = load(PLAN, {"jobs": []})
    st = load(STATE, {})
    now = now or int(time.time())
    out.append("服务器时间 %s" % time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)))
    if not plan.get("jobs"):
        out.append("计划为空：%s" % PLAN)
    for job in plan.get("jobs", []):
        use_account(job)
        jid = str(job.get("id"))
        at = parse_at(job["at"])
        left = (at - now) / 60.0
        mode = MODE_CODE[job.get("mode", "attack")]
        uid = int(job.get("uid") or keeper.CFG.get("my_uid", 7))
        wref = int(job["wref"])
        x, y = int(job["x"]), int(job["y"])
        wid = target_wid(x, y)
        info = village_info(wref)
        tgt = village_info(wid) if wid else None
        have = units_at(wref)
        d = eta_minutes(wref, x, y, job["units"])
        need = {k: int(v) for k, v in job["units"].items()}
        lack = []
        for k, v in need.items():
            if k == "11":
                continue
            if int(have.get(k, 0)) < v:
                lack.append("t%s 要%d 有%d" % (k, v, int(have.get(k, 0))))
        hero = hero_of(uid) if need.get("11") else None
        hero_ok = (hero and hero["wref"] == wref)
        s = st.get(jid, {})
        status = "已发" if s.get("done") else ("过期" if now > at + int(job.get("window_min", 6)) * 60
                                              else ("待发" if now < at else "应发未发"))
        out.append("[%s] %s  %s（%s %d|%d）%s" %
              (status, jid, job["at"], job.get("mode"), x, y,
               ("  还剩 %.0f 分钟" % left) if left > 0 else ""))
        out.append("  出兵村 %s(%d|%d) → 目标 %s(%d) 归属 %s" %
              (info["name"] if info else "?", info["x"] if info else 0,
               info["y"] if info else 0, tgt["name"] if tgt else "?", wid,
               tgt["owner"] if tgt else "?"))
        if d:
            arrive = time.strftime("%H:%M", time.localtime(now + d[1] * 60))
            out.append("  距离 %.0f 格 ≈ %.0f 分钟（此刻发 %s 到）" % (d[0], d[1], arrive))
        out.append("  现有 %s，计划 %s%s" % (
            {k: v for k, v in have.items() if k != "hero"},
            need, "，缺：" + "; ".join(lack) if lack else "，兵力充足"))
        if need.get("11"):
            out.append("  英雄：%s" % ("在村 ✓" if hero_ok else "不在村 ✗（%s）" % (hero and hero["wref"])))
        if wid and tgt and mode in ("3", "4"):
            own = int(tgt["owner"])
            if own != 3 and own not in FARM_UIDS:
                out.append("  ✗ 安全：目标归属 %s，不在开火白名单" % own)
            elif own != 3:
                out.append("  ✓ 农场目标（死号 %s）" % own)


def report():
    """战后简报：发一封邮件（服务器 cron 调用，不依赖本机）。"""
    plan = load(PLAN, {"jobs": []})
    st = load(STATE, {})
    lines = []
    tgt = None
    for j in plan.get("jobs", []):
        if j.get("mode") == "attack":
            tgt = (int(j["x"]), int(j["y"]))
            break
    if tgt:
        wid = target_wid(*tgt)
        wid = wid or 0
        info = village_info(wid) if wid else None
        cols = ",".join("u%d" % i for i in range(41, 51))
        n = one("SELECT %s FROM %s_units WHERE vref=%d;"
                % (cols, keeper.TAG, wid)) if wid else None
        row = sql("SELECT %s FROM %s_units WHERE vref=%d;" % (cols, keeper.TAG, wid)) if wid else []
        tot = sum(int(float(x)) for x in row[0]) if row else 0
        lines.append("目标 %s(%s) 剩余守军：%s" % (info["name"] if info else "?", wid, "{:,}".format(tot)))
        mv = sql("SELECT moveid,sort_type,`from`,proc FROM %s_movement WHERE `to`=%d "
                 "AND starttime>UNIX_TIMESTAMP()-43200 ORDER BY moveid;" % (keeper.TAG, wid))
        lines.append("12 小时内到该目标的进攻：%d 条，已结算 %d 条"
                     % (len(mv), len([m for m in mv if str(m[3]) == "1"])))
    lines.append("")
    lines.append("-- 计划状态 --")
    for j in plan.get("jobs", []):
        s = st.get(str(j.get("id")), {})
        lines.append("%-8s %-16s %s" % (j.get("id"), j.get("at"),
                                        "已发" if s.get("done") else (s.get("status") or "未到点")))
    body = "\n".join(lines)
    print(body)
    try:
        keeper.send_mail("[Travian] 战况简报", body)
    except Exception:
        pass


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "tick"
    now = None
    if "--now" in sys.argv:
        now = parse_at(sys.argv[sys.argv.index("--now") + 1])
    if cmd == "tick":
        tick(now)
    elif cmd == "check":
        lines = []
        check(now, lines)
        print("\n".join(lines))
    elif cmd == "report":
        report()
    elif cmd == "preflight":
        lines = []
        check(now, lines)
        body = "\n".join(lines)
        print(body)
        try:
            keeper.send_mail("[Travian] 明日联合攻坚 · 出发前体检", body)
        except Exception:
            pass
    elif cmd == "status":
        print(json.dumps(load(STATE, {}), ensure_ascii=False, indent=1))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()

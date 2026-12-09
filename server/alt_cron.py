#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""服务器端多账号值班（无 LLM）：
  1. 主账号：图纸激活后，在新都（19023）启动世界奇迹 Lv1；
  2. lucky / 鱼：复用 keeper 的补建造、金币完工、练兵逻辑。

cron: 20 * * * * flock -n /var/lock/travian-alt.lock python3 /data/travian-agent/alt_cron.py
"""
import json
import os
import sys
import time

sys.path.insert(0, "/data/travian-agent")
import keeper  # noqa: E402

AGENT = "/data/travian-agent"
CFG = keeper.CFG
TAG = keeper.TAG

WW_VILLAGE = 19023          # 新都（首都）
WW_COST1 = (66700, 69050, 72200, 13200)


def setup(uid, creds, jar):
    keeper.MY_UID = uid
    keeper.CREDS = creds
    keeper.JAR = jar
    d = os.path.dirname(jar)
    os.makedirs(d, exist_ok=True)
    try:
        os.chmod(d, 0o700)
    except Exception:
        pass


def cred_file(key, a):
    """把 alt_accounts.json 的一项转成 keeper 能读的账号文件。"""
    p = AGENT + "/.config/%s.json" % key
    src = AGENT + "/.config/alt_accounts.json"
    try:
        stale = (not os.path.exists(p)) or os.path.getmtime(p) < os.path.getmtime(src)
    except Exception:
        stale = True
    if stale:
        obj = {"username": a["username"], "password": a["password"],
               "host": CFG.get("travian_host", ""), "uid": a["uid"]}
        with open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
        os.chmod(p, 0o600)
    return p


def troops(uid):
    try:
        r = keeper.sql(
            "SELECT IFNULL(SUM(u.u1+u.u2+u.u3+u.u4+u.u5+u.u6+u.u7+u.u8+u.u9+u.u10),0) "
            "FROM %s_units u JOIN %s_vdata v ON v.wref=u.vref WHERE v.owner=%d;"
            % (TAG, TAG, uid))
        return int(float(r[0][0]))
    except Exception:
        return -1


def run_alt(key):
    try:
        alts = json.load(open(AGENT + "/.config/alt_accounts.json", encoding="utf-8"))
    except Exception as e:
        keeper.log("ALT 读取账号失败：%s" % e)
        return
    a = alts.get(key)
    if not a:
        return
    setup(a["uid"], cred_file(key, a), AGENT + "/%s/cookies.txt" % key)
    if not keeper.ensure_login():
        keeper.log("ALT %s 登录失败" % key)
        return
    probs = keeper.doctor()
    if probs:
        keeper.log("ALT %s 体检异常，跳过：%s" % (key, "；".join(probs)))
        return
    # 每个小号独立的 NPC 置换冷却状态
    keeper.STATE = AGENT + "/alt-state-%s.json" % key
    st = keeper.load_json(keeper.STATE, {})
    before = troops(a["uid"])
    b_ok, b_skip = keeper.autobuild()
    g_ok, g_spent = keeper.finish_builds()
    t_ok = keeper.train()
    try:
        s_ok = keeper.npc_swap(st, min_gain=30000, max_gold=9)
        keeper.save_state(st)
    except Exception as exc:
        s_ok = 0
        keeper.log("ALT %s NPC 置换异常：%s" % (key, exc))
    after = troops(a["uid"])
    keeper.log("ALT %s：建造 %d（跳过 %d），加速 %d 村/%d 金币，练兵 %d，置换 %d 村，兵力 %s→%s"
               % (key, b_ok, b_skip, g_ok, g_spent, t_ok, s_ok, before, after))
    if before > 1000 and after >= 0 and after < before * 0.8:
        keeper.send_mail("[Travian][警报] %s 兵力异常下降" % a["username"],
                         "%s 一轮自动化前 %d 兵，之后只剩 %d。\n"
                         "本轮动作：建造 %d、加速 %d 村、练兵 %d。\n"
                         "若怀疑是自动化导致，请立刻停用该账号的 cron。"
                         % (a["username"], before, after, b_ok, g_ok, t_ok))


def ww_boot():
    """主账号：图纸激活后在新都启动 WW Lv1（只启动一次）。"""
    setup(7, AGENT + "/.config/account.json", AGENT + "/cookies.txt")
    if not keeper.ensure_login():
        keeper.log("WW 登录失败")
        return
    try:
        art = int(float(keeper.sql(
            "SELECT COUNT(*) FROM %s_artefacts WHERE owner=7 AND type=11 AND active=1 AND del=0;"
            % TAG)[0][0]))
        if art < 1:
            return
        row = keeper.sql("SELECT f99,f99t FROM %s_fdata WHERE vref=%d;" % (TAG, WW_VILLAGE))[0]
        lvl, typ = int(float(row[0])), int(float(row[1]))
        if typ == 40:
            return
        r = keeper.sql("SELECT wood,clay,iron,crop FROM %s_vdata WHERE wref=%d;"
                       % (TAG, WW_VILLAGE))[0]
        have = [int(float(x)) for x in r]
        if any(h < c for h, c in zip(have, WW_COST1)):
            keeper.log("WW：图纸已激活，新都资源不足 %s，等待" % have)
            return
        keeper.curl('-b %s -c %s -L -o /dev/null "%s/dorf1.php?newdid=%d"'
                    % (keeper.JAR, keeper.JAR, keeper.BASE, WW_VILLAGE))
        ck = keeper.checker()
        if not ck:
            keeper.log("WW：没有 checker")
            return
        keeper.curl('-b %s -c %s -o /dev/null "%s/dorf2.php?id=99&a=40&c=%s"'
                    % (keeper.JAR, keeper.JAR, keeper.BASE, ck))
        time.sleep(1)
        after = keeper.sql("SELECT f99,f99t FROM %s_fdata WHERE vref=%d;"
                           % (TAG, WW_VILLAGE))[0]
        ok = int(float(after[1])) == 40
        keeper.log("WW：新都世界奇迹 " + ("已启动" if ok else "未生效（f99t=%s）" % after[1]))
    except Exception as e:
        keeper.log("WW 异常：%s" % e)


def main():
    keeper.LOG = AGENT + "/alt_keeper.log"
    ww_boot()
    for key in ("lucky", "fish", "zhazha"):
        try:
            run_alt(key)
        except Exception as e:
            keeper.log("ALT %s 异常：%s" % (key, e))


if __name__ == "__main__":
    main()

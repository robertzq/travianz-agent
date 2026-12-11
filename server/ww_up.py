#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""世界奇迹自动升级：新都（19023）的 99 号建筑。

资源够就立刻开造下一级，不花金币、不排队别的建筑（奇迹村只造奇迹）。
由 cron 每 10 分钟跑一次；造价直接从游戏自己的 buidata.php 取，避免手抄漂移。

为什么需要：材料是由渣渣那边商队一趟趟运过来的，到了就该马上变成等级，
否则仓库里的资源在娜塔反扑时会被抢，而且一级要白等几个小时。
"""
import json
import subprocess
import sys
import time

sys.path.insert(0, "/data/travian-agent")
import keeper  # noqa: E402

TAG = keeper.TAG
WW = 19023
LOG = "/data/travian-agent/ww.log"


def log(msg):
    line = "%s  %s" % (time.strftime("%m-%d %H:%M:%S"), msg)
    print(line)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def cost(level):
    """目标等级 level 的四项造价 + 基础时长（游戏表 bid40[level]）。"""
    php = ('include "/var/www/html/GameEngine/Data/buidata.php";'
           'echo json_encode($bid40[%d]);' % int(level))
    p = subprocess.run(["docker", "exec", "travianz-web", "php", "-r", php],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       universal_newlines=True)
    try:
        d = json.loads(p.stdout)
        return [int(d["wood"]), int(d["clay"]), int(d["iron"]), int(d["crop"]),
                int(d.get("time", 0))]
    except Exception:
        return []


def main():
    row = keeper.sql("SELECT f99,f99t FROM %s_fdata WHERE vref=%d;" % (TAG, WW))
    if not row:
        log("查不到新都")
        return
    lvl, typ = int(float(row[0][0])), int(float(row[0][1]))
    if typ != 40:
        log("新都还没激活奇迹（f99t=%s），跳过" % typ)
        return
    if lvl >= 100:
        log("奇迹已 100 级")
        return
    busy = keeper.sql("SELECT COUNT(*) FROM %s_bdata WHERE wid=%d AND field=99;" % (TAG, WW))
    if busy and int(float(busy[0][0])) > 0:
        return                      # 正在造，什么都不做

    want = lvl + 1
    c = cost(want)
    if len(c) < 4:
        log("取 Lv%d 造价失败" % want)
        return
    c = c[:4]
    have = keeper.sql("SELECT ROUND(wood),ROUND(clay),ROUND(iron),ROUND(crop) "
                      "FROM %s_vdata WHERE wref=%d;" % (TAG, WW))
    h = [int(float(x)) for x in have[0]]
    if any(a < b for a, b in zip(h, c)):
        lack = ["%s 缺 %s" % (n, "{:,}".format(b - a))
                for n, a, b in zip("木泥铁粮", h, c) if a < b]
        log("Lv%d 差料：%s（现有 %s）"
            % (want, "；".join(lack), "/".join("{:,}".format(x) for x in h)))
        return

    if not keeper.ensure_login():
        log("登录失败")
        return
    keeper.curl('-b %s -c %s -L -o /dev/null "%s/dorf1.php?newdid=%d"'
                % (keeper.JAR, keeper.JAR, keeper.BASE, WW))
    ck = keeper.checker()
    if not ck:
        log("没有 checker")
        return
    keeper.curl('-b %s -c %s -o /dev/null "%s/dorf2.php?id=99&a=40&c=%s"'
                % (keeper.JAR, keeper.JAR, keeper.BASE, ck))
    time.sleep(1)
    after = keeper.sql("SELECT f99 FROM %s_fdata WHERE vref=%d;" % (TAG, WW))[0][0]
    q = keeper.sql("SELECT level,timestamp FROM %s_bdata WHERE wid=%d AND field=99;"
                   % (TAG, WW))
    if q:
        log("✓ 已排产 Lv%s，预计 %s 完成（现有 %s）"
            % (q[0][0], time.strftime("%m-%d %H:%M", time.localtime(int(float(q[0][1])))),
               "/".join("{:,}".format(x) for x in h)))
    else:
        log("✗ 排产未生效（f99 仍为 %s），可能被别的建造占着队列" % after)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""看住 dockerd 的 CPU。

2026-12-08 的事故：两个卡住的 `docker logs` 客户端持有已被截断的
container json.log 偏移，dockerd 在 EOF 上死循环 pread64，吃掉两个核。

本脚本每 2 分钟跑一次：
  1. 清掉卡住的 docker CLI（logs/attach 超过 2 分钟、orphan exec 超过 10 分钟）；
  2. 采样 dockerd CPU，超过阈值先清理、再复查，仍然高就发邮件；
  3. 只做清理和告警，不重启 docker（tailchat 容器是 restart=no，重启会全停）。

cron: */2 * * * * flock -n /var/lock/travian-guard.lock python3 /data/travian-agent/guard.py
"""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, "/data/travian-agent")
import keeper  # noqa: E402

LOG = "/data/travian-agent/guard.log"
STATE = "/data/travian-agent/guard_state.json"
THRESHOLD = 60.0          # dockerd 占用超过这个百分比就算异常
ALERT_EVERY = 30 * 60     # 同一类告警最多 30 分钟一次
TICK = os.sysconf("SC_CLK_TCK")


def log(msg):
    line = "%s  %s\n" % (time.strftime("%m-%d %H:%M:%S"), msg)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass


def dockerd_pid():
    try:
        with open("/var/run/docker.pid") as f:
            return int(f.read().strip())
    except Exception:
        return None


def cpu_percent(pid, sample=2.0):
    def ticks():
        with open("/proc/%d/stat" % pid) as f:
            parts = f.read().rsplit(") ", 1)[1].split()
        return int(parts[11]) + int(parts[12])
    try:
        a = ticks()
        time.sleep(sample)
        b = ticks()
        return (b - a) / float(TICK) / sample * 100.0
    except Exception:
        return 0.0


def docker_cli():
    out = subprocess.run(["ps", "-eo", "pid=,ppid=,etimes=,args="],
                         stdout=subprocess.PIPE, universal_newlines=True).stdout
    rows = []
    for line in out.splitlines():
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        pid, ppid, age, args = parts
        if not args.startswith("docker "):
            continue
        rows.append((int(pid), int(ppid), int(age), args))
    return rows


def kill_stuck(verbose=True):
    killed = []
    for pid, ppid, age, args in docker_cli():
        stuck = False
        if ("docker logs" in args or "docker attach" in args) and age > 120:
            stuck = True
        if "docker exec" in args and ppid == 1 and age > 600:
            stuck = True
        if stuck:
            try:
                os.kill(pid, 15)
                killed.append((pid, age, args[:70]))
            except Exception:
                pass
    if killed and verbose:
        for pid, age, args in killed:
            log("清理卡住的 docker CLI pid=%d 已运行 %ds：%s" % (pid, age, args))
    return killed


def load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(st):
    try:
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump(st, f)
    except Exception:
        pass


def maybe_alert(st, key, cpu):
    now = time.time()
    last = st.get(key, 0)
    if now - last < ALERT_EVERY:
        return
    st[key] = now
    save_state(st)
    keeper.send_mail(
        "[Travian][警报] dockerd CPU 异常",
        "dockerd 当前占用约 %.0f%% CPU（阈值 %.0f%%）。\n"
        "已自动清理卡住的 docker CLI，但仍然偏高。\n\n"
        "下一步可手动执行：systemctl restart docker\n"
        "（注意：tailchat 容器是 restart=no，重启后需要 docker start）" % (cpu, THRESHOLD))


def main():
    pid = dockerd_pid()
    if not pid:
        return
    cpu = cpu_percent(pid)
    if cpu < THRESHOLD:
        # 平时也顺手收掉明显卡死的客户端（超过 1 小时）
        for p, ppid, age, args in docker_cli():
            if age > 3600 and ("docker logs" in args or "docker attach" in args):
                try:
                    os.kill(p, 15)
                    log("清理长时间挂着的 docker CLI pid=%d %ds：%s" % (p, age, args[:70]))
                except Exception:
                    pass
        return

    st = load_state()
    log("dockerd CPU %.0f%%（阈值 %.0f%%），开始清理" % (cpu, THRESHOLD))
    killed = kill_stuck()
    time.sleep(3)
    cpu2 = cpu_percent(pid)
    log("清理 %d 个后 CPU %.0f%%" % (len(killed), cpu2))
    if cpu2 >= THRESHOLD:
        if cpu2 >= THRESHOLD * 2:
            log("仍然严重超载，建议重启 docker")
        maybe_alert(st, "dockerd_cpu", cpu2)


if __name__ == "__main__":
    main()

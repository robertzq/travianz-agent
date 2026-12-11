# 换新世界（World 2）部署清单

当前仓库是 **World 1（2026-04-08 开服）** 的完整状态，打 tag `world1-final`。
上游 TravianZ 有新提交，World 1 结束后建议 **clone 新版游戏代码重新部署**，本文件是迁移清单。

---

## 1. 本仓库里有什么

| 目录 | 作用 | 新世界是否复用 |
|---|---|---|
| `tv` | 本地 CLI（session / send / attack / build / train / swap…） | ✅ 改配置即可 |
| `server/keeper.py` | 主号自动建造 / 练兵 / NPC 置换 / 日报 | ✅ |
| `server/alt_cron.py` | 托管号（zhazha / lucky / 鱼）值班 | ✅ |
| `server/guard.py` | 服务器守护（docker CPU、卡进程） | ✅ |
| `server/strike.py` | 服务器端定时出兵（计划文件驱动） | ✅ 换计划文件 |
| `server/endgame.py` | 末盘监控 + 娜塔反扑预警 + 胜利结算页 | ✅ |
| `server/ww_up.py` | 奇迹村自动升级（资源够就开造） | ✅ |
| `server/ww_supply.py` | 木/泥/铁持续送进奇迹村（按缺口发车） | ✅ |
| `server/wh_upgrade.py` | 奇迹村仓库无限升（槽 20/29/35） | ✅ |
| `server/crop_overflow.py` | 奇迹村粮溢出外运 | ✅ |
| `server/crop_topup.py` | 存兵村粮食补给 | ✅ |
| `viz/export/export_viz.py` | 态势图导出（只读 DB，部署到 `/data/travian-agent/export_viz.py`） | ✅ |
| `viz/` | 态势图前端（v2，`/trstatus/`） | ✅ |
| `server/strike-plan.example.json` | 出兵计划模板 | ✅ 抄一份改成新世界 |
| `deploy/game-patches/` | 对游戏源码的补丁 | ✅ 需要重新打 |
| `STRATEGY.md` | 战略手册（规则、公式、机制） | ✅ 大部分通用 |

**生成物，不要提交/拷贝**：`data.js`、`history.json`、`out/*.json`、`strike-state.json`、`*.log`。

---

## 2. 游戏源码改动（只有 1 处）

`deploy/game-patches/ww100-victory.patch`：奇迹到 100 级时，除了原有的
`TRUNCATE bdata`，再调用 `displaySystemMessage()` 弹一次全服公告，并链接到结算页。

打补丁（新版代码路径可能略有偏移，失败就手工对照 hunk 贴）：

```bash
# 在游戏源码目录
patch -p0 -i /path/to/ww100-victory.patch
# 容器部署的话：
docker cp GameEngine/Automation.php travianz-web:/var/www/html/GameEngine/Automation.php
docker exec travianz-web php -l /var/www/html/GameEngine/Automation.php
```

> World 1 线上的备份在服务器 `/data/travian-agent/Automation.php.bak-*`，可用于回滚。

---

## 3. 新世界要改的常量 / 配置

| 位置 | 键 | World 1 值 | 说明 |
|---|---|---|---|
| 游戏 `GameEngine/config.php` | `START_DATE` | `08.04.2026` | 开服日期（娜塔/奇迹时间都按它算） |
| 游戏 `config.php` | `SPEED` / `INCREASE_SPEED` | 3 / 3 | 行军 `分钟 = 距离 ÷ 最慢速度 × 20`；建造时间 ÷ SPEED |
| `config.json` / `config.*.json` | `base_url`、账号、密码 | — | 每个号一份 |
| `server/*.py` | `TAG = "s4343_"` | `s4343_` | **DB 前缀会变**，全局替换 |
| `server/*.py` | `MY_UID` / 托管 uid | 7 / 11 / 15 / 10 | 新服 id 会变 |
| `strike-plan.json` | 目标坐标 / 出发村 / 时间 | — | 新世界重新排 |
| `viz` | 无硬编码 DB | — | 只读 `data.js` |

命令里 `s4343_` 出现的位置：`server/*.py`、`tv`（`TAG` 常量）、SQL 脚本。

> `strike.py` 的 `ACCOUNTS` 表把 uid 映射到账号目录/凭据（7 主号、10 鱼、11 zhazha、15 lucky）。
> 新世界 uid 会变，**先改这张表**；计划里每条任务也建议显式带 `agent` / `creds`。

---

## 4. 服务器 cron（World 1 现役）

```cron
* * * * *   docker exec travianz-web php /var/www/html/GameEngine/Automation.php
0 * * * *   flock -n /var/lock/travian-keeper.lock   python3 /data/travian-agent/keeper.py
20 * * * *  flock -n /var/lock/travian-alt.lock      python3 /data/travian-agent/alt_cron.py
*/2 * * * * flock -n /var/lock/travian-guard.lock    python3 /data/travian-agent/guard.py
*/15 * * * * flock -n /var/lock/travian-viz.lock     python3 /data/travian-agent/export_viz.py
*/15 * * * * flock -n /var/lock/travian-endgame.lock python3 /data/travian-agent/endgame.py
*/10 * * * * flock -n /var/lock/travian-ww.lock      python3 /data/travian-agent/ww_up.py
*/2 * * * *  flock -n /var/lock/travian-wh.lock      python3 /data/travian-agent/wh_upgrade.py
*/10 * * * * flock -n /var/lock/travian-supply.lock  python3 /data/travian-agent/ww_supply.py
*/20 * * * * flock -n /var/lock/travian-topup.lock   python3 /data/travian-agent/crop_topup.py
25 */2 * * * flock -n /var/lock/travian-crop.lock    python3 /data/travian-agent/crop_overflow.py
* * * * *   flock -n /var/lock/travian-strike.lock   python3 /data/travian-agent/strike.py tick
30 12 * * * flock -n /var/lock/travian-strike.lock   python3 /data/travian-agent/strike.py preflight
```

新世界直接复制，改路径/账号即可。

---

## 5. 迁移顺序

1. 备份 World 1 数据库 + 本站静态目录 + `Automation.php`。
2. clone 新版 TravianZ，按它的安装说明建库（注意新 DB 前缀）。
3. 打 `ww100-victory.patch`，`php -l` 通过。
4. 部署 `server/` 与 `viz/`，全局替换 `s4343_` → 新前缀。
5. 配 `config*.json`（账号/密码/域名），跑 `./tv doctor`、`./tv brief` 验证。
6. 装 cron；先只开 `guard` + `export_viz`，确认无误再开 `keeper` / `alt_cron` / `strike`。
7. 态势图：`/data/profile/trstatus/` 指向新站，历史会从 0 开始积累。

---

## 6. World 1 踩过的坑（新世界别再踩）

- **行军公式**：`分钟 = 距离 ÷ 最慢兵种速度 × 20`（`INCREASE_SPEED=3`）；训练场 ≥20 格时再乘 `(100+10×等级)/100`。英雄速度取其所骑兵种。
- **`tv send` 两个坑**：老行军会假成功（要用发送前后 `max(moveid)` 判断）；错误信息是嵌套 `<span class="error"><b>`；商队容量 = 市场等级 × 1500。
- **世界奇迹**：`fdata.f99t=40`，等级在 `f99`，建造队列在 `bdata`（`type=40`）；升级 URL 是 `dorf2.php?a=99&c=<checker>`。
- **奇迹村不能 NPC 置换**（`Market.php` 对 `f99t=40` 直接 return）。
- **娜塔族**：静态驻军，不会补兵；每 5 级（以及 96–99）触发首都两波固定编成，8 小时后到。
- **图纸**：要先拆掉守方宝物库（`gid 27`）才能认领。
- **征服**：需要元老降忠诚；娜塔村不要尝试。

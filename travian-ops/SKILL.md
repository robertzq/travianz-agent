---
name: travian-ops
description: 运营自建 TravianZ 账号：每日资源与军队情报、爆仓检查、建造/练兵队列、来袭威胁、世界奇迹进度、战局排名，以及通过游戏 HTTP 接口执行建造、练兵、侦察与出兵。用户问 Travian 局势、让我发展账号、盯资源、规划战争时使用。
---

# Travian 运营助手

> 战略执行前先读 `STRATEGY.md`（本服适配版指挥官手册：权限、每日循环、硬规则）。
> 没有 `STRATEGY.md` 就先用 `docs/STRATEGY.example.md` 复制一份再改。
> 实例 ID / 游戏域名 / uid / 表前缀见 `config.json`。
>
> **当前战略（2026-12-10 定案）**：新都是唯一奇迹村，全力冲 Lv100；托管号 zhazhalaile 持续爆兵作为主力兵源；奇迹村每 5 级（80/85/90/95）触发娜塔族双波进攻，届时拉 zhazha 兵驻防新都；绝对不打武安君。
>
> **`STRATEGY.md` 含账号/坐标/凭据路径，已被 `.gitignore` 排除，不进公开仓库**；仓库里只有本手册。

## 开工流程（每次会话开始，按顺序）

1. 读 `STRATEGY.md`：权限分级、本服硬规则、村庄定位。
2. 情报：`tv doctor` → `tv brief` → `tv nightlog`（看夜里 keeper 干了什么）→ `tv threats`。
3. **有 FAIL 或来袭：先报告，不做建造/练兵**，等主人决定。
4. 正常：按 `STRATEGY.md` 的五步循环走 —— 扫描 → 对比昨日 → 诊断 1-3 个真瓶颈 → P0/P1/P2 计划 → 执行并验证。
5. 出兵 / 大规模调兵：先给方案，主人确认后再动。花金币只在已授权范围内：NPC 资源置换、金币立即完成建造（保留底线 300）。
6. 收尾：更新 `reports/YYYY-MM-DD-战略战报.md`、往 `reports/history.jsonl` 追加一行；要图就 `tv map --png`。

工具：`./tv`（本仓库根目录）。

> **本机环境（罗盘）**：仓库完整克隆位于 `F:\travianz-agent`（`tv` 主 CLI、`docs/`、`server/keeper.py` 都在这里）；本技能目录含本手册与 STRATEGY 手册（真实版 v1.1）。Windows 下执行示例：`python F:\travianz-agent\tv brief`。
> **配置状态（2026-12-09 已配置）**：`config.json` 已就位（主号 社死的RBT/uid 7，实例 e5221f…）；阿里云 AccessKey 在 `C:\Users\admin\Documents\aliyun_access\.config\AccessKey.csv`（与 `accesskey_csv` 指向一致）；`swas-run` 在 `C:\Users\admin\Documents\aliyun_access\swas-run`（另见 swas-server 技能）。三个小号（鱼/uid 10、zhazha/uid 11、lucky/uid 15）config 归档在 `F:\travianz-agent\configs\`，其中 `account_json` 仍是 Mac 路径，Windows 跑小号前要先改成本地路径。游戏账号 `~/Documents/travian-agent/.config/account.json` 未创建——服务器 keeper 自带会话，只读情报不受影响；需要 `tv login` 重登时再向主人收集凭据。
服务器：阿里云轻量应用服务器，实例 ID 在 `config.json` 的 `instance_id`；游戏源码 `/data/TravianZ`。
账号：见 `config.json` 的 `account_name` / `my_uid`。

## 凭据

- 本机 `.config/account.json`（600，目录 700）：用户名/密码/host/uid。
- 本机 `config.json`：实例 ID、域名、表前缀、uid、agent 目录。
- 服务器 `/data/travian-agent/config.json`（600）：keeper 用。
- 服务器上只有会话 cookie `/data/travian-agent/cookies.txt`（600），不含密码。
- **不要打印、不要提交**。

## 命令

```sh
tv brief                  # 每日情报：资源/容量/爆仓、建造、练兵、兵力、英雄、来袭、奇迹
tv villages | queue | army | threats | wonder | rank | target X Y | prod
tv map                    # Mermaid 全局态势图
tv map --png [路径]        # 渲染 PNG（默认 out/战局.png，同时留一份 .mmd）
tv doctor                 # 只读体检：卡队列/死行军/死英雄/重复行/负兵
tv nightlog [--lines N]   # 看服务器值班机器人最近的日志

tv login                  # 登录（用账号文件），会话存服务器
tv session                # 当前会话 wid / checker / mchecker

tv autobuild [--yes] [--no-finish]  # 每村补建造：资源田槽 + 建筑槽（Plus 时 3 槽）；默认用金币立即完工
tv train [--unit 3|5|6] [--count N] [--yes]   # 3=帝国兵 / 5=帝国骑士 / 6=凯撒骑士
tv build <槽位> [--wref W] [--type T] [--yes] # 1-18 资源田，19-40 建筑；--type 空槽新建
tv swap [--wref W] [--plan 木,泥,铁,粮] [--yes]   # NPC 资源置换（3 金币/村）
tv send --from W --to W [--wood N] [--clay N] [--iron N] [--crop N] [--trips 1|2|3] [--yes]  # 市场运资源
tv recall [--at W] [--from W] [--yes]           # 撤回我们驻在别村的增援（含英雄）
tv finish [--wref W] [--min-minutes N] [--keep N] [--yes]  # 金币立即完成一村所有建造/研究（2 金币/村）
tv attack X Y [--mode attack|raid] [--units 5:100 4:1] [--spy 1] [--wref W] [--yes]
tv reinforce X Y [--units 11:1 2:1] [--wref W] [--yes]
tv scout X Y [--count 1] [--wref W] [--yes]   # 侦察（attack + t4）
```

全部动作默认 dry-run，必须 `--yes` 才下发。

## 硬规则：写操作只走游戏 HTTP 接口

- **禁止用 SQL 写任何游戏表**（`vdata`/`bdata`/`units`/`movement`/`training`…）。
- SQL 只用于只读查询与事后校验。
- 端点（`<BASE>` = `config.json` 的 `travian_base`）：
  - 登录 `POST <BASE>/login.php`（`ft=a4, user, pw, s1=login`）→ 302 + PHPSESSID
  - 切村 `GET <BASE>/dorf1.php?newdid=<wref>`
  - 资源田升级 `GET <BASE>/dorf1.php?a=<1-18>&c=<checker>`
  - 建筑升级 `GET <BASE>/dorf2.php?a=<19-40>&c=<checker>`
  - 空槽新建 `GET <BASE>/dorf2.php?id=<19-40>&a=<类型>&c=<checker>`
  - 练兵 `POST <BASE>/build.php`：`id=<兵营/马厩槽>&ft=t1&t<单位>=<数量>&s1=ok`（**不需要令牌**）
  - 出兵两步：`POST <BASE>/a2b.php`
    1. `c=3|4&x&y&t1..t11&s1=ok` → 返回确认页，内含 `timestamp_checksum`（6 位随机串）
    2. `c=3&a=533374&timestamp_checksum=..&id=39&spy=..&s1=ok` → 真正派出
  - 增援：同上，`c=2`，第二步也带 `a=533374`
  - NPC 置换：`POST <BASE>/build.php`，`id=<市场槽>&ft=mk3&t=3&m2[]=木&m2[]=泥&m2[]=铁&m2[]=粮`（3 金币/次）
  - 金币完工：先 `GET <BASE>/dorf1.php?newdid=<wref>` 切村，再 `GET <BASE>/build.php?id=<已有建筑槽>&buildingFinish=1`（2 金币/村，含建筑大师 3）。**奇迹村（f99t=40）整村失效**：`finishAll()` 被 `if($wwvillage['f99t'] != 40)` 包住，村里任何建筑都不能金币完工，不只是奇迹本身。
  - **拆除已有建筑**：`POST <BASE>/build.php?gid=15&demolish=1&cancel=0&c=<mchecker>`，body `type=<槽位 19-41>` → 写 `demolition` 表 → Automation 到点**只降 1 级**（Lv20→0 要 20 次）。`demolition` 主键 `vref`，**每村同时只能一个拆除任务**。注意 `dorf2.php?a=0&d=<槽位>` 只能取消**队列中**的任务，拆不动已建成的建筑。
  - 市场运资源：先切村，再 `POST <BASE>/build.php`：`id=<市场槽>&ft=mk1&getwref=<目标村>&r1=木&r2=泥&r3=铁&r4=粮&send3=1`
  - 撤回增援：先切到增援所在村，再 `POST <BASE>/a2b.php`：`c=8&ckey=<enforcement.id>&t1..t11`（t11=英雄）
- 令牌来源：`dorf1/dorf2.php` 的 `c` 是 session `checker`；市场用 `mchecker`。每次写动作后轮换，从容器 `/tmp/sess_<PHPSESSID>` 重新读取。

## 关键游戏规则（踩过的坑）

1. **每村并发建造槽 = 1 个资源田槽（1-18）+ 1 个建筑槽（19-40）**；罗马/Plus 再各 +1。第二发同类会静默失败（302 但不进队列）。
   Plus 生效时是 3 槽（第 3 个走 loop 槽，排在队尾），`tv autobuild` 会自动吃满。
2. **非首都资源田封顶 Lv10**，只有首都可到 20。
3. 建造前先看 `build.php?id=<槽位>`：页面出现「足够的资源」= 还差资源，直接跳过。
4. 资源田/仓库升级的费用在 `bid*` 表里；资源不够就换项目。
5. `vdata` 的资源是「上次请求时结算」的快照，60 秒内不动是正常的。
6. dorf1 侧栏的「每小时产量」不可靠，判断饥荒要用库存。
7. 娜塔族 Lv0 奇迹村可侦察；`a2b` 的 `a` 必须字面量 `533374`，否则第一步只当预览。
8. 绿洲：英雄宅（type 37）Lv10=1 个、Lv15=2、Lv20=3；目标在 ±3 格；先清光守军，再由**英雄**同一次进攻占领。
9. 世界奇迹：`f99=100` 获胜；玩家奇迹每 5 级触发一次娜塔族双波进攻，目标只在该奇迹村。
10. 宝物图纸（type 27 宝物库）需要自己的宝物库 Lv10（小图纸）或 Lv20（大图纸），且英雄参与进攻。
11. **奇迹村（`f99t=40`）两个现代化接口全废**（2026-12-10 实测）：`finishAll()`（金币完工）和 `tradeResource()`（NPC 置换）开头都是 `if($wwvillage['f99t'] != 40)`，整村跳过。更坑的是 `tv swap` 在奇迹村**会扣 3 金币但不改资源**（`modifyGold` 在判断之前）。奇迹村的建造只能等自然时间，木料只能靠市场商队运。
12. **仓库/粮仓 Lv20 = 240,000 硬上限**（页面报"建筑已经到达最高等级"）。世界奇迹 Lv100 需木泥铁各 1,000,000 → **必须 5 个仓库（1,200,000）**，4 个只有 96 万，泥铁会差一点卡死。
13. **大仓库(38)/大粮仓(39)前置**：主楼 Lv10+ **且**必须有 **type 6 宝物**（村里 `getOwnUniqueArtefactInfo2(wid,6,1,1)` 或玩家 `(uid,6,2,0)`）或是娜塔村。全服 10 张 type 6 全在娜塔族手里（owner=3, active=0）→ 正常玩家拿不到，此路不通，别浪费时间。
14. **奇迹村扩容只能拆辅助建筑**：15 田村粮仓一个都不能拆（粮产高，拆了天天爆仓）。优先拆 **石匠(34)/马槽(41)/竞技场(14)** —— 只影响建筑耐久、骑兵训练速度、练兵速度，不影响粮产/出兵/运资源。2026-12-10 新都拆了这三个（Lv20/16/15→0，51 级 102 金币），腾出槽 20/29/35 建仓库。
15. **拆除是逐级的**：每次 `demolish` 只降 1 级，且 `demolition` 表主键是 `vref` → **每村同时只能挂一个拆除任务**，多个槽要串行排队。

## 战局观察

- 胜利：任一奇迹 `f99=100`；80/85/90/95 会触发娜塔族进攻。
- 娜塔族有 11 座 Lv0 奇迹村，是静态守军，不会主动发育。
- 建筑图纸（Ancient Construction Plan）总数 14 张：大部分在娜塔族手里，少数在玩家手里；归属用只读 SQL 查 `artefacts` 表。
- 具体对手、奇迹进度、图纸归属：`tv wonder` + 只读 SQL；每日局势图会汇总。

## 奇迹冲刺：仓库扩容（2026-12-10 实战）

奇迹 Lv100 要木泥铁各 100 万，但仓库 Lv20 只装 24 万/个 —— 这是奇迹进度最硬的一道墙。

**扩容路径**（新都 19023 已执行）：

1. **拆 3 个纯辅助建筑腾槽**：石匠(34) Lv20、马槽(41) Lv16、竞技场(14) Lv15 —— 只影响建筑耐久/骑兵训练速度/练兵速度；**粮仓(11) 一个不动**（15 田村粮产高，拆了天天爆仓，主人明确否决）。
2. **空槽建仓库**：`GET dorf2.php?id=<槽>&a=10&c=<checker>`（槽 20/29/35）。
3. **自动化接续**：`/data/travian-agent/wh_upgrade.py`（cron 每 2 分钟 + flock）—— 槽空就建、有仓库就升，直到 3 个都到 Lv20；日志 `wh_upgrade.log`。**注意闸门**：奇迹在造 / 料已够 / 已有 2 个任务 / 仓库已在队列时一律让路（建造时间才是奇迹赛道的物理下限）。
4. **结果**：2 个原有仓库 + 3 个新建 = **5 仓库 = 1,200,000**，够奇迹 Lv100。

**几个必须知道的限制**：

- 奇迹村不能用金币完工（规则 11）→ 仓库 Lv1→20 全靠自然时间排队，约 1–2 天。
- 建筑槽并发上限 3 个（奇迹 + 2 个仓库），第 3 个仓库得排队等槽空。
- 别去碰大仓库(38)：需要 type 6 宝物，全在娜塔族手里（规则 13）。
- `ww_up.py`（奇迹自动升级）的 busy 检查已收窄到只认 `field=99`，否则仓库任务会把奇迹升级永久卡死。

## 服务器值班机器人 keeper（夜间无人值守）

服务器自己跑，不依赖 agent、不烧 token：

```
/data/travian-agent/keeper.py        每小时（cron + flock 防重入）
/data/travian-agent/keeper.log       每轮日志
/data/travian-agent/keeper-state.json 告警去重/威胁 id
/data/travian-agent/config.json      实例/域名/表前缀/uid（600）
/data/travian-agent/.config/account.json   游戏账号（600）
/data/travian-agent/.config/mail.json      邮件告警配置（600）
```

每轮：重登会话 → 体检 → 补建造（3 槽）→ 金币立即完工（剩余 ≥10 分钟、保留 300 金币）→ 补练兵 → NPC 置换（木低时）→ 来袭检测（发邮件）→ 写日志。
每天 08:00 后的第一轮额外发一封「日报」邮件（人口/兵力/队列/来袭/奇迹/高阶局势）。
**不做**：攻击、大规模调兵、SQL 写入。体检有硬故障时只告警、不建造。
邮件标题统一前缀：`[Travian][警报]` / `[Travian][日报]`。
手动跑：`python3 /data/travian-agent/keeper.py`；看日志：`tv nightlog`。

## 日常节奏

1. `tv doctor` 体检（有 FAIL 先修，别急着建造）。
2. `tv brief` 看爆仓与队列。
3. `tv autobuild --yes` 补建造。
4. `tv train --yes` 练骑兵，粮食库存 <3 万的村不练。
5. 出兵前 `tv threats` 确认无在途攻击；侦察用 `tv scout`，确认战报后再 `tv attack`。

## 踩过的大坑：自动化整条链停摆

- 自动化是宿主机 cron 每分钟跑 `docker exec travianz-web php /var/www/html/GameEngine/Automation.php`，**输出丢弃**。
- 某个缺粮村英雄已死（`hero.dead=1`）但 `units.hero=1`，`starvation()` 取不到英雄 → `modifyHero(..., NULL)` → SQL 报错 → 致命错误。
- `buildComplete` 在崩溃点**之前**所以普通建造正常；`sendUnitsComplete`、`MasterBuilder`、娜塔族生成在**之后**，会停摆。
- 症状：普通建造能完工但建筑大师订单永不启动；`loopcon=1` 还会让 `canBuild` 拒绝一切建造。
- 处理：先 `tv doctor`，再看 `bdata.master=1/loopcon=1` 和 `movement.proc=0`；修数据前先备份。

## 踩过的小坑：服务器脚本环境

- **服务器 python3 是 3.6**：`subprocess.run(capture_output=True)` 会抛 `TypeError: __init__() got an unexpected keyword argument 'capture_output'`（3.7+ 才有）。必须写 `stdout=subprocess.PIPE, stderr=subprocess.PIPE` 再 `.decode("utf-8","replace")`。
- **checker 正则要加负向断言**：`(?<![a-z])checker\|s:\d+:"([^"]*)"`，否则 session 文件里的 `mchecker` 会先被匹配上，拿到错误令牌。
- **`ww_up.py` 的 busy 检查必须只查奇迹槽**：原写法 `SELECT COUNT(*) FROM bdata WHERE wid=<奇迹村>` 只要村里有任何建筑任务就跳过升级 —— 建仓库会让奇迹永久停摆。已改为 `... AND field=99`（2026-12-10，备份 `ww_up.py.bak-whfix-*`）。
- **`ww_up.py` 还会崩 `ValueError: could not convert string to float: 'NULL'`**：它取 `level, UNIX_TIMESTAMP(timestamp)` 两列，仓库行的 timestamp 为 NULL。加 `AND field=99` 后同时修掉。
- **crontab 已有一整套自动化**：`Automation.php` 每分钟、`keeper.py` 每小时、`ww_up.py`(*/10)、`ww_supply.py`(*/10，木泥铁进奇迹村)、`wh_upgrade.py`(*/2，奇迹村仓库槽 20/29/35)、`crop_overflow.py`(粮溢出)、`crop_topup.py`(*/20)、`endgame.py`(*/15)、`export_viz.py`(*/15)、`strike.py`、`alt_cron.py`(小号)。加新脚本前先 `crontab -l`，别重复造轮子或打架。

## 态势图（tv map）

输出一段 `mermaid` flowchart：对手（村/人口/兵力/多少天没登录）、我方（村/人口/现役+在训/队列）、娜塔族 Lv0 奇迹村、主要对手的奇迹村。
数据全部来自只读 SQL，随时可重画；适合贴到微信/文档里做战报。
`tv map --png` 用本机 Chrome + mermaid-cli 渲染成 PNG（默认 `out/战局.png`）。

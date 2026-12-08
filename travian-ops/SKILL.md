---
name: travian-ops
description: 运营自建 TravianZ 账号：每日资源与军队情报、爆仓检查、建造/练兵队列、来袭威胁、世界奇迹进度、战局排名，以及通过游戏 HTTP 接口执行建造、练兵、侦察与出兵。用户问 Travian 局势、让我发展账号、盯资源、规划战争时使用。
---

# Travian 运营助手

> 战略执行前先读 `STRATEGY.md`（本服适配版指挥官手册：权限、每日循环、硬规则）。
> 没有 `STRATEGY.md` 就先用 `docs/STRATEGY.example.md` 复制一份再改。
> 实例 ID / 游戏域名 / uid / 表前缀见 `config.json`。

## 开工流程（每次会话开始，按顺序）

1. 读 `STRATEGY.md`：权限分级、本服硬规则、村庄定位。
2. 情报：`tv doctor` → `tv brief` → `tv nightlog`（看夜里 keeper 干了什么）→ `tv threats`。
3. **有 FAIL 或来袭：先报告，不做建造/练兵**，等主人决定。
4. 正常：按 `STRATEGY.md` 的五步循环走 —— 扫描 → 对比昨日 → 诊断 1-3 个真瓶颈 → P0/P1/P2 计划 → 执行并验证。
5. 出兵 / 大规模调兵：先给方案，主人确认后再动。花金币只在已授权范围内：NPC 资源置换、金币立即完成建造（保留底线 300）。
6. 收尾：更新 `reports/YYYY-MM-DD-战略战报.md`、往 `reports/history.jsonl` 追加一行；要图就 `tv map --png`。

工具：`./tv`（本仓库根目录）。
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
  - 金币完工：先 `GET <BASE>/dorf1.php?newdid=<wref>` 切村，再 `GET <BASE>/build.php?id=<已有建筑槽>&buildingFinish=1`（2 金币/村，含建筑大师 3；奇迹村和行宫/宫殿/奇迹本身不生效）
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

## 战局观察

- 胜利：任一奇迹 `f99=100`；80/85/90/95 会触发娜塔族进攻。
- 娜塔族有 11 座 Lv0 奇迹村，是静态守军，不会主动发育。
- 建筑图纸（Ancient Construction Plan）总数 14 张：大部分在娜塔族手里，少数在玩家手里；归属用只读 SQL 查 `artefacts` 表。
- 具体对手、奇迹进度、图纸归属：`tv wonder` + 只读 SQL；每日局势图会汇总。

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

## 态势图（tv map）

输出一段 `mermaid` flowchart：对手（村/人口/兵力/多少天没登录）、我方（村/人口/现役+在训/队列）、娜塔族 Lv0 奇迹村、主要对手的奇迹村。
数据全部来自只读 SQL，随时可重画；适合贴到微信/文档里做战报。
`tv map --png` 用本机 Chrome + mermaid-cli 渲染成 PNG（默认 `out/战局.png`）。

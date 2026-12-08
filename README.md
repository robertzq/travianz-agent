# travian-agent

> 用 LLM Agent + 夜间值班脚本运营**自建 TravianZ 服务器**的工具链：
> **情报走只读 SQL，写操作只走游戏自己的 HTTP 接口**。
> 适合想把自己服当单机/小联盟服来运营、又不想天天点网页的人。

![态势图示例](docs/images/example-map.png)

---

## 目录

1. [它是什么](#1-它是什么)
2. [功能一览](#2-功能一览)
3. [架构与原理](#3-架构与原理)
4. [目录结构](#4-目录结构)
5. [环境要求](#5-环境要求)
6. [快速开始](#6-快速开始)
7. [配置详解](#7-配置详解)
   - [7.1 阿里云 AccessKey](#71-阿里云-accesskey)
   - [7.2 config.json](#72-configjson)
   - [7.3 游戏账号](#73-游戏账号)
   - [7.4 服务器端目录](#74-服务器端目录)
   - [7.5 邮件通知](#75-邮件通知)
   - [7.6 OpenCode Skill 配置](#76-opencode-skill-配置)
   - [7.7 关联到 GitHub 仓库](#77-关联到-github-仓库)
8. [命令用法](#8-命令用法)
9. [夜间值班 keeper](#9-夜间值班-keeper)
10. [每日高阶局势图 / 自动化](#10-每日高阶局势图--自动化)
11. [安全与合规](#11-安全与合规)
12. [常见问题](#12-常见问题)
13. [License](#13-license)

---

## 1. 它是什么

`travian-agent` 是一个跑在**你自己的电脑**上的 CLI + Agent 工作流，通过阿里云轻量应用服务器（SWAS）的 `RunCommand` API，远程操作你自建服务器上的 TravianZ：

- **只读情报**：直接查 MariaDB（村庄、资源、兵力、行军、奇迹、宝物、玩家）；
- **写操作**：只调用游戏自己的 HTTP 端点（登录、切村、建造、练兵、出兵、NPC 置换、金币完工），**绝不 SQL 写游戏表**；
- **夜间值班**：服务器上的 `keeper.py` 每小时自动补建造/金币完工/练兵/查来袭/发邮件；
- **每日汇报**：`tv brief`、`tv map --png`、高阶局势图（纳塔族 / 我们 / 对手）。

核心哲学：

> 情报可以“偷看”数据库，操作必须“像玩家一样点网页”。

---

## 2. 功能一览

| 模块 | 能力 |
|---|---|
| **情报** | `brief` 每日面板、`villages` 资源、`queue` 队列、`army` 驻军、`threats` 来袭、`wonder` 奇迹、`rank` 排名、`target` 查坐标、`prod` 实测产量、`map` 态势图 |
| **建造** | `autobuild` 自动补资源田/建筑/产业建筑/宝物库；`build` 单点升级/空槽新建 |
| **军事** | `train` 练兵、`scout` 侦察、`attack` 攻击/掠夺、`reinforce` 增援 |
| **资源** | `swap` 用 NPC 商人（3 金币/次）在村内 1:1 置换资源；`send` 用市场商队在自己村之间运资源 |
| **加速** | `finish` 用金币（2 金币/村）立即完成一村所有建造/研究；`autobuild` 与 keeper 默认自动加速 |
| **体检** | `doctor` 查卡队列、死行军、死英雄、重复行、负数驻军 |
| **值班** | `server/keeper.py` 每小时建造/练兵/告警/日报 |
| **自动化** | OpenCode automation 或 cron：定时出兵、每日 9 点局势图 |
| **可视化** | Mermaid 态势图，`--png` 直接渲染成图片发微信 |

---

## 3. 架构与原理

```
┌────────────────────────────┐
│ 你的电脑（macOS / Linux）    │
│  tv  +  OpenCode Agent      │
└─────────────┬──────────────┘
              │ 阿里云 SWAS RunCommand（HTTPS 443）
              ▼
┌─────────────────────────────────────────────┐
│ 轻量应用服务器                                │
│  ├─ Docker: travianz-web  (PHP + Apache)     │
│  ├─ Docker: travianz-db   (MariaDB)          │
│  ├─ /data/TravianZ        （游戏源码）        │
│  └─ /data/travian-agent   （keeper / cookie） │
└─────────────────────────────────────────────┘
```

- **SQL 只读**：`tv` 通过 `docker exec travianz-db mariadb ...` 查询，表前缀（安装时生成，例如 `s0000_`）。
- **HTTP 写**：服务器上用 `curl` 访问游戏域名，并用 `--resolve <域名>:443:127.0.0.1` 强制解析到本机，避免公网 DNS/证书问题。
- **会话**：`tv login` 把 `PHPSESSID` 存到服务器 `/data/travian-agent/cookies.txt`（600）。
- **令牌**：建造要 `checker`，市场要 `mchecker`，从容器 `/tmp/sess_<PHPSESSID>` 读取；每次写后轮换。
- **出兵**：`a2b.php` 两步确认（第一步拿 `timestamp_checksum`，第二步带 `a=533374`）。

---

## 4. 目录结构

```
travian-agent/
├── tv                     # 主 CLI（Python 3，单文件）
├── config.example.json    # 配置模板（复制成 config.json）
├── travian-ops/
│   └── SKILL.md           # OpenCode Skill（如何让 Agent 会用这套工具）
├── server/
│   └── keeper.py          # 服务器夜间值班脚本
├── docs/
│   ├── STRATEGY.example.md # 战略手册模板（权限、每日循环、硬规则）
│   └── images/
│       └── example-map.png # 态势图示例
├── .gitignore
└── README.md
```

> `config.json`、`.config/`、`reports/`、`out/`、`STRATEGY.md` 都是本地/真实数据，已被 `.gitignore` 排除。

---

## 5. 环境要求

**本机：**
- Python 3.9+
- `curl`
- 可选：Node.js + `npx`、Google Chrome（`tv map --png` 用 mermaid-cli 渲染）
- 可选：OpenCode（Agent 运行环境）

**服务器：**
- 阿里云轻量应用服务器 / ECS，能跑 Docker
- TravianZ（PHP + MariaDB），已能正常访问
- 能通过 SSH 或阿里云控制台执行命令
- 数据库账号可只读查询（默认 `travianz/travianzpass`，按你的 `docker-compose.yml` 改）

**权限：**
- 阿里云 RAM 用户的 AccessKey，仅授予 SWAS 执行命令权限（见 7.1）

---

## 6. 快速开始

```bash
# 1. 克隆
git clone https://github.com/robertzq/travianz-agent.git
cd travianz-agent

# 2. 配置（不要提交 config.json）
cp config.example.json config.json
$EDITOR config.json

# 3. 游戏账号（不要提交）
mkdir -p .config && chmod 700 .config
cat > .config/account.json <<'JSON'
{
  "username": "你的游戏账号",
  "password": "你的游戏密码",
  "host": "travian.example.com",
  "uid": 7
}
JSON
chmod 600 .config/account.json

# 4. 登录 + 看情报
./tv login
./tv brief
./tv doctor

# 5. 安装 Skill（见 7.6）
# 6. 部署 keeper（见 9）
```

---

## 7. 配置详解

### 7.1 阿里云 AccessKey

`tv` 不需要 SSH，它调用阿里云 **SWAS（轻量应用服务器）** 的 `RunCommand` API 在服务器上执行命令。所以需要一对 AccessKey。

**创建步骤：**

1. 阿里云控制台 → RAM 访问控制 → 用户 → 创建用户（**只勾选“OpenAPI 调用访问”**，不要控制台登录）。
2. 给这个用户授权。最省事是 `AliyunSWASFullAccess`；更小权限的自定义策略：
   ```json
   {
     "Version": "1",
     "Statement": [
       {
         "Effect": "Allow",
         "Action": [
           "swas:RunCommand",
           "swas:DescribeInvocationResult",
           "swas:DescribeInvocationResults"
         ],
         "Resource": "*"
       }
     ]
   }
   ```
3. 创建 AccessKey，保存 CSV。格式（第一行表头，第二行值）：
   ```csv
   AccessKey ID,AccessKey Secret
   LTAIxxxxxxxxxxxx,xxxxxxxxxxxxxxxxxxxxxxxx
   ```
4. 放到本机 `~/Documents/aliyun_access/.config/AccessKey.csv`，并 `chmod 600`。
5. 在 `config.json` 里把 `accesskey_csv` 指向这个文件。

> 建议单独建一个 RAM 用户，只给 SWAS 权限；不要用主账号 AK，也不要把 CSV 提交到任何仓库。

### 7.2 config.json

复制 `config.example.json` 为 `config.json`，逐项填写：

| 字段 | 说明 | 示例 |
|---|---|---|
| `instance_id` | 轻量应用服务器实例 ID | `i-xxxxxxxxxxxxxxxx` |
| `region` | 地域 | `cn-hangzhou` |
| `accesskey_csv` | 上面 CSV 的路径 | `~/Documents/aliyun_access/.config/AccessKey.csv` |
| `account_json` | 游戏账号文件路径 | `~/Documents/travian-agent/.config/account.json` |
| `database` | 数据库名 | `travian` |
| `table_prefix` | TravianZ 表前缀 | `s0000` |
| `my_uid` | 你的游戏 user id | `7` |
| `account_name` | 显示名（态势图用） | `YourAccount` |
| `travian_base` | 游戏站点 URL | `https://travian.example.com` |
| `travian_host` | 域名（给 `--resolve` 用） | `travian.example.com` |
| `travian_resolve_ip` | 强制解析到的 IP | `127.0.0.1` |
| `agent_dir` | 服务器上的 agent 目录 | `/data/travian-agent` |
| `proxy` | 本机代理（没有就留空） | `http://127.0.0.1:3128` |
| `gold_reserve` | 金币保留底线（低于它不做付费加速） | `300` |
| `gold_alert` | 金币低于/等于该值时发邮件预警 | `100` |
| `gold_finish` | keeper 是否用金币立即完成建造 | `true` |
| `gold_finish_min_minutes` | 剩余时间至少多少分钟才值得花金币 | `10` |

**关于 `--resolve`**：游戏常常只监听服务器本机 443，或者没有公网 DNS/证书。`tv` 在服务器上执行：

```bash
curl -s -k --resolve travian.example.com:443:127.0.0.1 https://travian.example.com/dorf1.php
```

这样域名解析到本机，跳过公网 DNS；`-k` 忽略自签证书。

### 7.3 游戏账号

`.config/account.json`（600）：

```json
{
  "username": "你的游戏账号",
  "password": "你的游戏密码",
  "host": "travian.example.com",
  "uid": 7
}
```

- 只在 `tv login` 时读取，密码不会写到服务器；
- 服务器上只保存会话 cookie；
- 不要提交到 Git。

### 7.4 服务器端目录

默认约定（可在 `config.json` 改）：

```
/data/TravianZ                      游戏源码（bind 到容器 /var/www/html）
/data/travian-agent/                 agent 工作目录
├── config.json                      服务器端配置（600）
├── .config/account.json             游戏账号（600，keeper 用）
├── .config/mail.json                邮件配置（600）
├── cookies.txt                      PHPSESSID（600）
├── keeper.py                        值班脚本
├── keeper.log                       日志
└── keeper-state.json                告警去重状态
```

数据库连接默认：

```bash
docker exec travianz-db mariadb -utravianz -ptravianzpass -h127.0.0.1 travian
```

按你的 `docker-compose.yml` 改用户名/密码。

### 7.5 邮件通知

可选。keeper 用 163 SMTP 发告警和日报。`/data/travian-agent/.config/mail.json`（600）：

```json
{
  "host": "smtp.163.com",
  "port": 465,
  "user": "you@163.com",
  "authcode": "你的163授权码",
  "to": "you@163.com"
}
```

- `authcode` 是 163 邮箱的 **SMTP 授权码**，不是登录密码；
- 标题前缀：`[Travian][警报]` / `[Travian][日报]`；
- 同类告警 6 小时冷却，没有事件不发。

### 7.6 OpenCode Skill 配置

`travian-ops/SKILL.md` 是给 Agent 的“操作手册”。OpenCode 通过 `SKILL.md` 的 frontmatter 识别：

```yaml
---
name: travian-ops
description: 运营自建 TravianZ 账号：每日情报、建造/练兵、来袭、奇迹、出兵。用户问 Travian 局势时使用。
---
```

**安装方式 A：全局（推荐）**

```bash
mkdir -p ~/.config/opencode/skills
ln -sfn /绝对路径/travian-agent/travian-ops ~/.config/opencode/skills/travian-ops
```

**方式 B：项目级**

```bash
cd /你的项目
mkdir -p .opencode/skills
ln -sfn ../travian-agent/travian-ops .opencode/skills/travian-ops
```

**注意：**
- 目录名和 `name` 保持一致（`travian-ops`）；
- 新建会话或重启 OpenCode 后生效；
- Skill 里会引用 `STRATEGY.md`（战略手册）。把 `docs/STRATEGY.example.md` 复制成 `STRATEGY.md`，按自己的服改；
- 权限分级写在 Skill/STRATEGY 里：**L1 只读**、**L2 建造/练兵/金币加速**、**L3 出兵/大规模调兵/授权外的花金币必须先问主人**。

### 7.7 关联到 GitHub 仓库

如果仓库是新建的空仓库（**不要**勾选自动生成 README），在本地工程目录执行：

```bash
cd travian-agent
git init -b main
git add -A
git commit -m "init: travian-agent"
git remote add origin https://github.com/<你的用户名>/travianz-agent.git
git push -u origin main
```

认证方式二选一：

- **HTTPS + Token**：GitHub → Settings → Developer settings → Personal access tokens，生成 `repo` 权限 token；push 时用户名填 GitHub 用户名，密码填 token。macOS 可缓存：
  ```bash
  git config credential.helper osxkeychain
  ```
- **SSH**：把 `~/.ssh/id_ed25519.pub` 加到 GitHub → Settings → SSH keys，然后：
  ```bash
  git remote set-url origin git@github.com:<你的用户名>/travianz-agent.git
  ```

> 如果仓库已经有内容（比如自动生成了 README），先 `git pull --rebase origin main` 再 push。

---

## 8. 命令用法

所有“动作类”命令默认 **dry-run**，必须加 `--yes` 才真正下发。

### 只读情报

| 命令 | 作用 | 示例 |
|---|---|---|
| `tv brief` | 每日面板：村庄/资源/容量、建造、练兵、兵力、英雄、来袭、奇迹 | `./tv brief` |
| `tv villages` | 各村资源明细 | `./tv villages` |
| `tv queue` | 建造 + 练兵队列 | `./tv queue` |
| `tv army` | 各村驻军 | `./tv army` |
| `tv threats` | 指向我的在途行军 | `./tv threats` |
| `tv wonder` | 世界奇迹进度 | `./tv wonder` |
| `tv rank` | 玩家 / 联盟排名 | `./tv rank` |
| `tv target X Y` | 查坐标归属 | `./tv target 23 97` |
| `tv prod` | 60 秒实测产量 | `./tv prod` |
| `tv map` | Mermaid 态势图 | `./tv map` |
| `tv map --png` | 渲染成 PNG | `./tv map --png` |
| `tv doctor` | 只读体检 | `./tv doctor` |
| `tv nightlog` | 看 keeper 日志 | `./tv nightlog --lines 40` |

### 会话

```bash
./tv login       # 用 .config/account.json 登录，会话存服务器
./tv session     # 当前 wid / checker / mchecker
```

### 建造

```bash
# 自动补建造（资源田槽 + 建筑槽；Plus 时 3 槽）；默认排完就用金币立即完工
./tv autobuild            # dry-run
./tv autobuild --yes      # 下发并加速
./tv autobuild --yes --no-finish   # 只排建造，不用金币加速

# 单点升级：槽位 1-18 是资源田，19-40 是建筑
./tv build 19 --wref 24419 --yes

# 在空槽新建建筑（--type 见下表）
./tv build 19 --wref 24419 --type 27 --yes   # 27 = 宝物库
```

常用建筑 type：

| type | 建筑 | type | 建筑 |
|---|---|---|---|
| 5 | 锯木厂 | 19 | 兵营 |
| 6 | 砖窑 | 20 | 马厩 |
| 7 | 铸铁厂 | 21 | 工场 |
| 10 | 仓库 | 22 | 学院 |
| 11 | 粮仓 | 25 | 行宫 |
| 15 | 主建筑 | 26 | 宫殿 |
| 17 | 市场 | 27 | 宝物库 |
| 37 | 英雄宅 | 40 | 世界奇迹 |

### 练兵

```bash
./tv train --unit 5 --count 300           # 帝国骑士（3=帝国兵，5=帝国骑士，6=凯撒骑士）
./tv train --unit 6 --count 200 --yes
```

### 资源置换（NPC 商人）

市场 3 金币/次，村内 1:1 重排资源。`--yes` 前会显示目标值：

```bash
./tv swap                      # 木头优先（默认）
./tv swap --wref 24419 --yes   # 只处理一个村
./tv swap --wref 24419 --plan 23100,22000,20700,20000 --yes   # 指定四项目标库存
```

### 市场运资源（自己村之间）

```bash
./tv send --from 20402 --to 24419 --clay 16000 --iron 12000 --yes
./tv send --from 19023 --to 20402 --wood 50000 --trips 2 --yes
```

- 需要出发村有市场；商队容量 = 500 × `TRADER_CAPACITY` × 大市场加成；
- `--trips 2/3` 需要 Plus；商队要等回程才能再发；
- 不花金币，只受商队数量限制。

### 金币加速建造

游戏支持花金币立即完成**当前村庄**的所有建造/研究：普通订单 2 金币，含建筑大师订单 3 金币。`tv finish` 会把每个村的订单一次做完：

```bash
./tv finish                       # dry-run：列出各村剩余时间与预计花费
./tv finish --yes                 # 执行
./tv finish --wref 24419 --yes    # 只处理一个村
./tv finish --min-minutes 30 --keep 500 --yes   # 只加速剩余 ≥30 分钟的，保留 500 金币
```

- 默认只加速剩余 **≥10 分钟** 的订单（几秒钟的小升级不值得花 2 金币）；
- 默认保留 **300 金币** 底线（`config.json` 的 `gold_reserve`）；
- **奇迹村、行宫、宫殿、世界奇迹本身**游戏不允许金币完工，会自动跳过；
- `tv autobuild` 和 keeper 默认在排完建造后自动执行这一步。

> 实现细节：`finishAll()` 只结算「当前村」，所以必须先 `dorf1.php?newdid=<wref>` 切村，再请求 `build.php?id=<已有建筑槽>&buildingFinish=1`。

### 侦察 / 出兵 / 增援

```bash
# 侦察（t4 侦察骑兵）
./tv scout 23 97 --count 1 --wref 20402 --yes

# 攻击 / 掠夺（t5 帝国骑士 100）
./tv attack 23 97 --mode attack --units 5:100 --wref 20402 --yes
./tv attack 23 97 --mode raid   --units 5:100 --wref 20402 --yes

# 增援（c=2）：11 = 英雄，2 = 禁卫兵
./tv reinforce -3 -21 --units 11:1 2:1 --wref 20402 --yes

# 撤回我们驻在某个村的增援（含英雄）；配合英雄宅才能把英雄留在目标村
./tv recall --at 24419 --yes
./tv recall --at 24419 --from 20402 --yes
```

> 出兵是两步确认：`a2b.php` 第一步返回 `timestamp_checksum`，第二步带 `a=533374`。`tv attack` 已封装。

---

## 9. 夜间值班 keeper

`server/keeper.py` 在服务器上运行，不需要 Agent、不烧 token。

**部署：**

```bash
# 把 keeper.py 和 config.json 上传到 /data/travian-agent/
scp server/keeper.py root@你的服务器:/data/travian-agent/
scp config.json      root@你的服务器:/data/travian-agent/

# 服务器上
chmod 700 /data/travian-agent/keeper.py
chmod 600 /data/travian-agent/config.json
python3 -m py_compile /data/travian-agent/keeper.py
python3 /data/travian-agent/keeper.py     # 手动跑一轮
```

**cron（每小时 + flock 防重入）：**

```cron
0 * * * * flock -n /tmp/keeper.lock python3 /data/travian-agent/keeper.py >> /data/travian-agent/cron.log 2>&1
```

**每轮做什么：**

1. 保活/重登游戏会话；
2. `doctor` 体检（自动化是否停摆、脏数据）；
3. 补建造（每村最多 3 槽，资源不足跳过）；
4. **金币立即完工**（每村 2–3 金币，剩余 ≥10 分钟才做，保留 `gold_reserve`）；
5. 补练兵（按粮食库存算数量）；
6. NPC 置换（木头 <45% 仓库时才做，3 金币/村，单轮最多 4 村）；
7. 检测来袭，发 `[Travian][警报]`；
8. 写 `keeper.log`；每天 08:00 后第一轮发 `[Travian][日报]`（含高阶局势）。

**不做：** 攻击、大规模调兵、SQL 写游戏表。体检有硬故障时只告警、不建造。

---

## 10. 每日高阶局势图 / 自动化

### 10.1 每日局势图

`tv` 之外，Agent 可以生成一份“高阶局势图”：

- 纳塔族：11 座奇迹村等级、守军、首都守军、图纸归属、待结算攻击；
- 我们：村/人口/兵力/CP/图纸/宝物库/奇迹/防御兵/队列/金币；
- 对手：主要玩家的村/人口/兵力/奇迹/建造/最后登录；
- 趋势 vs 昨天 + 1–3 条战略判断。

模板：`docs/examples/局势图.example.md`。

### 10.2 定时任务

两种方式：

1. **OpenCode automation**（推荐，Agent 能思考）：
   - 每天 09:00 生成局势图；
   - 每 15 分钟检查某个目标（例如宝物库到 10 级后自动出兵）。
2. **服务器 cron**（纯脚本）：
   ```cron
   0 8 * * * python3 /data/travian-agent/keeper.py
   ```

---

## 11. 安全与合规

- **绝不 SQL 写游戏表**：`vdata`、`bdata`、`units`、`movement`、`training` 等只读；写操作只走游戏 HTTP 端点。
- **不提交敏感信息**：`.config/`、`config.json`、`cookies.txt`、AccessKey CSV、邮箱授权码全部在 `.gitignore`。
- **AccessKey 最小权限**：只给 SWAS `RunCommand`，不要给主账号 AK。
- **只用于你自己的服务器/账号**：不要拿这套工具去操作别人的服；遵守游戏规则和当地法律。
- **泄露处理**：如果 AccessKey/密码/授权码进过公开仓库，立即在阿里云/邮箱后台轮换，并检查 Git 历史。

---

## 12. 常见问题

**Q：`tv doctor` 报 FAIL？**
先看是不是自动化停摆：宿主机 cron 是否在跑 `Automation.php`；再查 `bdata.master=1` / `loopcon=1`、`movement.proc=0`、`units.hero=1` 但 `hero.dead=1`。有硬故障时不要继续建造。

**Q：建造返回 302，但队列没变？**
常见原因：资源不足、前置建筑不够、队列已满、`checker` 过期。先看 `build.php?id=<槽>` 是否出现“足够的资源”。

**Q：资源 60 秒不动？**
`vdata` 是“上次请求时结算”的快照，正常；重新拉页面或等下一次请求。

**Q：`--resolve` 是什么？**
把游戏域名强制解析到 `127.0.0.1`，避免公网 DNS/证书问题；`-k` 忽略自签证书。

**Q：表前缀不是 `s0000`？**
改 `config.json` 的 `table_prefix`，或在数据库里 `SHOW TABLES` 看实际前缀。

**Q：`tv map --png` 失败？**
需要 Node.js + `npx` + Google Chrome；它会调用 `npx -y @mermaid-js/mermaid-cli`。

**Q：keeper 日志在哪？**
`/data/travian-agent/keeper.log`；也可以 `./tv nightlog --lines 40`。

---

## 13. License

MIT。见 [LICENSE](LICENSE)。

---

> 免责声明：本项目仅用于**自建/私有 TravianZ 服务器**的自动化与学习。使用前请确认你拥有服务器和账号的完全控制权，并遵守游戏规则与当地法律。

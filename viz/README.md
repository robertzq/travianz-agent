# 世界态势图（v2）

只读的世界态势可视化：地图 + 时间轴回放 + 调动轨迹 + 兵力热力 + 战略摘要 + 作战沙盘。

线上地址：<https://www.rbthusky.cn/trstatus/v2/>（v1 仍在 <https://www.rbthusky.cn/trstatus/>）

## 目录

```
viz/
├── export/export_viz.py   # 服务器端导出器：读 s4343_* → data.js / history.json
├── web/index.html         # 前端页面
├── web/app.js             # 前端逻辑（地图 / 面板 / 时间轴）
├── web/style.css          # 样式
├── deploy.sh              # 一键推送到服务器（走 swas-run）
└── README.md
```

## 数据链路

```
MariaDB (s4343_*)
   │  docker exec travianz-db mariadb ...
   ▼
export_viz.py  ──►  /data/profile/trstatus/data.js      (window.DATA=…)
   │                /data/profile/trstatus/history.json (回放帧)
   │                /data/travian-agent/out/situation.json      (原始快照)
   └──────────────►  /data/travian-agent/out/viz_history.json   (历史存档)
                          │
                          ▼
                      浏览器 (v2/)
```

- 全程**只读**，不写任何游戏表。
- `data.js` 在 v1 的字段上做加法；v1 页面会忽略新增字段。
- 新增字段全部包在 `try/except` 里，失败只会少字段，不会打断主快照。
- 写文件用「临时文件 + `os.replace`」原子替换，避免读到半截数据。

## 字段契约

`data.js`（基础字段见 v1）新增：

| 字段 | 含义 |
|---|---|
| `trails[]` | 最近 8 小时已结算的进攻：`{t, from, to, n, toOwner}`，用于渐隐轨迹 |
| `movement[]` | 在途调动（v1 已有），用于流动虚线 |
| `threat.cells[]` | 兵力热力网格 `[cx, cy, 0..1]`；`cx/cy` 为 10 格网格坐标 |
| `threat.exposure[]` | 我方各村 25 格内兵力压力：`{vid,name,x,y,score,dir}` |
| `threat.mainDir` | 压力最大的方向（八向） |
| `power[]` | 各玩家真实兵力 `[uid, 本土+派出增援]` |
| `delta` | 24 小时变化：`troops{uid:[now,24h前]}`、`villages{uid:[now,前]}` |
| `trend[]` | 按天趋势 `[day, 我阵营, 其他玩家, 我人口]` |
| `summary` | 规则生成的战略摘要：`stance/ratio/ally/rival/threatDir/bottleneck/focus` |
| `ops` | 作战沙盘（读 `strike-plan.json`），含目标守军与每路到达时间 |

`history.json`：

```jsonc
{
  "base":  { "t": 1796870000, "v": [[vid, owner, pop, troops], ...] },  // 基线全量
  "frames":[ { "t": 1796870900, "c": [[vid, owner, pop, troops], ...] } ], // 增量帧
  "daily": [ [day, ally, rival, pop], ... ]
}
```

- 增量帧只记录变化的村，`base + frames` 可重建任意时刻。
- 超过 `MAX_FRAMES`（288 帧 = 15 分钟 × 3 天）时，把最老的一帧并进 `base`。
- 24 小时变化、7 天趋势都从这份历史里算。

## 视觉

- 地形用 8 倍离屏画布 + 平滑缩放，缩放时不糊。
- 地图 30fps 重绘：在途行军流动虚线、目标环脉冲、增援流线。
- 疆域用凸包虚线描边（v1 同款），放大后中心显示「成员 · N 村」。
- 势力军力沿用 v1 布局：联盟 vs 武安君的平衡条 + 本土/驻外分层条 + 完整 tag。

## 功能

1. **时间维度**：底部时间轴拖动 / 播放；村庄归属、人口、驻军按帧回放；24h 军力箭头；7 天趋势线。
2. **行动轨迹**：在途行军流动虚线；最近 8 小时已结算进攻按时间渐隐；运粮/增援在「调动」层。
3. **兵力热力**：10 格网格按兵力密度发红，叠加我方各村的「暴露度」排行。
4. **战略摘要**：局势、主要压力方向、当前瓶颈（仓储/资源）、今日重点（沙盘/奇迹/训练），全部规则生成。
5. **历史回放**：时间轴一拉即可看世界怎么变；数据从首次部署起累积。

## 部署

```bash
# 本机（macOS），需要 ~/Documents/aliyun_access/swas-run
SWAS=~/Documents/aliyun_access/swas-run ./viz/deploy.sh
```

`deploy.sh` 会：

1. 把 `export/export_viz.py` 推到 `/data/travian-agent/export_viz.py`（先备份）；
2. 把 `web/*` 推到 `/data/profile/trstatus/v2/`；
3. 在服务器上跑一次导出，生成 `data.js` / `history.json`。

服务器定时任务（cron）：

```cron
*/15 * * * * /usr/bin/flock -n /var/lock/travian-viz.lock /usr/bin/python3 /data/travian-agent/export_viz.py >> /data/travian-agent/export_viz.log 2>&1
```

> 15 分钟一帧：3 天 = 288 帧，`history.json` 约几百 KB。

## 已知限制

- **历史从部署时开始积累**，没有回填；24 小时变化、7 天趋势需要时间才有意义。
- `threat` 目前把「非攻击目标」（武安君 / Istanbul）也算进兵力热力，因为他们的驻军离我们很近；面板注明「含友军」。
- 地图世界是 201×201 正方形，横屏时左右会留白；留白处放了图例和统计。
- 娜塔族是静态驻军，不参与兵力热力（避免红成一片误导），单独用菱形显示。
- `ops` 来自 `strike-plan.json` + `ops-extra.json`；改计划不用改前端。

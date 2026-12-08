# 世界态势图（静态原型）

一个只读的 TravianZ 态势可视化页面：世界地图、势力军力、娜塔族威胁、世界奇迹进度。

## 本地预览

```bash
# 需要先有 viz/data.js（见下方「刷新数据」）
open viz/index.html
```

或者起一个本地静态服务（可选）：

```bash
python3 -m http.server 8080 -d viz
# 然后打开 http://127.0.0.1:8080
```

`index.html` 用本地 `<script>` 加载 `data.js`，所以直接双击 `index.html` 也能打开，不需要服务器。

## 刷新数据

1. 在服务器上导出只读快照：

```bash
python3 /data/travian-agent/export_viz.py
# 输出 /data/travian-agent/out/situation.json
```

2. 把 JSON 拉到本地（例如放到 `out/data.json`），再生成 `data.js`：

```bash
python3 viz/build_data.py out/data.json
```

`viz/data.js` 是快照数据，已加入 `.gitignore`，不提交。

## 数据口径

- **驻军**：村庄本土部队 + 村内增援（`units` + `enforcement.to`）。
- **军力**：本土部队 + 已派出增援（`units` + `enforcement.from`）。这样前压到前线的兵力不会被漏算。
- **娜塔族守军**：`units.u41..u50`（TravianZ 把娜塔族部队放在这一段）。
- **活跃度**：`ndata.topic LIKE 'Natars%'` 按天聚合；当前最后一次行动是 09-25，所以显示「休眠」。
- **图纸**：`artefacts.type = 11`；娜塔族持有 10 张，我方 1 张（待激活），zhazha 1 张，武安君 / Istanbul 各 1 张。
- **世界奇迹**：`bdata.type = 40`（当前尚未开工）；选址固定为 `19023 新都`。Lv1 资源需求是 66,700 木 / 69,050 泥 / 72,200 铁 / 13,200 粮。
- **防御储备**：本号所有村庄的 `u2 + u6`（禁卫 + 凯撒）合计，当前约 5,752。

## 视觉约定

| 颜色 | 含义 |
| --- | --- |
| 青色 `#4fd1c5` | 本号（社死的RBT） |
| 紫色 `#a78bfa` | zhazhalaile（托管） |
| 金色 `#f0b429` | lucky（托管） |
| 绿色 `#52d68a` | 鱼（盟友） |
| 粉色 `#f472b6` | 喵呀（盟友） |
| 红色菱形 `#e05a4e` | 娜塔族 |
| 金色虚线圈 | 图纸宝库（娜塔族持有的 type-11 图纸村） |
| 蓝色 `#5b8def` | 武安君（非攻击目标） |
| 灰蓝 `#8b9bb4` | Istanbul（非攻击目标） |

## 部署到服务器（未做，仅方案）

页面是纯静态的：`index.html` + `style.css` + `app.js` + `data.js`。浏览器端渲染，服务器不查游戏数据库，也不会像 PHP 页面那样每次请求都跑 `Automation.php`。

推荐做法：

```text
cron: 每小时 :05  python3 /data/travian-agent/export_viz.py
      → 生成 /data/travian-agent/viz/data.js（或 JSON）
nginx: location /viz/ { alias /data/travian-agent/viz/; }
```

页面只在打开时读一次 `data.js`，之后不轮询；刷新数据靠重新生成静态文件。这样对 CPU 最友好。

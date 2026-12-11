#!/usr/bin/env bash
# 世界态势图 v2 一键部署（本机 macOS → 阿里云轻量服务器）
#
#   SWAS=~/Documents/aliyun_access/swas-run ./viz/deploy.sh
#
# 做三件事：
#   1. 备份并替换 /data/travian-agent/export_viz.py
#   2. 推送前端到 /data/profile/trstatus/（nginx 直接服务该目录）
#   3. 跑一次导出，生成 data.js / history.json
set -euo pipefail

SWAS="${SWAS:-$HOME/Documents/aliyun_access/swas-run}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WEB="$ROOT/viz/web"
EXPORT="$ROOT/viz/export/export_viz.py"

[ -x "$SWAS" ] || { echo "找不到 $SWAS（用 SWAS=... 指定）"; exit 1; }
[ -f "$EXPORT" ] || { echo "缺少 $EXPORT"; exit 1; }

# base64 分块上传（云助手单条命令有长度上限）
push() {
  local src="$1" dst="$2" b i chunk
  b="$(base64 -i "$src" | tr -d '\n')"
  local tmp="/tmp/$(basename "$src").b64"
  "$SWAS" "rm -f $tmp" >/dev/null
  i=0
  while [ $i -lt ${#b} ]; do
    chunk="${b:$i:10000}"
    "$SWAS" "printf %s '$chunk' >> $tmp" >/dev/null
    i=$((i + 10000))
  done
  "$SWAS" "base64 -d $tmp > $dst"
  echo "  → $dst"
}

echo "[1/3] 导出器"
push "$EXPORT" "/tmp/export_viz.py.new"
"$SWAS" "python3 -m py_compile /tmp/export_viz.py.new && \
  cp /data/travian-agent/export_viz.py /data/travian-agent/export_viz.py.bak-\$(date +%m%d-%H%M) 2>/dev/null || true; \
  mv /tmp/export_viz.py.new /data/travian-agent/export_viz.py && \
  chmod 755 /data/travian-agent/export_viz.py"

echo "[2/3] 前端"
# index.html 引用的是带内容指纹的文件名（app-<hash>.js / style-<hash>.css），
# 这样改了前端就不用担心浏览器/nginx 缓存旧版本。这里按当前内容重新算指纹。
APPH="$(md5 -q "$WEB/app.js" | cut -c1-7)"
CSSH="$(md5 -q "$WEB/style.css" | cut -c1-7)"
sed -e "s/app-[0-9a-f]\{7\}\.js/app-$APPH.js/" \
    -e "s/style-[0-9a-f]\{7\}\.css/style-$CSSH.css/" \
    "$WEB/index.html" > /tmp/index.html.deploy
"$SWAS" "cd /data/profile/trstatus && for f in index.html app.js style.css; do cp \$f \$f.bak-\$(date +%m%d-%H%M) 2>/dev/null || true; done"
push /tmp/index.html.deploy "/data/profile/trstatus/index.html"
push "$WEB/app.js" "/data/profile/trstatus/app-$APPH.js"
push "$WEB/style.css" "/data/profile/trstatus/style-$CSSH.css"
push "$WEB/app.js" "/data/profile/trstatus/app.js"
push "$WEB/style.css" "/data/profile/trstatus/style.css"
echo "  指纹：app-$APPH.js / style-$CSSH.css"

echo "[3/3] 跑一次导出"
"$SWAS" "cd /data/travian-agent && python3 export_viz.py 2>&1 | tail -2 && \
  ls -l /data/profile/trstatus/data.js /data/profile/trstatus/history.json"

echo "完成：https://www.rbthusky.cn/trstatus/"

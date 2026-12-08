#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 export_viz.py 导出的 JSON 包装成浏览器可直接加载的 data.js。

用法:
    python3 viz/build_data.py [situation.json 路径]

默认读取 ../out/data.json（本地副本），写出 viz/data.js。
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
src = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "out" / "data.json"
dst = ROOT / "data.js"

raw = src.read_text(encoding="utf-8")
data = json.loads(raw)
dst.write_text(
    "window.DATA=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n",
    encoding="utf-8",
)
print("wrote %s (%.0f KB) from %s" % (dst, dst.stat().st_size / 1024, src))

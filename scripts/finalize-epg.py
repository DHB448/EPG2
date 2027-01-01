#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
管线最后一步：统一时间窗与校验，再生成所有最终产物。

1) 时间统一东八区；清理零时长、无主频道、超出窗口和重复节目；
2) 门禁：频道数 >= 100；不过关则退出 1，保留上次提交；
3) 生成 epg_cn.xml / epg_cn.xml.gz（回看优先：今天 + 过去 HISTORY_DAYS 天，不含未来）；
4) 生成 epg_lite.xml / epg_lite.xml.gz（只留 title，窗口与全量版一致）；
5) 根据最终真实文件生成 index.json（避免元数据与实际不符）。

历史由 keep-history.py 合并上次提交逐日累积，满 N+1 天后滚动删除最旧一天。

用法: finalize-epg.py epg/epg_cn.xml
"""
import copy
import datetime as dt
import gzip
import json
import os
import sys
import xml.etree.ElementTree as ET

TZ = dt.timezone(dt.timedelta(hours=8))
MIN_CHANNELS = 100
HISTORY_DAYS = 6          # 今天 + 往前 6 天 = 7 个日历日，不留未来


def now_cst():
    return dt.datetime.now(TZ).replace(tzinfo=None)


def parse(s):
    try:
        return dt.datetime.strptime((s or "")[:14], "%Y%m%d%H%M%S")
    except Exception:
        return None


def atomic_write(path, data):
    tmp = "%s.tmp.%d" % (path, os.getpid())
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def gzip_bytes(data):
    return gzip.compress(data, compresslevel=9, mtime=0)


def main(src):
    now = now_cst()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    lo = today - dt.timedelta(days=HISTORY_DAYS)
    hi = today + dt.timedelta(days=1)
    lite_lo = lo
    lite_hi = hi - dt.timedelta(seconds=1)

    tree = ET.parse(src)
    root = tree.getroot()
    chans = {}
    for c in root.findall("channel"):
        cid = c.get("id")
        if cid and cid not in chans:
            chans[cid] = c
        elif cid:
            root.remove(c)

    seen = set()
    removed = 0
    for p in list(root.findall("programme")):
        cid = p.get("channel")
        s, e = parse(p.get("start")), parse(p.get("stop"))
        key = (cid, s, e, (p.findtext("title") or "").strip())
        if (not s or not e or e <= s or cid not in chans
                or s < lo or s >= hi or key in seen):
            root.remove(p)
            removed += 1
            continue
        seen.add(key)

    nch, nprog = len(chans), len(root.findall("programme"))
    covered = {p.get("channel") for p in root.findall("programme")}
    empty = sorted(set(chans) - covered)
    print("规范化：%d 频道 / %d 条节目，清理 %d 条，无节目频道 %d 个（窗口 %s ~ %s）"
          % (nch, nprog, removed, len(empty),
             lo.strftime("%Y-%m-%d"), (hi - dt.timedelta(days=1)).strftime("%Y-%m-%d")))
    if empty:
        print("  无节目频道：" + "、".join(empty[:15]))
    if nch < MIN_CHANNELS:
        raise SystemExit("门禁失败：频道数 %d < %d，保留上次提交" % (nch, MIN_CHANNELS))
    if nprog < 1000:
        raise SystemExit("门禁失败：节目数仅 %d 条，保留上次提交" % nprog)

    ET.indent(tree, space="  ")
    full_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    atomic_write(src, full_bytes)
    atomic_write(src + ".gz", gzip_bytes(full_bytes))

    # 瘦身版：只留 display-name 与 title，窗口与全量版一致
    lite = ET.Element("tv", {"generator-info-name": "epg2-lite"})
    lite_progs = {}
    for p in root.findall("programme"):
        s, e = parse(p.get("start")), parse(p.get("stop"))
        if not s or not e or not (lite_lo <= s <= lite_hi):
            continue
        title = p.findtext("title") or ""
        el = ET.SubElement(lite, "programme", {
            "start": p.get("start"), "stop": p.get("stop"), "channel": p.get("channel")})
        ET.SubElement(el, "title", {"lang": "zh"}).text = title
        lite_progs.setdefault(p.get("channel"), 0)
        lite_progs[p.get("channel")] += 1

    lite_ch = 0
    for cid, c in chans.items():
        if cid not in lite_progs:
            continue
        el = ET.SubElement(lite, "channel", {"id": cid})
        for dn in c.findall("display-name"):
            ET.SubElement(el, "display-name", dict(dn.attrib)).text = dn.text
        lite_ch += 1

    ET.indent(lite, space="  ")
    lite_path = os.path.join(os.path.dirname(src), "epg_lite.xml")
    lite_bytes = ET.tostring(lite, encoding="utf-8", xml_declaration=True)
    atomic_write(lite_path, lite_bytes)
    atomic_write(lite_path + ".gz", gzip_bytes(lite_bytes))

    files = []
    for f in ["epg_cn.xml", "epg_cn.xml.gz", "epg_lite.xml", "epg_lite.xml.gz", "epg_51zmt.xml.gz"]:
        p = os.path.join(os.path.dirname(src), f)
        if not os.path.isfile(p):
            continue
        raw = gzip.open(p, "rb").read() if f.endswith(".gz") else open(p, "rb").read()
        try:
            ch = len(ET.fromstring(raw).findall("channel"))
        except Exception:
            raise SystemExit("产物校验失败：%s 不是合法 XML" % f)
        files.append({"name": f, "channels": ch, "size_bytes": os.path.getsize(p),
                      "programmes": len(ET.fromstring(raw).findall("programme"))})

    index = {
        "updated_at": now.strftime("%Y-%m-%d %H:%M:%S CST"),
        "channels": nch,
        "programmes": nprog,
        "window": {"from": lo.strftime("%Y%m%d%H%M%S"), "to": hi.strftime("%Y%m%d%H%M%S")},
        "files": files,
    }
    atomic_write(os.path.join(os.path.dirname(src), "index.json"),
                 (json.dumps(index, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    print("瘦身版：%d 频道 / %d 条；index.json 已按最终文件刷新" % (lite_ch, sum(lite_progs.values())))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("用法: finalize-epg.py epg/epg_cn.xml")
    sys.exit(main(sys.argv[1]))

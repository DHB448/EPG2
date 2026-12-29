#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
管线最后一步：统一时间窗与校验，再生成所有最终产物。

1) 时间统一东八区；清理零时长、无主频道、已过期、重复和过远节目；
2) 门禁：频道数 >= 100，且绝大多数频道都有未来节目；不过关则退出 1，保留上次提交；
3) 生成 epg_cn.xml / epg_cn.xml.gz（保留现在-6h ~ 后天+6h）；
4) 生成 epg_lite.xml / epg_lite.xml.gz（只留 title，现在-1h ~ 明天 23:59）；
5) 根据最终真实文件生成 index.json（避免元数据与实际不符）。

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
MAX_STALE_CHANNELS = 5
PAST_HOURS = 6
FULL_DAYS = 2
LITE_PAST_HOURS = 1
LITE_DAYS = 1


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
    lo = now - dt.timedelta(hours=PAST_HOURS)
    hi = today + dt.timedelta(days=FULL_DAYS, hours=6)
    lite_lo = now - dt.timedelta(hours=LITE_PAST_HOURS)
    lite_hi = today + dt.timedelta(days=LITE_DAYS + 1) - dt.timedelta(seconds=1)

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
                or e <= lo or s > hi or key in seen):
            root.remove(p)
            removed += 1
            continue
        seen.add(key)

    nch, nprog = len(chans), len(root.findall("programme"))
    future = {p.get("channel") for p in root.findall("programme")
              if parse(p.get("stop")) and parse(p.get("stop")) > now}
    stale = sorted(set(chans) - future)
    print("规范化：%d 频道 / %d 条节目，清理 %d 条，未来无节目 %d 个" % (nch, nprog, removed, len(stale)))
    if stale:
        print("  无未来节目：" + "、".join(stale[:15]))
    if nch < MIN_CHANNELS:
        raise SystemExit("门禁失败：频道数 %d < %d，保留上次提交" % (nch, MIN_CHANNELS))
    if len(stale) > MAX_STALE_CHANNELS:
        raise SystemExit("门禁失败：%d 个频道无未来节目（上限 %d），保留上次提交" % (len(stale), MAX_STALE_CHANNELS))

    ET.indent(tree, space="  ")
    full_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    atomic_write(src, full_bytes)
    atomic_write(src + ".gz", gzip_bytes(full_bytes))

    # 瘦身版：只留 display-name 与 title，收紧时间窗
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

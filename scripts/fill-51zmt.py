#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 51zmt 全量镜像补上游 e.xml 没有的付费/轮播频道（中国教育、风云足球等 19 个）。

平移锚点：若源已同时覆盖今天和明天则不平移；否则按最早一天平移到今天（不往过去搬）。
用法: fill-51zmt.py 目标.xml 源.xml|源.xml.gz
"""
import datetime as dt
import gzip
import os
import re
import sys

TZ = dt.timezone(dt.timedelta(hours=8))
ALIAS = {
    "中国教育-1": "中国教育1台", "中国教育-2": "中国教育2台", "中国教育-4": "中国教育4台",
    "哈哈炫动": "哈哈炫动", "风云足球": "风云足球", "高尔夫网球": "高尔夫网球",
    "央视台球": "央视台球", "兵器科技": "兵器科技", "世界地理": "世界地理",
    "老故事": "老故事", "第一剧场": "第一剧场", "风云音乐": "风云音乐",
    "汽摩": "汽摩", "怀旧剧场": "怀旧剧场", "女性时尚": "女性时尚",
    "文物宝库": "文物宝库", "武术世界": "武术世界", "环球奇观": "环球奇观",
    "国学频道": "国学",
}


def read_any(path):
    if path.endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8", errors="replace") as f:
            return f.read()
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def esc(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def strip_channel(text, cid):
    q = re.escape(cid)
    text = re.sub(r'\s*<channel id="%s">.*?</channel>' % q, "", text, flags=re.S)
    text = re.sub(r'\s*<programme\b[^>]*channel="%s".*?</programme>' % q, "", text, flags=re.S)
    return text


def calc_shift(rows, today):
    min_day = min(r[0] for r in rows).date()
    max_day = max(r[0] for r in rows).date()
    if min_day <= today and max_day >= today + dt.timedelta(days=1):
        return dt.timedelta(0)
    return dt.timedelta(days=max(0, (today - min_day).days))


def main(dst_xml, src_xml):
    target = read_any(dst_xml)
    source = read_any(src_xml)

    cover = {}
    for m in re.finditer(r'<programme\b([^>]*)>', target):
        a = m.group(1)
        c = re.search(r'channel="([^"]+)"', a)
        e = re.search(r'stop="(\d{14})', a)
        if c and e:
            cover[c.group(1)] = max(cover.get(c.group(1), ""), e.group(1))

    now = dt.datetime.now(TZ).replace(tzinfo=None)
    nowkey = now.strftime("%Y%m%d%H%M%S")
    today = now.date()

    src_id = {}
    for m in re.finditer(r'<channel id="([^"]+)">(.*?)</channel>', source, re.S):
        dn = re.search(r'<display-name[^>]*>([^<]*)</display-name>', m.group(2))
        if dn:
            src_id.setdefault(dn.group(1).strip(), m.group(1))

    progs_by = {}
    for m in re.finditer(r'<programme\b([^>]*)>(.*?)</programme>', source, re.S):
        a, inner = m.group(1), m.group(2)
        c = re.search(r'channel="([^"]+)"', a)
        s = re.search(r'start="(\d{14})', a)
        e = re.search(r'stop="(\d{14})', a)
        title = re.search(r'<title[^>]*>.*?</title>', inner, re.S)
        if not (c and s and e and title):
            continue
        try:
            progs_by.setdefault(c.group(1), []).append(
                (dt.datetime.strptime(s.group(1), "%Y%m%d%H%M%S"),
                 dt.datetime.strptime(e.group(1), "%Y%m%d%H%M%S"), title.group(0)))
        except ValueError:
            continue

    blocks, added, skipped = [], [], []
    for target_id, src_name in ALIAS.items():
        if cover.get(target_id, "") >= nowkey:
            skipped.append("%s(已有节目)" % target_id)
            continue
        sid = src_id.get(src_name)
        rows = progs_by.get(sid) if sid else None
        if not rows:
            skipped.append("%s(源里没有)" % target_id)
            continue
        shift = calc_shift(rows, today)
        kept = [(s + shift, e + shift, ti) for s, e, ti in rows if e + shift > now and e > s]
        if not kept:
            skipped.append("%s(无有效节目)" % target_id)
            continue
        target = strip_channel(target, target_id)
        dn = "\n".join('    <display-name lang="zh">%s</display-name>' % esc(n)
                       for n in dict.fromkeys([target_id, src_name]))
        blocks.append('  <channel id="%s">\n%s\n  </channel>' % (target_id, dn))
        for s, e, title in sorted(kept):
            blocks.append('  <programme start="%s +0800" stop="%s +0800" channel="%s">\n    %s\n  </programme>'
                          % (s.strftime("%Y%m%d%H%M%S"), e.strftime("%Y%m%d%H%M%S"), target_id, title))
        added.append("%s(%d条)" % (target_id, len(kept)))

    if not blocks:
        print("没有需要补的频道")
        return 0

    idx = target.rfind("</tv>")
    if idx < 0:
        print("目标文件缺少 </tv>，未修改")
        return 1
    out = target[:idx] + "\n".join(blocks) + "\n" + target[idx:]
    tmp = "%s.tmp.%d" % (dst_xml, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(out)
    os.replace(tmp, dst_xml)
    print("从 51zmt 补入 %d 个频道：%s" % (len(added), "、".join(added)))
    if skipped:
        print("  跳过 %d 个：" % len(skipped) + "、".join(skipped[:8]))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("用法: fill-51zmt.py 目标.xml 源.xml(.gz)")
    sys.exit(main(sys.argv[1], sys.argv[2]))

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 epg.catvod.com 的公开节目单补百视通增值台、湖北/武汉地面台、港台/广东频道。

无 UA 时上游返回 403，需带浏览器 UA 与 Referer。
平移锚点：若源已同时覆盖今天和明天则不平移；否则按最早一天平移到今天（不往过去搬）。
老张 diyp 对湖北/武汉地面台常返回「暂未提供节目预告信息」占位，
这里用 catvod 的真实排期兜底；历史部分由 keep-history.py 从上次的 EPG 累积恢复。
用法: fill-catvod.py 目标.xml [源.xml]
"""
import datetime as dt
import gzip
import os
import re
import sys
import urllib.request

TZ = dt.timezone(dt.timedelta(hours=8))
URL = "https://epg.catvod.com/epg.xml"
UA = ("Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36")
NAMES = [
    "超级体育", "精品体育", "黑莓电影", "黑莓动画",
    "爱情喜剧", "超级电视剧", "超级电影", "超级综艺", "潮妈辣婆",
    "动作电影", "金牌综艺", "惊悚悬疑", "精品大剧", "精品综合",
    "军事评论", "农业致富", "热播精选", "武搏世界", "炫舞未来",
    "怡伴健康", "中国功夫", "家有购物", "烽烟剧场", "至臻视界4K",
    "广东影视",
    # 湖北/武汉地面台：老张 diyp 返回占位时的真实排期兜底
    "湖北综合", "湖北经视", "湖北垄上", "湖北影视", "湖北教育",
    "武汉新闻综合", "武汉电视剧", "武汉教育", "武汉文体",
    # 港台/广东频道：主源与 51zmt 均未收录，catvod 有真实排期
    "翡翠台", "明珠台", "澳视澳门",
    "凤凰中文", "凤凰资讯", "凤凰香港",
    "大湾区卫视", "广东体育", "劲爆体育",
]

# 目标频道名 -> catvod 里的 display-name（不同名才需要）
ALIAS = {
    "武汉文体": "武汉都市文体",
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


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": "https://epg.catvod.com/"})
    with urllib.request.urlopen(req, timeout=90) as r:
        raw = r.read()
    return gzip.decompress(raw).decode("utf-8", "replace") if raw[:2] == b"\x1f\x8b" else raw.decode("utf-8", "replace")


def calc_shift(rows, today):
    min_day = min(r[0] for r in rows).date()
    max_day = max(r[0] for r in rows).date()
    if min_day <= today and max_day >= today + dt.timedelta(days=1):
        return dt.timedelta(0)
    return dt.timedelta(days=max(0, (today - min_day).days))


def main(dst_xml, src_xml=None):
    target = read_any(dst_xml)
    try:
        source = read_any(src_xml) if src_xml else fetch(URL)
    except Exception as e:
        print("catvod 源获取失败（跳过）：%s" % e)
        return 0

    cover = {}
    for m in re.finditer(r'<programme\b([^>]*)>', target):
        a = m.group(1)
        c = re.search(r'channel="([^"]+)"', a)
        e = re.search(r'stop="(\d{14})', a)
        if c and e:
            cover[c.group(1)] = max(cover.get(c.group(1), ""), e.group(1))

    now = dt.datetime.now(TZ).replace(tzinfo=None)
    today = now.date()
    nowkey = (now + dt.timedelta(hours=24)).strftime("%Y%m%d050000")

    src_id = {}
    for m in re.finditer(r'<channel id="([^"]+)">(.*?)</channel>', source, re.S):
        for dn in re.findall(r'<display-name[^>]*>([^<]*)</display-name>', m.group(2)):
            src_id.setdefault(dn.strip(), m.group(1))

    progs_by = {}
    for m in re.finditer(r'<programme\b([^>]*)>(.*?)</programme>', source, re.S):
        a, inner = m.group(1), m.group(2)
        c = re.search(r'channel="([^"]+)"', a)
        s = re.search(r'start="(\d{14})', a)
        e = re.search(r'stop="(\d{14})', a)
        title = re.search(r'<title[^>]*>(.*?)</title>', inner, re.S)
        if not (c and s and e and title):
            continue
        try:
            progs_by.setdefault(c.group(1), []).append(
                (dt.datetime.strptime(s.group(1), "%Y%m%d%H%M%S"),
                 dt.datetime.strptime(e.group(1), "%Y%m%d%H%M%S"), title.group(1).strip()))
        except ValueError:
            continue

    blocks, added, skipped = [], [], []
    for name in NAMES:
        if cover.get(name, "") >= nowkey:
            skipped.append("%s(已有)" % name)
            continue
        sid = src_id.get(ALIAS.get(name, name))
        rows = progs_by.get(sid) if sid else None
        if not rows:
            skipped.append("%s(源里没有)" % name)
            continue
        shift = calc_shift(rows, today)
        kept = [(s + shift, e + shift, ti) for s, e, ti in rows if e + shift > now and e > s]
        if not kept:
            skipped.append("%s(无有效)" % name)
            continue
        target = strip_channel(target, name)
        blocks.append('  <channel id="%s">\n    <display-name lang="zh">%s</display-name>\n  </channel>'
                      % (name, esc(name)))
        for s, e, ti in sorted(kept):
            blocks.append('  <programme start="%s +0800" stop="%s +0800" channel="%s">\n'
                          '    <title lang="zh">%s</title>\n  </programme>'
                          % (s.strftime("%Y%m%d%H%M%S"), e.strftime("%Y%m%d%H%M%S"), name, esc(ti)))
        added.append("%s(%d条)" % (name, len(kept)))

    if not blocks:
        print("没有需要补的频道（跳过：%s）" % "、".join(skipped[:6]))
        return 0

    idx = target.rfind("</tv>")
    if idx < 0:
        print("目标文件缺少 </tv>，未修改")
        return 1
    tmp = "%s.tmp.%d" % (dst_xml, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(target[:idx] + "\n".join(blocks) + "\n" + target[idx:])
    os.replace(tmp, dst_xml)
    print("从 catvod 补入 %d 个频道：%s" % (len(added), "、".join(added)))
    if skipped:
        print("  跳过 %d 个：%s" % (len(skipped), "、".join(skipped)))
    return 0


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        raise SystemExit("用法: fill-catvod.py 目标.xml [源.xml(.gz)]")
    sys.exit(main(sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else None))

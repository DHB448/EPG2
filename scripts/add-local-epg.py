#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""向老张 EPG diyp 单台接口补省级/城市地面频道、CHC 家庭影院等。

统一东八区；单台失败保留原状；原子写；不生成已过期的节目。
用法: add-local-epg.py 输入.xml 输出.xml
可选: EPG_DAYS=2  LOCAL_EPG_MAP="A:B,C:D"  LOCAL_EPG_SLEEP=2.5
"""
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

TZ = dt.timezone(dt.timedelta(hours=8))
API = "http://epg.51zmt.top:8000/api/diyp/"

DEFAULT_MAP = [
    ("湖北综合", "湖北综合"),
    ("湖北经视", "湖北经济"),
    ("湖北垄上", "湖北垄上"),
    ("湖北影视", "湖北影视"),
    ("湖北教育", "湖北教育"),
    ("武汉新闻综合", "武汉新闻"),
    ("武汉科技生活", "武汉科技"),
    ("武汉电视剧", "武汉电视剧"),
    ("武汉教育", "武汉教育"),
    ("CHC家庭影院", "CHC家庭电影"),
    ("CCTV4中文国际欧洲", "CCTV4EUO"),
    ("CCTV4中文国际美洲", "CCTV4AME"),
    ("生活时尚", "生活时尚"),
    ("嘉佳卡通", "嘉佳卡通"),
    ("广东珠江", "珠江频道"),
    ("大湾区卫视", "大湾区卫视"),
    ("上海东方影视", "东方影视"),
    ("上海第一财经", "第一财经"),
    ("CCTV发现之旅", "发现之旅"),
    ("CCTV中学生", "中学生"),
    ("上海五星体育", "五星体育频道"),
    ("广东影视", "广东影视"),
]

PLACEHOLDER = "暂未提供"
MIN_REAL = 5


def load_map():
    env = os.environ.get("LOCAL_EPG_MAP", "").strip()
    if not env:
        return DEFAULT_MAP
    out = []
    for item in env.split(","):
        cid, _, name = item.partition(":")
        if cid.strip() and name.strip():
            out.append((cid.strip(), name.strip()))
    return out or DEFAULT_MAP


def clean_title(t):
    t = re.sub(r"\s*--.*$", "", t or "").strip()
    t = re.sub(r"<[^>]*>", "", t).strip()
    t = t.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    t = re.sub(r"<[^>]*>", "", t).strip()
    t = re.sub(r"\s{2,}", " ", t)
    return t or "节目"


def fetch(name, date):
    q = urllib.parse.urlencode({"ch": name, "date": date})
    req = urllib.request.Request(API + "?" + q, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read().decode("utf-8", "replace")
    except Exception as e:
        print("  取 %s %s 失败：%r" % (name, date, e))
        return ""


def fetch_day(name, date, sleep, tries=2):
    for i in range(tries):
        body = fetch(name, date)
        if body.strip():
            try:
                data = json.loads(body).get("epg_data") or []
            except Exception:
                data = []
            if data:
                return data
        if i + 1 < tries:
            time.sleep(max(sleep, 1) * 3)
    return []


def to_rows(data):
    out = []
    for it in data:
        try:
            sh, sm = int(it["start"][:2]), int(it["start"][3:5])
            eh, em = int(it["end"][:2]), int(it["end"][3:5])
        except Exception:
            continue
        dur = (eh * 60 + em) - (sh * 60 + sm)
        if dur <= 0:
            dur += 24 * 60
        out.append((sh, sm, dur, clean_title(it.get("title"))))
    return out


def esc(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def strip_channel(text, cid):
    q = re.escape(cid)
    text = re.sub(r'\s*<channel id="%s">.*?</channel>' % q, "", text, flags=re.S)
    text = re.sub(r'\s*<programme\b[^>]*channel="%s".*?</programme>' % q, "", text, flags=re.S)
    return text


def main(src, dst):
    days = int(os.environ.get("EPG_DAYS", "2"))
    sleep = float(os.environ.get("LOCAL_EPG_SLEEP", "2.5"))
    now = dt.datetime.now(TZ).replace(tzinfo=None)
    today = now.date()
    dates = [today + dt.timedelta(days=i) for i in range(days)]

    with open(src, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()
    if "</tv>" not in text:
        print("输入文件缺少 </tv>，未做任何修改")
        return 1

    added, kept, replicated, blocks = [], [], [], []
    for cid, name in load_map():
        got = {}
        for d in dates:
            rows = to_rows(fetch_day(name, d.strftime("%Y%m%d"), sleep))
            time.sleep(sleep)
            if rows:
                got[d] = rows
        if not got:
            kept.append("%s(取不到)" % cid)
            continue
        base_day = min(got)
        base = got[base_day]
        if len([r for r in base if PLACEHOLDER not in r[3]]) < MIN_REAL:
            kept.append("%s(无数据)" % cid)
            continue

        progs = []
        for d in dates:
            rows = got.get(d)
            if rows is None:
                rows = base
                replicated.append("%s+%s" % (cid, (d - base_day).days))
            for sh, sm, dur, title in rows:
                s = dt.datetime.combine(d, dt.time(sh, sm))
                e = s + dt.timedelta(minutes=dur)
                if e <= now:
                    continue
                progs.append((s, e, title))
        if not progs:
            kept.append("%s(无有效节目)" % cid)
            continue

        text = strip_channel(text, cid)
        dn = "\n".join('    <display-name lang="zh">%s</display-name>' % esc(n)
                       for n in dict.fromkeys([cid, name]))
        blocks.append('  <channel id="%s">\n%s\n  </channel>' % (cid, dn))
        for s, e, title in sorted(progs):
            blocks.append(
                '  <programme start="%s +0800" stop="%s +0800" channel="%s">\n'
                '    <title lang="zh">%s</title>\n  </programme>'
                % (s.strftime("%Y%m%d%H%M%S"), e.strftime("%Y%m%d%H%M%S"), cid, esc(title)))
        added.append("%s(%d条)" % (cid, len(progs)))

    if not blocks:
        print("没有取到任何地面频道节目单，文件未改动")
        return 0

    idx = text.rfind("</tv>")
    out = text[:idx] + "\n".join(blocks) + "\n" + text[idx:]
    tmp = "%s.tmp.%d" % (dst, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(out)
    os.replace(tmp, dst)

    print("补充地面/单台频道 %d 个：%s" % (len(added), "、".join(added)))
    if replicated:
        print("  按日历顺延：%d 个台·天" % len(replicated))
    if kept:
        print("  未补（保留原状）：" + "、".join(kept))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("用法: add-local-epg.py 输入.xml 输出.xml")
    sys.exit(main(sys.argv[1], sys.argv[2]))

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
让每个频道的节目单覆盖「现在 → 明天」，两件事：

A. 顺延：整个台的数据已经过期，整体平移到今天/明天（最多 MAX_SHIFT_DAYS 天）；
B. 续一天：数据只排到今天或明天凌晨，复制最后一天的时间表补齐到明天 06:00。

所有时间统一按东八区计算；输出固定写 +0800，不受 Runner 本地时区影响。
被平移的旧排期可能与实际播出有出入，故顺延天数设上限并由 finalize-epg.py 做门禁。

用法: roll-forward.py in.xml out.xml
"""
import copy
import datetime as dt
import sys
import xml.etree.ElementTree as ET

TZ = dt.timezone(dt.timedelta(hours=8))
MAX_SHIFT_DAYS = 3


def now_cst():
    return dt.datetime.now(TZ).replace(tzinfo=None)


def parse(s):
    try:
        return dt.datetime.strptime((s or "")[:14], "%Y%m%d%H%M%S")
    except Exception:
        return None


def fmt(d):
    return d.strftime("%Y%m%d%H%M%S") + " +0800"


def main(src, dst):
    tree = ET.parse(src)
    root = tree.getroot()
    now = now_cst()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    need = today + dt.timedelta(days=1, hours=6)

    per = {}
    for p in root.findall("programme"):
        per.setdefault(p.get("channel"), []).append(p)

    shifted, extended = [], []
    for cid, progs in per.items():
        rows = [(parse(p.get("start")), parse(p.get("stop")), p) for p in progs]
        rows = [r for r in rows if r[0] and r[1] and r[1] > r[0]]
        if not rows:
            continue
        last_start = max(r[0] for r in rows)
        last_stop = max(r[1] for r in rows)

        # A. 仅当整个台的节目都已结束超过 2 小时才整体平移，避免误伤今天仍有排期的台
        if last_stop < now - dt.timedelta(hours=2):
            delta_days = min((today.date() - last_start.date()).days + 1, MAX_SHIFT_DAYS)
            delta = dt.timedelta(days=delta_days)
            for s, e, p in rows:
                ns, ne = s + delta, e + delta
                if ne <= now - dt.timedelta(hours=6):
                    root.remove(p)
                    continue
                p.set("start", fmt(ns))
                p.set("stop", fmt(ne))
            shifted.append("%s(+%d天,%d条)" % (cid, delta_days, len(rows)))
            rows = [(parse(p.get("start")), parse(p.get("stop")), p) for p in progs]
            rows = [r for r in rows if r[0] and r[1] and r[1] > r[0]]
            if not rows:
                continue
            last_start = max(r[0] for r in rows)
            last_stop = max(r[1] for r in rows)

        # B. 续一天：按最后一天的时间表补齐，最多补到后天 06:00，且跳过已存在的相同开播时间
        guard = 0
        while last_stop < need and guard < 2:
            guard += 1
            day = last_start.date()
            same_day = [r for r in rows if r[0].date() == day]
            if not same_day:
                break
            exist = {(r[0], r[1]) for r in rows}
            added = 0
            for s, e, p in same_day:
                ns, ne = s + dt.timedelta(days=1), e + dt.timedelta(days=1)
                if ne <= now or (ns, ne) in exist:
                    continue
                q = copy.deepcopy(p)
                q.set("start", fmt(ns))
                q.set("stop", fmt(ne))
                root.append(q)
                exist.add((ns, ne))
                added += 1
            if not added:
                break
            extended.append("%s(+%d条)" % (cid, added))
            rows = [(parse(pr.get("start")), parse(pr.get("stop")), pr) for pr in progs]
            rows = [r for r in rows if r[0] and r[1] and r[1] > r[0]]
            last_start = max(r[0] for r in rows)
            last_stop = max(r[1] for r in rows)

    tree.write(dst, encoding="utf-8", xml_declaration=True)
    print("顺延 %d 个：%s" % (len(shifted), "、".join(shifted) or "无"))
    print("续一天 %d 次：%s" % (len(extended), "、".join(extended) or "无"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))

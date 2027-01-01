#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
保留「今天 + 往前 HISTORY_DAYS 天」的真实排期，删掉所有未来节目；
可选传入上一次的 EPG 文件，把其中的历史节目并入本次结果，实现逐日累积、
满 N+1 天后自动滚动删掉最旧的一天。

为什么需要合并：主源 e.xml 自带约 6 天历史，但老张 diyp / 51zmt / catvod
补录的频道每次只给当天排期，每天覆盖会让这些频道永远只有一天。
把上次文件里落在历史窗口内的节目并进来，它们就能逐日攒够 7 天。

合并规则：
- 旧文件只补「今天之前」的历史，今天及未来完全以本次新数据为准；
- 按 (channel, start) 去重，新文件优先；
- 窗口固定为 [今天-HISTORY_DAYS, 明天 00:00)，超出自动丢弃最旧日期。

用法: keep-history.py 输入.xml 输出.xml [上一次的.xml]
可选环境变量：
  HISTORY_DAYS=6   往前保留几天（不含今天）
"""
import datetime as dt
import os
import re
import sys


def parse_channels(text):
    out = {}
    for m in re.finditer(r'<channel id="([^"]+)">.*?</channel>', text, re.S):
        out[m.group(1)] = m.group(0)
    return out


def parse_programmes(text, lo_s, hi_s):
    out = {}
    for m in re.finditer(r"<programme\b[^>]*>.*?</programme>", text, re.S):
        block = m.group(0)
        sm = re.search(r'start="(\d{14})', block)
        cm = re.search(r'channel="([^"]+)"', block)
        if not (sm and cm and lo_s <= sm.group(1) < hi_s):
            continue
        out[(cm.group(1), sm.group(1))] = block
    return out


def main(src, dst, prev=None):
    days_back = int(os.environ.get("HISTORY_DAYS", "6"))
    with open(src, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()

    tz = dt.timezone(dt.timedelta(hours=8))
    today = dt.datetime.now(tz).date()
    lo = dt.datetime.combine(today - dt.timedelta(days=days_back), dt.time.min)
    hi = dt.datetime.combine(today + dt.timedelta(days=1), dt.time.min)
    lo_s, hi_s = lo.strftime("%Y%m%d%H%M%S"), hi.strftime("%Y%m%d%H%M%S")
    today_s = today.strftime("%Y%m%d000000")

    chans = parse_channels(text)
    progs = parse_programmes(text, lo_s, hi_s)
    old_count = 0
    if prev and os.path.isfile(prev):
        with open(prev, "r", encoding="utf-8", errors="replace") as f:
            prev_text = f.read()
        for cid, block in parse_channels(prev_text).items():
            chans.setdefault(cid, block)
        # 只沿用上次文件里「今天之前」的历史，今天以新数据为准，避免排期变更产生重叠
        for key, block in parse_programmes(prev_text, lo_s, today_s).items():
            if key not in progs:
                progs[key] = block
                old_count += 1

    order = {cid: i for i, cid in enumerate(chans)}
    used = {cid for cid, _ in progs}
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<tv generator-info-name="hb-mobile-history">']
    out += [chans[cid] for cid in chans if cid in used]
    for (cid, _), block in sorted(
            progs.items(), key=lambda kv: (order.get(kv[0][0], 999999), kv[0][1])):
        out.append(block)
    out.append("</tv>")
    body = "\n".join(out) + "\n"
    tmp = dst + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(body)
    os.replace(tmp, dst)
    print("历史窗口 %s ~ %s（%d 天）：%d 频道 / %d 条（沿用上次历史 %d 条） / %.0f KB"
          % (lo.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d"), days_back + 1,
             len(used), len(progs), old_count, len(body.encode()) / 1024))
    return 0


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        raise SystemExit("用法: keep-history.py 输入.xml 输出.xml [上一次的.xml]")
    sys.exit(main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) == 4 else None))

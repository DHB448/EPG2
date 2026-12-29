#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
按频道白名单裁剪 XMLTV，并把频道 id 统一成清单里的 tvg-id。

精确 id -> 归一化相等 -> display-name 双向包含（取最长匹配）三级匹配，
命中后把 channel id 与 programme 的 channel 引用都改成清单里的名字。

用法: slim-epg.py 输入.xml 白名单.txt 输出.xml
"""
import html
import re
import sys


def norm(s: str) -> str:
    s = html.unescape(s or "")
    s = re.sub(r"[\s\-‐−–—_·（）()「」\[\]]", "", s)
    return s.upper()


def load_whitelist(path: str):
    ids = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and line not in ids:
                ids.append(line)
    return ids


def main(src: str, wl: str, dst: str) -> None:
    want = load_whitelist(wl)
    if not want:
        raise SystemExit("白名单为空")

    with open(src, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()

    src_ch = []
    for m in re.finditer(r'<channel id="([^"]+)">(.*?)</channel>', text, re.S):
        cid, body = m.group(1), m.group(2)
        dm = re.search(r"<display-name[^>]*>(.*?)</display-name>", body, re.S)
        dn = dm.group(1).strip() if dm else ""
        src_ch.append((cid, norm(cid), dn, norm(dn)))

    used_src = set()
    name_map = {}
    unmatched = []

    id_set = {c[0] for c in src_ch}
    for w in want:
        if w in id_set:
            name_map[w] = w
            used_src.add(w)

    for w in want:
        if w in name_map:
            continue
        nw = norm(w)
        hit = next((c for c in src_ch if c[1] == nw and c[0] not in used_src), None)
        if not hit:
            cands = [c for c in src_ch
                     if c[0] not in used_src
                     and nw and (nw in c[3] or c[3] in nw)]
            if cands:
                hit = max(cands, key=lambda c: len(c[3]))
        if hit:
            name_map[w] = hit[0]
            used_src.add(hit[0])
        else:
            unmatched.append(w)

    if len(name_map) < 30:
        raise SystemExit("白名单命中过少（%d），放弃裁剪" % len(name_map))

    src2name = {v: k for k, v in name_map.items()}
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<tv generator-info-name="epg2-slim">']

    seen = set()
    for m in re.finditer(r'<channel id="([^"]+)">.*?</channel>', text, re.S):
        cid = m.group(1)
        new = src2name.get(cid)
        if not new or new in seen:
            continue
        seen.add(new)
        block = m.group(0).replace(f'id="{cid}"', f'id="{html.escape(new, quote=True)}"', 1)
        if f">{html.escape(new)}</display-name>" not in block:
            block = block.replace("</channel>",
                                  '    <display-name lang="zh">%s</display-name>\n  </channel>' % html.escape(new),
                                  1)
        out.append(block)

    n = 0
    for m in re.finditer(r'<programme\b[^>]*channel="([^"]+)"[^>]*>.*?</programme>', text, re.S):
        new = src2name.get(m.group(1))
        if not new:
            continue
        block = re.sub(r'channel="[^"]+"', 'channel="%s"' % html.escape(new, quote=True), m.group(0), count=1)
        out.append(block)
        n += 1

    out.append("</tv>")
    with open(dst, "w", encoding="utf-8") as f:
        f.write("\n".join(out))

    print("清单 %d，命中 %d，节目 %d 条，未命中 %d" % (len(want), len(name_map), n, len(unmatched)))
    if unmatched:
        print("  未命中：" + "、".join(unmatched[:25]) + ("..." if len(unmatched) > 25 else ""))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("用法: slim-epg.py 输入.xml 白名单.txt 输出.xml")
    main(sys.argv[1], sys.argv[2], sys.argv[3])

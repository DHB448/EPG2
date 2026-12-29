#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把同播的 4K 频道补进已裁剪的 XMLTV（复制对应高清台的频道与节目）。

用法: add-4k.py 输入.xml 输出.xml
可选: ADD4K_MAP="湖南卫视:湖南卫视4K,浙江卫视:浙江卫视4K" 覆盖默认映射
"""
import os
import re
import sys

DEFAULT_MAP = [
    ("CCTV4K", "CCTV-4K"),
    ("CCTV-4K", "CCTV4K"),
    ("湖南卫视", "湖南卫视4K"),
    ("浙江卫视", "浙江卫视4K"),
    ("江苏卫视", "江苏卫视4K"),
    ("东方卫视", "东方卫视4K"),
    ("北京卫视", "北京卫视4k"),
    ("广东卫视", "广东卫视4K"),
    ("深圳卫视", "深圳卫视4K"),
    ("山东卫视", "山东卫视4K"),
    ("四川卫视", "四川卫视4K"),
]

ALIASES = {
    "CCTV-4K": ["CCTV4K", "CCTV4k", "CCTV4K超高清"],
    "CCTV4K": ["CCTV-4K", "CCTV4k", "CCTV4K超高清"],
    "北京卫视4k": ["北京卫视4K"],
}


def load_map():
    env = os.environ.get("ADD4K_MAP", "").strip()
    if not env:
        return DEFAULT_MAP
    out = []
    for item in env.split(","):
        hd, _, k4 = item.partition(":")
        if hd.strip() and k4.strip():
            out.append((hd.strip(), k4.strip()))
    return out or DEFAULT_MAP


def main(src, dst):
    with open(src, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()

    chans, progs = {}, {}
    for m in re.finditer(r'<channel id="([^"]+)">(.*?)</channel>', text, re.S):
        chans.setdefault(m.group(1), m.group(0))
    for m in re.finditer(r"<programme\b[^>]*channel=\"([^\"]+)\"[^>]*>.*?</programme>", text, re.S):
        progs.setdefault(m.group(1), []).append(m.group(0))

    added, skipped, blocks = [], [], []
    for hd, k4 in load_map():
        if k4 in chans:
            skipped.append("%s(已有)" % k4)
            continue
        src_block = chans.get(hd)
        if not src_block:
            skipped.append("%s(缺%s)" % (k4, hd))
            continue
        names = [k4] + ALIASES.get(k4, [])
        names.append(k4.replace("4K", "4k") if "4K" in k4 else k4.replace("4k", "4K"))
        dn = "\n".join('    <display-name lang="zh">%s</display-name>' % n
                       for n in dict.fromkeys(names))
        blocks.append('  <channel id="%s">\n%s\n  </channel>' % (k4, dn))
        for p in progs.get(hd, []):
            blocks.append(re.sub(r'channel="[^"]+"', 'channel="%s"' % k4, p, count=1))
        added.append(k4)
        chans[k4] = ""

    if not blocks:
        print("没有需要追加的 4K 频道：" + ("、".join(skipped) if skipped else "-"))
        return 0

    idx = text.rfind("</tv>")
    if idx < 0:
        print("输入文件缺少 </tv>，未做任何修改")
        return 1
    out = text[:idx] + "\n".join(blocks) + "\n" + text[idx:]
    tmp = "%s.tmp.%d" % (dst, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(out)
    os.replace(tmp, dst)
    print("追加 4K 频道 %d 个、节目 %d 条：%s" % (len(added), len(blocks) - len(added), "、".join(added)))
    if skipped:
        print("  跳过：" + "、".join(skipped))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("用法: add-4k.py 输入.xml 输出.xml")
    sys.exit(main(sys.argv[1], sys.argv[2]))

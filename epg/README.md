# EPG2 — 每日自动更新节目单

每天北京时间 **05:00**（`cron: 0 21 * * *` UTC）自动在 GitHub Actions 上运行一次，拉取公开 XMLTV 源并按直播源频道名补齐、裁剪，产出可直接填进 **酷9 / 影视仓** 的节目单。仓库公开，无需 Token 即可匿名读取。

节目单按**回看优先**生成：只保留「今天 + 过去 6 天」共 7 个日历日的真实排期，**不含未来节目**。每次运行会把上次提交里「今天之前」的历史并入本次数据并按「频道 + 开播时间」去重，因此补录的地面/付费频道也能逐日累积到 7 天，超过 7 天自动滚动删除最旧一天。

也可在 **Actions → epg2-sync → Run workflow** 手动立即跑一次。

## 订阅地址

以 `main` 分支为准：

- 完整版（推荐，含全部 4K 与别名）：
  `https://raw.githubusercontent.com/DHB448/EPG2/main/epg/epg_cn.xml`
- 完整版 gzip（省流量）：
  `https://raw.githubusercontent.com/DHB448/EPG2/main/epg/epg_cn.xml.gz`
- 瘦身版（老盒子解析不了大文件时用，只留标题、与全量版同为 7 天历史窗口）：
  `https://raw.githubusercontent.com/DHB448/EPG2/main/epg/epg_lite.xml`
  `https://raw.githubusercontent.com/DHB448/EPG2/main/epg/epg_lite.xml.gz`
- 备用全量源快照（51zmt，101 频道）：
  `https://raw.githubusercontent.com/DHB448/EPG2/main/epg/epg_51zmt.xml.gz`

Gitee 镜像（每日同步 `.gz` 与 `index.json`，国内直连最快；注意用 `raw.giteeusercontent.com` 直链，旧的 `gitee.com/.../raw/...` 会 302 跳转，部分播放器不跟随会拉取失败）：
- 完整版 gzip：`https://raw.giteeusercontent.com/the-cold-wind-howls/epg2/raw/master/epg/epg_cn.xml.gz`
- 瘦身版 gzip：`https://raw.giteeusercontent.com/the-cold-wind-howls/epg2/raw/master/epg/epg_lite.xml.gz`
- 备用全量快照：`https://raw.giteeusercontent.com/the-cold-wind-howls/epg2/raw/master/epg/epg_51zmt.xml.gz`

备用 CDN 镜像（同步自 GitHub，Gitee 直链不可用时可换用）：
- `https://cdn.jsdmirror.com/gh/DHB448/EPG2@main/epg/epg_cn.xml.gz`
- `https://cdn.jsdmirror.com/gh/DHB448/EPG2@main/epg/epg_lite.xml.gz`

频道按名字匹配：直播源里的 `tvg-id` / 频道名要与节目单中的 `display-name` 一致。本仓库已为央视各台、CCTV16、CCTV4 欧洲/美洲、CHC、4K 台等补挂常见别名。

## 数据来源

| 上游 | 内容 | 对应脚本 |
|---|---|---|
| `fanmingming/live` 的 `e.xml` | 主源，央视 + 卫视 | `update-epg.sh` + `slim-epg.py` |
| `epg.51zmt.top:8000/e.xml.gz` | 主源失败时的全量兜底；同时补 19 个付费/轮播台 | `update-epg.sh` + `fill-51zmt.py` |
| `epg.51zmt.top:8000/api/diyp/` | 22 个湖北/武汉地面台、CHC家庭影院、CCTV4 欧洲/美洲等 | `add-local-epg.py` |
| `epg.catvod.com/epg.xml` | 百视通增值台；老张返回占位时的湖北/武汉地面台兜底（需浏览器 UA） | `fill-catvod.py` |

4K 频道由 `add-4k.py` 复制同播高清台的节目单生成（CCTV4K 除外，它有独立源）；`add-alias.py` 补挂 display-name 别名。

## 相比原仓库 EPG 的修复

- **统一东八区**：全部窗口按东八区日历日计算，不受 GitHub Runner 的 UTC 时区影响。
- **历史逐日累积**：`keep-history.py` 合并上次提交的历史 + 本次新排期，固定保留 7 个日历日、删掉未来，补录频道也能逐日攒够 7 天；已停用会删除历史并补未来的 `roll-forward.py`。
- **统一时间窗与清理**：`finalize-epg.py` 清除零时长、超出窗口、重复节目，并按东八区生成全量与瘦身版。
- **元数据真实**：`index.json` 在全部步骤结束后按最终文件重算，包含瘦身版（原仓库在第一步生成，频道数和体积严重失真）。
- **自检有效**：按 `<programme channel="...">` 统计真实节目数和别名，不足则阻断提交；加频道数 / 节目数门禁，异常时保留上次完好文件。
- **并发与容错**：commit 前 `git fetch && git rebase`，避免手动运行与定时任务撞车导致推送失败；主源失败自动切 51zmt 全量兜底，两源都失败才告警退出且不动仓库文件；设置 30 分钟超时。
- **可选 Gitee 镜像**：配置仓库 Secrets `GITEE_USER`、`GITEE_TOKEN`、`GITEE_REPO`（以及可选 `GITEE_BRANCH`，默认 `main`）后，每次同步会自动把 `epg/*.xml.gz` 与 `index.json` 镜像到 Gitee；未配置则跳过，Gitee 失败也不影响 GitHub 主流程。

## 文件结构

```
.github/workflows/epg-sync.yml  # 每日定时工作流
scripts/channels.txt            # 频道白名单（tvg-id）
scripts/update-epg.sh           # 主源 + 兜底全量源拉取与裁剪
scripts/slim-epg.py             # 白名单裁剪与 id 归一化
scripts/add-4k.py               # 4K 同播台复制
scripts/add-local-epg.py        # 老张 diyp 单台补地面/单台频道
scripts/fill-51zmt.py           # 51zmt 补付费/轮播频道
scripts/fill-catvod.py          # catvod 补百视通增值台
scripts/add-alias.py            # display-name 别名
scripts/keep-history.py         # 合并上次历史，只留今天+过去6天，删掉未来
scripts/roll-forward.py         # 已停用（保留文件，面向未来预告模式）
scripts/finalize-epg.py         # 时间窗清理、校验、瘦身版、index.json
scripts/sync-to-gitee.sh        # 可选：镜像 epg/ 产物到 Gitee
epg/                            # 工作流生成的最终产物
```

仅供个人测试研究使用，不保存直播流，勿对外分发商用。上游为第三方公开源，稳定性不由本仓库保证。

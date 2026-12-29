# EPG2 — 每日自动更新节目单

每天北京时间 **05:00**（`cron: 0 21 * * *` UTC）自动在 GitHub Actions 上运行一次，拉取公开 XMLTV 源并按直播源频道名补齐、裁剪、顺延，产出可直接填进 **酷9 / 影视仓** 的节目单。仓库公开，无需 Token 即可匿名读取。

也可在 **Actions → epg2-sync → Run workflow** 手动立即跑一次。

## 订阅地址

以 `main` 分支为准：

- 完整版（推荐，含全部 4K 与别名）：
  `https://raw.githubusercontent.com/DHB448/EPG2/main/epg/epg_cn.xml`
- 完整版 gzip（省流量）：
  `https://raw.githubusercontent.com/DHB448/EPG2/main/epg/epg_cn.xml.gz`
- 瘦身版（老盒子解析不了大文件时用，只留标题、约 25 小时窗口）：
  `https://raw.githubusercontent.com/DHB448/EPG2/main/epg/epg_lite.xml`
  `https://raw.githubusercontent.com/DHB448/EPG2/main/epg/epg_lite.xml.gz`
- 备用全量源快照（51zmt，101 频道）：
  `https://raw.githubusercontent.com/DHB448/EPG2/main/epg/epg_51zmt.xml.gz`

Gitee 镜像（每日同步 `.gz` 与 `index.json`，国内访问更快）：
- 完整版 gzip：`https://gitee.com/the-cold-wind-howls/epg2/raw/master/epg/epg_cn.xml.gz`
- 瘦身版 gzip：`https://gitee.com/the-cold-wind-howls/epg2/raw/master/epg/epg_lite.xml.gz`
- 备用全量快照：`https://gitee.com/the-cold-wind-howls/epg2/raw/master/epg/epg_51zmt.xml.gz`

频道按名字匹配：直播源里的 `tvg-id` / 频道名要与节目单中的 `display-name` 一致。本仓库已为央视各台、CCTV16、CCTV4 欧洲/美洲、CHC、4K 台等补挂常见别名。

## 数据来源

| 上游 | 内容 | 对应脚本 |
|---|---|---|
| `fanmingming/live` 的 `e.xml` | 主源，央视 + 卫视 | `update-epg.sh` + `slim-epg.py` |
| `epg.51zmt.top:8000/e.xml.gz` | 主源失败时的全量兜底；同时补 19 个付费/轮播台 | `update-epg.sh` + `fill-51zmt.py` |
| `epg.51zmt.top:8000/api/diyp/` | 22 个湖北/武汉地面台、CHC家庭影院、CCTV4 欧洲/美洲等 | `add-local-epg.py` |
| `epg.catvod.com/epg.xml` | 25 个百视通增值台（需浏览器 UA） | `fill-catvod.py` |

4K 频道由 `add-4k.py` 复制同播高清台的节目单生成（CCTV4K 除外，它有独立源）；`add-alias.py` 补挂 display-name 别名。

## 相比原仓库 EPG 的修复

- **统一东八区**：`roll-forward.py` 不再受 GitHub Runner 的 UTC 时区影响，避免每天凌晨 05:00 那次任务日期错位一天。
- **顺延放在管线末尾**：4K、地面、付费、百视通台全部获得次日覆盖，修复原仓库 19 个百视通台次日空白的问题。
- **统一时间窗与清理**：`finalize-epg.py` 清除零时长、过期、重复节目（原仓库实测 74% 条目已过期），并按东八区生成窗口。
- **元数据真实**：`index.json` 在全部步骤结束后按最终文件重算，包含瘦身版（原仓库在第一步生成，频道数和体积严重失真）。
- **自检有效**：按 `<programme channel="...">` 统计真实节目数和别名，不足则阻断提交；加频道数 / 未来节目门禁，异常时保留上次完好文件。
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
scripts/roll-forward.py         # 停更顺延与续一天
scripts/finalize-epg.py         # 时间窗清理、校验、瘦身版、index.json
scripts/sync-to-gitee.sh        # 可选：镜像 epg/ 产物到 Gitee
epg/                            # 工作流生成的最终产物
```

仅供个人测试研究使用，不保存直播流，勿对外分发商用。上游为第三方公开源，稳定性不由本仓库保证。

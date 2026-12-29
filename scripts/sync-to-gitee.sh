#!/usr/bin/env bash
# =============================================================================
# 把 EPG2 的 epg/ 产物镜像到 Gitee 仓库（可选）。
#  - 未配置 GITEE_TOKEN / GITEE_USER / GITEE_REPO 时直接跳过，不报错。
#  - 克隆或推送失败只告警、退出 0，不阻断 GitHub 侧的节目单提交。
# 凭证来自 GitHub Actions Secrets，不要写进任何公开文件。
# =============================================================================
set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${REPO_ROOT}"

if [ -z "${GITEE_TOKEN:-}" ] || [ -z "${GITEE_USER:-}" ] || [ -z "${GITEE_REPO:-}" ]; then
  echo "== 未配置 GITEE_TOKEN / GITEE_USER / GITEE_REPO，跳过 Gitee 同步 =="
  exit 0
fi

WORK="$(mktemp -d)"
trap 'rm -rf "${WORK}"' EXIT

echo "== 同步 EPG 到 Gitee: ${GITEE_REPO} =="

AUTH_URL="https://${GITEE_USER}:${GITEE_TOKEN}@gitee.com/${GITEE_REPO}.git"
if ! git clone --depth 1 "${AUTH_URL}" "${WORK}/repo"; then
  echo "::warning::Gitee 克隆失败，跳过本次同步（不影响 GitHub 节目单）"
  exit 0
fi

mkdir -p "${WORK}/repo/epg"
if ! cp epg/epg_cn.xml.gz epg/epg_lite.xml.gz epg/epg_51zmt.xml.gz epg/index.json epg/README.md "${WORK}/repo/epg/"; then
  echo "::warning::拷贝 EPG 文件失败，跳过本次同步"
  exit 0
fi

cd "${WORK}/repo"
git config user.name  "epg-bot"
git config user.email "epg-bot@users.noreply.gitee.com"
git add epg/

if git diff --cached --quiet; then
  echo "== Gitee 节目单无变化 =="
else
  git commit -m "chore: mirror EPG $(TZ='Asia/Shanghai' date '+%Y-%m-%d %H:%M CST')"
  if ! git push --quiet origin "HEAD:refs/heads/${GITEE_BRANCH:-main}"; then
    echo "::warning::Gitee 推送失败，跳过本次同步（不影响 GitHub 节目单）"
    exit 0
  fi
  echo "== 已同步回 Gitee =="
fi

exit 0

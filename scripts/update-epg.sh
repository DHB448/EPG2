#!/usr/bin/env bash
# =============================================================================
# 拉取上游公开 XMLTV -> 按白名单裁剪 -> 写入 epg/epg_cn.xml
#
# 主源 fanmingming/live e.xml；失败时自动改用 51zmt 全量 e.xml.gz 经同一套裁剪顶上。
# 同时把 51zmt 全量镜像保存为 epg/epg_51zmt.xml.gz，供付费频道补全使用。
# 任一步失败都保留上一次的旧文件，不覆盖仓库中已有节目单。
# index.json / .gz / 瘦身版统一由 finalize-epg.py 在全部脚本跑完后生成。
# =============================================================================
set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
EPG_DIR="${REPO_ROOT}/epg"
WHITELIST="${REPO_ROOT}/scripts/channels.txt"
mkdir -p "${EPG_DIR}"

MAIN_URL="https://raw.githubusercontent.com/fanmingming/live/main/e.xml"
FALLBACK_URL="http://epg.51zmt.top:8000/e.xml.gz"

NOW="$(TZ='Asia/Shanghai' date '+%Y-%m-%d %H:%M:%S %Z')"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "${TMP_DIR}"' EXIT

echo "== [${NOW}] 开始拉取上游 EPG =="

decode_xml() {
  local raw="$1" out="$2"
  if gzip -t "${raw}" 2>/dev/null; then
    gzip -dc "${raw}" > "${out}" 2>/dev/null || return 1
  else
    cp -f "${raw}" "${out}"
  fi
  [ -s "${out}" ] && head -c 200 "${out}" | grep -q '<tv' || return 1
  return 0
}

slim_to_cn() {
  local xml="$1"
  local out="${TMP_DIR}/slim.xml"
  python3 "${REPO_ROOT}/scripts/slim-epg.py" "${xml}" "${WHITELIST}" "${out}" || return 1
  local ch
  ch="$(grep -c '<channel id=' "${out}" || true)"
  if [ "${ch:-0}" -le 30 ]; then
    echo "   ! 裁剪后频道数过少（${ch:-0}），放弃覆盖"
    return 1
  fi
  cp -f "${out}" "${EPG_DIR}/epg_cn.xml"
  echo "   OK 写入 epg_cn.xml（${ch} 频道）"
  return 0
}

# ---------- 1. 主源，失败则用 51zmt 全量兜底 ----------
MAIN_OK=0
echo "-- 主源 <- ${MAIN_URL}"
if curl -fsSL --connect-timeout 15 --max-time 120 -o "${TMP_DIR}/main.raw" "${MAIN_URL}"; then
  if decode_xml "${TMP_DIR}/main.raw" "${TMP_DIR}/main.xml" && slim_to_cn "${TMP_DIR}/main.xml"; then
    MAIN_OK=1
  else
    echo "   ! 主源内容异常，尝试备用全量源"
  fi
else
  echo "   ! 主源下载失败，尝试备用全量源"
fi

# ---------- 2. 51zmt 全量镜像（同时可作主源兜底） ----------
MIRROR_READY=0
if [ "${MAIN_OK}" -eq 0 ]; then
  echo "-- 备用全量源 <- ${FALLBACK_URL}"
  if curl -fsSL -L --connect-timeout 15 --max-time 90 -o "${TMP_DIR}/zmt.raw" "${FALLBACK_URL}"; then
    if decode_xml "${TMP_DIR}/zmt.raw" "${TMP_DIR}/zmt.xml"; then
      MIRROR_READY=1
      if slim_to_cn "${TMP_DIR}/zmt.xml"; then
        MAIN_OK=1
        echo "   OK 已由备用全量源接管主频道数据"
      fi
    fi
  fi
else
  echo "-- 镜像 51zmt <- ${FALLBACK_URL}"
  if curl -fsSL -L --connect-timeout 15 --max-time 90 -o "${TMP_DIR}/zmt.raw" "${FALLBACK_URL}" \
     && gzip -t "${TMP_DIR}/zmt.raw" 2>/dev/null; then
    BCH="$(gzip -dc "${TMP_DIR}/zmt.raw" 2>/dev/null | grep -c '<channel ' || true)"
    if [ "${BCH:-0}" -gt 30 ]; then
      cp -f "${TMP_DIR}/zmt.raw" "${EPG_DIR}/epg_51zmt.xml.gz"
      MIRROR_READY=1
      echo "   OK epg_51zmt.xml.gz（${BCH} 频道）"
    else
      echo "   ! 镜像频道数过少，保留旧文件"
    fi
  else
    echo "   ! 镜像下载失败，保留旧文件"
  fi
fi

if [ "${MAIN_OK}" -eq 0 ]; then
  echo "::error::主源与备用全量源均失败，保留上一次的 epg_cn.xml"
  exit 1
fi

if [ "${MIRROR_READY}" -eq 1 ] && [ ! -s "${EPG_DIR}/epg_51zmt.xml.gz" ]; then
  gzip -9 -c "${TMP_DIR}/zmt.xml" > "${EPG_DIR}/epg_51zmt.xml.gz"
fi

echo "== 上游拉取完成 =="
exit 0

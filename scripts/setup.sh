#!/usr/bin/env bash
# scripts/setup.sh
# 一键: clone ylytdeng 上游 → 编译 find_all_keys_macos → pip install
# 幂等: 已存在的部分会跳过

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "==> 1/4 拉取上游 ylytdeng/wechat-decrypt"
if [ -d upstream ] && [ -f upstream/UPSTREAM_VERSION ]; then
    echo "    upstream/ 已存在 (基准: $(cat upstream/UPSTREAM_VERSION)), 跳过"
else
    rm -rf /tmp/_ylyt_wd upstream
    git clone --depth 1 https://github.com/ylytdeng/wechat-decrypt.git /tmp/_ylyt_wd
    SHA=$(cd /tmp/_ylyt_wd && git rev-parse HEAD)
    DATE=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    mkdir -p upstream
    rsync -a --exclude='.git' /tmp/_ylyt_wd/ upstream/
    rm -rf /tmp/_ylyt_wd
    echo "$SHA @ $DATE" > upstream/UPSTREAM_VERSION
    echo "    upstream/ 已写入, 基准 commit $SHA"
fi

echo "==> 2/4 检查微信 codesign (macOS)"
if [[ "$(uname)" == "Darwin" ]]; then
    if [ ! -e /Applications/WeChat.app ]; then
        echo "    /Applications/WeChat.app 未找到,跳过 (是否未安装微信?)"
    else
        if codesign -dv /Applications/WeChat.app 2>&1 | grep -q "Signature=adhoc"; then
            echo "    微信已 ad-hoc 重签,跳过"
        else
            echo "    微信尚未 ad-hoc 重签。请手动执行(需要 sudo,首次设置只用一次):"
            echo ""
            echo "    sudo codesign --force --deep --sign - /Applications/WeChat.app"
            echo ""
            echo "    完成后重启微信再继续"
        fi
    fi
fi

echo "==> 3/4 编译 find_all_keys_macos"
if [[ "$(uname)" == "Darwin" ]]; then
    if [ -x upstream/find_all_keys_macos ] && [ upstream/find_all_keys_macos -nt upstream/find_all_keys_macos.c ]; then
        echo "    已编译且新于源码, 跳过"
    else
        cc -O2 -o upstream/find_all_keys_macos upstream/find_all_keys_macos.c -framework Foundation
        echo "    编译完成"
    fi
fi

echo "==> 4/4 安装 Python 依赖"
if [ ! -d .venv ]; then
    python3 -m venv .venv
    echo "    创建 venv: .venv"
fi
.venv/bin/pip install --quiet --upgrade pip
.venv/bin/pip install --quiet -r requirements.txt
echo "    依赖已安装到 .venv"

echo ""
echo "==> setup 完成。下一步:"
echo "  1. 拷贝 .env.example 为 .env 并填好"
echo "  2. (若未做) sudo codesign 重签微信 + 重启微信"
echo "  3. sudo upstream/find_all_keys_macos    # 提 key 到 all_keys.json"
echo "  4. .venv/bin/python upstream/decrypt_db.py    # 首次解密所有 db"
echo "  5. .venv/bin/python summary/daily_summary.py --print-groups   # 选群"
echo "  6. 编辑 summary/groups.json"
echo "  7. .venv/bin/python summary/daily_summary.py --once --dry-run # 验证"
echo "  8. ./scripts/install_launchd.sh   # 挂调度"

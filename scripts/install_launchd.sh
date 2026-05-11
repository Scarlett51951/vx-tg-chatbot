#!/usr/bin/env bash
# 把 launchd plist 拷到 ~/Library/LaunchAgents/, 替换占位符, load
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LA="$HOME/Library/LaunchAgents"
mkdir -p "$LA"

for label in com.example.wechat-summary com.example.wechat-summary-weekly; do
    src="$ROOT/launchd/$label.plist"
    dst="$LA/$label.plist"

    if [ ! -f "$src" ]; then
        echo "ERR: $src 不存在"
        exit 1
    fi

    sed "s|__PROJECT_ROOT__|$ROOT|g" "$src" > "$dst"

    launchctl unload "$dst" 2>/dev/null || true
    launchctl load "$dst"
    echo "已挂载: $dst"
done

echo ""
echo "查看状态:"
echo "  launchctl list | grep wechat-summary"
echo ""
echo "立即触发一次 (验证):"
echo "  launchctl start com.example.wechat-summary"
echo ""
echo "查看日志:"
echo "  tail -f $ROOT/logs/wechat-summary-stdout.log"
echo "  tail -f $ROOT/logs/wechat-summary-stderr.log"

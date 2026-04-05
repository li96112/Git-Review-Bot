#!/bin/bash
PLIST_NAME="com.git-review-bot.monitor"
PLIST_PATH="$HOME/Library/LaunchAgents/${PLIST_NAME}.plist"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "卸载 Git Review Bot 服务..."

launchctl unload "$PLIST_PATH" 2>/dev/null
rm -f "$PLIST_PATH"
rm -f "$SCRIPT_DIR/.pid"

echo "✅ 已卸载。仓库缓存在 $SCRIPT_DIR/.repos/ 可手动删除"

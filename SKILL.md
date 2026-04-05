---
name: git-review-bot
description: Auto-monitor team git repos, Claude reviews every new commit, posts results to Telegram group in real-time.
metadata: {"openclaw":{"emoji":"🔍","requires":{"bins":["python3","git","claude"]}}}
---

# Git-Review-Bot — 自动代码审查机器人

> 组员一 push，3 分钟内 Telegram 群里就有 Review

监控团队所有 Git 仓库 → 发现新 commit → Claude 自动审查 → Telegram 群通知（含问题标注）

## Agent 调用方式

### 首次安装

```bash
# 1. 编辑配置文件，填入 Telegram Bot Token 和 Chat ID
#    以及要监控的 Git 仓库地址和组员邮箱
cat {baseDir}/scripts/config.json

# 2. 获取 Telegram 群的 chat_id（先把 Bot 拉进群，群里随便发一条消息）
python3 {baseDir}/scripts/monitor.py --get-chat-id

# 3. 将获取到的 chat_id 填入 config.json

# 4. 测试一次（不进入循环，跑一次就退出）
python3 {baseDir}/scripts/monitor.py --once

# 5. 安装为系统服务（开机自启）
bash {baseDir}/scripts/install.sh

# 6. 查看运行状态
bash {baseDir}/scripts/ctl.sh status
```

### 日常管理

```bash
# 查看状态
bash {baseDir}/scripts/ctl.sh status

# 查看实时日志
bash {baseDir}/scripts/ctl.sh logs

# 停止
bash {baseDir}/scripts/ctl.sh stop

# 启动
bash {baseDir}/scripts/ctl.sh start

# 重启（改完配置后）
bash {baseDir}/scripts/ctl.sh restart

# 卸载服务
bash {baseDir}/scripts/uninstall.sh
```

### 触发关键词
- "安装代码审查机器人"
- "Git Review Bot"
- "自动 review"
- "监控组员提交"

## 配置说明 (`config.json`)

| 字段 | 说明 |
|------|------|
| `telegram.bot_token` | Telegram Bot Token（从 @BotFather 获取） |
| `telegram.chat_id` | Telegram 群/频道 Chat ID |
| `repos[]` | 要监控的 Git 仓库 SSH 地址 |
| `branches[]` | 要监控的分支名列表 |
| `members[]` | 组员姓名和 Git 邮箱映射 |
| `enable_review` | 是否开启 Claude 代码审查（false = 只通知不审查） |
| `interval_seconds` | 轮询间隔秒数（默认 180 = 3 分钟） |
| `review_max_diff_lines` | 送审的 diff 最大行数（默认 500） |

## 架构

```
┌─────────────────────────────────────────┐
│              Mac Mini (守护进程)          │
│                                          │
│  ┌──────────┐    ┌──────────┐            │
│  │ Git Fetch │───>│ 新 Commit │            │
│  │ (每3分钟) │    │  检测器   │            │
│  └──────────┘    └────┬─────┘            │
│                       │                   │
│                  ┌────▼─────┐             │
│                  │ git diff │             │
│                  └────┬─────┘             │
│                       │                   │
│                  ┌────▼─────┐             │
│                  │ Claude   │             │
│                  │ Review   │             │
│                  └────┬─────┘             │
│                       │                   │
│                  ┌────▼──────────┐        │
│                  │ Telegram Bot  │        │
│                  │ 发送到群      │        │
│                  └───────────────┘        │
└─────────────────────────────────────────┘
```

## Telegram 消息样式

```
📦 ssr_jms / main
👤 章北海  ·  a1b2c3d4
💬 fix: 修复首页轮播图在 iOS 下闪烁
📊  3 files changed, 27 insertions(+), 8 deletions(-)

🔍 Review
修复了 CSS transform 动画在 iOS Safari 的闪烁问题。
✅ LGTM
```

```
📦 staticpage / develop
👤 德鲁克  ·  e5f6g7h8
💬 feat: 新增支付结果页
📊  5 files changed, 186 insertions(+), 2 deletions(-)

🔍 Review
新增支付结果页，包含成功/失败/超时三种状态。
🔴 第 42 行直接将 URL 参数拼入 innerHTML，存在 XSS 风险，应改用 textContent
🟡 建议将轮询支付状态的间隔从 1s 改为 2-3s，减少服务端压力
```

## 已知限制

| 限制 | 原因 | Workaround |
|------|------|------------|
| 首次启动不发通知 | 需要先记录各分支当前位置作为基线 | 正常，第二轮开始就会通知 |
| 超大 diff 会被截断 | 避免 Claude 上下文溢出 | 调整 `review_max_diff_lines` |
| 需要 SSH 免密访问 | git fetch 无法交互输入密码 | 确保 Mac Mini 的 SSH key 已添加到 Git 服务器 |
| merge commit 被跳过 | 通常是合并操作，无需审查 | 如需审查可改代码去掉 `--no-merges` |

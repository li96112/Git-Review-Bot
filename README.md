# 🔍 Git Review Bot

组员一 push 代码，Claude 自动审查，审查报告直接发到 Telegram 群。

**不需要 GitHub / GitLab**，支持任何 Git 服务器（自建 Gitea、GitLab CE、裸 Git 等）。

## 效果预览

单个提交：

```
👤 张三  ·  1 个提交

1. 📦 my-project/master  a1b2c3d4
   💬 修复首页轮播图在 iOS 下闪烁
   📊  3 files changed, 27 insertions(+), 8 deletions(-)

🔍 代码审查
修复 iOS Safari 下 CSS transform 动画闪烁问题。
✅ 没有发现问题
```

同一组员多个提交会合并为一条消息：

```
👤 李四  ·  3 个提交

1. 📦 my-project/master  a1b2c3d4
   💬 修复首页轮播图闪烁
   📊  3 files changed, 27 insertions(+), 8 deletions(-)
2. 📦 my-project/master  e5f6g7h8
   💬 优化图片懒加载逻辑
   📊  2 files changed, 15 insertions(+), 3 deletions(-)
3. 📦 other-project/develop  i9j0k1l2
   💬 更新落地页文案
   📊  1 file changed, 4 insertions(+), 4 deletions(-)

🔍 代码审查
三个提交分别修复轮播闪烁、优化懒加载、更新文案。
🟡 第二个提交的懒加载阈值设为0，会导致所有图片立即加载，建议改为 0.1
✅ 其余没有发现问题
```

有问题时会标注：

```
🔍 代码审查
新增支付结果页，包含成功、失败、超时三种状态。
🔴 第42行直接拼接用户参数到页面，存在注入风险
🟡 轮询支付状态间隔1秒太频繁，建议改为3秒
```

## 审查维度

- **代码质量**：命名规范、重复代码、可读性、可维护性
- **逻辑检查**：边界条件、空值处理、异步竞态、逻辑漏洞
- **安全风险**：注入、敏感信息泄露、权限校验
- **性能隐患**：内存泄漏、不必要的渲染、大循环

## 前置条件

- macOS 电脑（推荐 Mac Mini 长期挂着跑）
- [Claude Code](https://docs.anthropic.com/en/docs/claude-code) 已安装且可用（`claude -p "hello"` 能正常输出）
- Git 已安装
- 能 SSH 免密访问你的 Git 仓库（`git clone` 不需要输密码）

## 安装步骤

### 第一步：创建 Telegram 机器人

1. 打开 Telegram，搜索 **@BotFather**
2. 发送 `/newbot`
3. 按提示输入机器人名称和用户名
4. 创建完成后会收到一个 **Token**，类似 `123456789:ABCdefGHI...`，记下来

### 第二步：获取群组 Chat ID

1. 在 Telegram 创建一个群（或用已有的群）
2. 把刚创建的机器人拉进群
3. 在群里随便发一条消息（比如「test」）
4. 编辑 `scripts/config.json`，把 Token 填进去：

```json
{
  "telegram": {
    "bot_token": "这里填你的Token",
    "chat_id": "先不填"
  }
}
```

5. 运行以下命令获取 Chat ID：

```bash
python3 scripts/monitor.py --get-chat-id
```

输出类似：

```
  Chat ID: -123456789  →  我的开发群
```

6. 把 Chat ID 填入 `config.json`

### 第三步：配置仓库和组员

编辑 `scripts/config.json`：

```json
{
  "telegram": {
    "bot_token": "你的Token",
    "chat_id": "-123456789"
  },
  "repos": [
    "git@github.com:yourorg/project-a.git",
    "git@your-server.com:team/project-b.git",
    "ssh://git@192.168.1.100:222/repo.git"
  ],
  "branches": ["main", "master", "develop", "dev", "release"],
  "members": [
    {"name": "张三", "emails": ["zhangsan@gmail.com"]},
    {"name": "李四", "emails": ["lisi@qq.com", "lisi_work@company.com"]}
  ],
  "enable_review": true,
  "interval_seconds": 1800,
  "review_max_diff_lines": 500
}
```

**字段说明：**

| 字段 | 说明 |
|------|------|
| `repos` | Git 仓库 SSH 地址，支持任意数量 |
| `branches` | 要监控的分支名，脚本会自动跳过不存在的 |
| `members` | 组员姓名和 Git 邮箱的映射，一个人可以有多个邮箱 |
| `enable_review` | 设为 `false` 则只通知不审查（省 Claude 额度） |
| `interval_seconds` | 轮询间隔，单位秒。1800 = 30分钟 |
| `review_max_diff_lines` | 送审的最大 diff 行数，超出会截断 |

> 💡 组员的 Git 邮箱可以通过 `git log --format="%ae" -5` 在对应仓库中查看

### 第四步：测试

```bash
# 测试 Telegram 是否能发消息
python3 scripts/monitor.py --test-telegram
```

群里收到消息说明配置正确。

```bash
# 跑一次试试（不会进入循环，跑完就退出）
python3 scripts/monitor.py --once
```

首次运行会 clone 仓库（需要几分钟），之后只做 fetch，很快。

### 第五步：安装为系统服务

```bash
bash scripts/install.sh
```

安装完成后：
- ✅ 开机自动启动
- ✅ 崩溃自动重启
- ✅ 后台静默运行

## 日常管理

```bash
# 查看运行状态
bash scripts/ctl.sh status

# 查看实时日志
bash scripts/ctl.sh logs

# 停止
bash scripts/ctl.sh stop

# 启动
bash scripts/ctl.sh start

# 重启（改完配置后需要重启）
bash scripts/ctl.sh restart
```

## 卸载

```bash
bash scripts/uninstall.sh
```

## 常见问题

**Q: 首次启动会把历史提交都发出来吗？**

不会。首次启动只记录每个分支当前的位置作为基线，之后只通知新的提交。

**Q: 同一个人 30 分钟内提交了很多次，会刷屏吗？**

不会。同一个人在一个轮询周期内的所有提交会合并成一条消息，Claude 也是一次性审查所有 diff。

**Q: CPU 占用高吗？**

首次启动会 clone 仓库，有几分钟的 IO 开销。之后每 30 分钟只做几次 `git fetch`，几秒钟的事，CPU 几乎为零。

**Q: 需要 Anthropic API Key 吗？**

不需要。直接调用 `claude` 命令行，走你的 Claude Code 订阅。

**Q: 支持 GitHub / GitLab / Gitea / 自建 Git 吗？**

都支持，只要能通过 SSH 免密 clone 就行。

**Q: 怎么加新仓库或新组员？**

编辑 `scripts/config.json`，然后 `bash scripts/ctl.sh restart`。

**Q: force push 会导致报错吗？**

不会。脚本检测到之前记录的 commit 被删除后会自动重置基线。

## 文件结构

```
Git-Review-Bot/
├── SKILL.md                  # Claude Code Skill 定义
├── README.md                 # 本文件
└── scripts/
    ├── config.json           # 配置文件（仓库、组员、Telegram）
    ├── monitor.py            # 主程序
    ├── ctl.sh                # 控制脚本
    ├── install.sh            # 安装为系统服务
    └── uninstall.sh          # 卸载
```

运行后自动生成：

```
scripts/
├── .repos/                   # 仓库本地副本（自动 clone）
├── .state.json               # 各分支最新 commit 记录
├── .pid                      # 进程 PID
└── monitor.log               # 运行日志
```

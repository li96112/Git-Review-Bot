#!/usr/bin/env python3
"""
Git Review Bot — 监控团队 Git 仓库，Claude 自动审查，Telegram 群通知
"""

import subprocess, json, os, time, sys, signal
import urllib.request, urllib.parse
from datetime import datetime

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(SCRIPT_DIR, "config.json")
STATE_FILE = os.path.join(SCRIPT_DIR, ".state.json")
REPO_DIR = os.path.join(SCRIPT_DIR, ".repos")
LOG_FILE = os.path.join(SCRIPT_DIR, "monitor.log")
PID_FILE = os.path.join(SCRIPT_DIR, ".pid")


# ═══════════════════════════════════════════
#  基础工具
# ═══════════════════════════════════════════

def load_config():
    with open(CONFIG_FILE) as f:
        return json.load(f)

def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE) as f:
            return json.load(f)
    return {}

def save_state(state):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, 'w') as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
    os.replace(tmp, STATE_FILE)

def log(msg):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    try:
        with open(LOG_FILE, 'a') as f:
            f.write(line + "\n")
        # 日志文件超过 5MB 时截断
        if os.path.getsize(LOG_FILE) > 5 * 1024 * 1024:
            with open(LOG_FILE) as f:
                lines = f.readlines()
            with open(LOG_FILE, 'w') as f:
                f.writelines(lines[-1000:])
    except:
        pass


# ═══════════════════════════════════════════
#  Telegram
# ═══════════════════════════════════════════

def tg_send(token, chat_id, text, parse_mode="HTML"):
    MAX = 4000
    chunks = [text[i:i+MAX] for i in range(0, len(text), MAX)]
    for chunk in chunks:
        data = urllib.parse.urlencode({
            "chat_id": chat_id,
            "text": chunk,
            "parse_mode": parse_mode,
            "disable_web_page_preview": "true"
        }).encode()
        try:
            req = urllib.request.Request(
                f"https://api.telegram.org/bot{token}/sendMessage", data=data
            )
            resp = urllib.request.urlopen(req, timeout=15)
            result = json.loads(resp.read())
            if not result.get("ok"):
                log(f"Telegram 错误: {result.get('description', '')}")
        except Exception as e:
            log(f"Telegram 发送失败: {e}")
        time.sleep(0.5)

def tg_escape(text):
    if not text:
        return ""
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ═══════════════════════════════════════════
#  Git 操作
# ═══════════════════════════════════════════

def git(repo_path, *args, timeout=60):
    try:
        r = subprocess.run(
            ["git", "-C", repo_path] + list(args),
            capture_output=True, text=True, timeout=timeout
        )
        return r.stdout.strip(), r.returncode
    except subprocess.TimeoutExpired:
        log(f"  git 超时: git {' '.join(args)}")
        return "", 1
    except Exception as e:
        log(f"  git 异常: {e}")
        return "", 1

def clone_or_fetch(git_url, repo_path):
    if os.path.exists(os.path.join(repo_path, ".git")):
        out, rc = git(repo_path, "fetch", "--all", "-q", "--prune", timeout=120)
        if rc != 0:
            log(f"  fetch 失败，尝试重新 clone")
            subprocess.run(["rm", "-rf", repo_path])
            subprocess.run(
                ["git", "clone", "-q", git_url, repo_path],
                capture_output=True, text=True, timeout=180
            )
    else:
        os.makedirs(os.path.dirname(repo_path) if os.path.dirname(repo_path) else ".", exist_ok=True)
        r = subprocess.run(
            ["git", "clone", "-q", git_url, repo_path],
            capture_output=True, text=True, timeout=180
        )
        if r.returncode != 0:
            log(f"  clone 失败: {r.stderr[:200]}")

def discover_branches(repo_path, watch_list):
    out, rc = git(repo_path, "branch", "-r", "--format=%(refname:short)")
    if rc != 0 or not out:
        return []
    remotes = set()
    for b in out.split("\n"):
        b = b.strip()
        if b.startswith("origin/") and not b.endswith("/HEAD"):
            remotes.add(b.replace("origin/", ""))
    return [b for b in watch_list if b in remotes]

def get_latest_sha(repo_path, branch):
    out, rc = git(repo_path, "rev-parse", f"origin/{branch}")
    return out if rc == 0 else None

def get_new_commits(repo_path, branch, last_sha):
    if last_sha:
        # 确认 last_sha 还存在（可能被 force push 掉了）
        _, rc = git(repo_path, "cat-file", "-t", last_sha)
        if rc != 0:
            log(f"  上次记录的 commit {last_sha[:8]} 已不存在（可能被 force push），重置基线")
            return []
        out, rc = git(repo_path, "log", f"{last_sha}..origin/{branch}",
                      "--format=%H|%an|%ae|%s|%ci", "--no-merges")
    else:
        out, rc = git(repo_path, "log", f"origin/{branch}",
                      "-1", "--format=%H|%an|%ae|%s|%ci", "--no-merges")

    if rc != 0 or not out:
        return []

    commits = []
    for line in out.strip().split("\n"):
        if not line.strip():
            continue
        parts = line.split("|", 4)
        if len(parts) >= 5:
            commits.append({
                "sha": parts[0], "author": parts[1], "email": parts[2],
                "message": parts[3], "date": parts[4]
            })
    return commits

def get_commit_stat(repo_path, sha):
    out, _ = git(repo_path, "diff", f"{sha}~1..{sha}", "--stat", "--stat-width=50")
    return out

def get_commit_diff(repo_path, sha, max_lines=500):
    out, _ = git(repo_path, "diff", f"{sha}~1..{sha}",
                 "--no-color", "-U3", "--diff-filter=ACMR",
                 "--ignore-all-space")
    if not out:
        return ""
    lines = out.split("\n")
    if len(lines) > max_lines:
        out = "\n".join(lines[:max_lines]) + f"\n\n... 省略剩余 {len(lines)-max_lines} 行"
    return out

def get_commit_files(repo_path, sha):
    out, _ = git(repo_path, "diff", f"{sha}~1..{sha}", "--name-only")
    return [f for f in out.split("\n") if f.strip()] if out else []


# ═══════════════════════════════════════════
#  Claude Review
# ═══════════════════════════════════════════

def claude_review(diff_text, commit_msg, author, files):
    file_list = ", ".join(files[:15])

    prompt = f"""你是资深前端代码审查员。审查以下提交，全程使用中文回复，不要出现任何英文。

提交者: {author}
提交信息: {commit_msg}
文件: {file_list}

```diff
{diff_text}
```

审查维度：
- 代码质量：命名规范、重复代码、可读性、可维护性
- 逻辑检查：边界条件、空值处理、异步竞态、逻辑漏洞
- 安全风险：注入、敏感信息泄露、权限校验
- 性能隐患：内存泄漏、不必要的渲染、大循环

回复格式：
1. 一句话总结改动
2. 有问题就列（最多3个最重要的）：
   - 🔴 必须修复：说明问题 + 在哪一行/哪个文件
   - 🟡 建议改进：说明原因
3. 没问题就说 ✅ 没有发现问题
不超过 200 字，不要客套，不要用英文。"""

    try:
        r = subprocess.run(
            ["claude", "-p", prompt, "--output-format", "text"],
            capture_output=True, text=True, timeout=120,
            env={**os.environ, "LANG": "en_US.UTF-8"}
        )
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
        if r.stderr:
            log(f"  Claude stderr: {r.stderr[:200]}")
    except FileNotFoundError:
        log("  claude CLI 未找到，跳过 review（只发通知）")
    except subprocess.TimeoutExpired:
        log("  Claude review 超时（120s）")
    except Exception as e:
        log(f"  Claude review 异常: {e}")
    return None


# ═══════════════════════════════════════════
#  组员匹配 & 消息格式
# ═══════════════════════════════════════════

def match_member(email, members):
    el = email.lower()
    for m in members:
        if el in [e.lower() for e in m["emails"]]:
            return m["name"]
    return None

def format_grouped_msg(member_name, items, review):
    """将同一个组员的多个 commit 合并为一条消息"""
    parts = [f"👤 <b>{tg_escape(member_name)}</b>  ·  {len(items)} 个提交"]
    parts.append("")

    for i, item in enumerate(items, 1):
        c = item["commit"]
        sha8 = c["sha"][:8]
        stat_summary = ""
        if item["stat"]:
            stat_lines = item["stat"].strip().split("\n")
            stat_summary = stat_lines[-1].strip() if stat_lines else ""

        parts.append(
            f"{i}. 📦 {tg_escape(item['repo_name'])}/{tg_escape(item['branch'])} "
            f"<code>{sha8}</code>"
        )
        parts.append(f"   💬 {tg_escape(c['message'])}")
        if stat_summary:
            parts.append(f"   📊 <code>{tg_escape(stat_summary)}</code>")

    if review:
        parts.append("")
        parts.append(f"<b>🔍 代码审查</b>")
        parts.append(tg_escape(review))

    return "\n".join(parts)


# ═══════════════════════════════════════════
#  主逻辑
# ═══════════════════════════════════════════

def run_once(config):
    state = load_state()
    repos = config["repos"]
    members = config["members"]
    tg_token = config["telegram"]["bot_token"]
    tg_chat = config["telegram"]["chat_id"]
    branches = config.get("branches", ["main", "master", "develop"])
    max_diff = config.get("review_max_diff_lines", 500)
    do_review = config.get("enable_review", True)

    os.makedirs(REPO_DIR, exist_ok=True)

    # 收集本轮所有新 commit，按组员分组
    # grouped: { member_name: [ {commit, repo_name, branch, stat, files, diff} ] }
    grouped = {}

    for repo_url in repos:
        repo_name = os.path.basename(repo_url).replace(".git", "")
        repo_path = os.path.join(REPO_DIR, repo_name)

        clone_or_fetch(repo_url, repo_path)

        if not os.path.exists(os.path.join(repo_path, ".git")):
            log(f"  {repo_name}: 仓库不存在，跳过")
            continue

        active_branches = discover_branches(repo_path, branches)

        for branch in active_branches:
            state_key = f"{repo_name}:{branch}"
            last_sha = state.get(state_key)
            current_sha = get_latest_sha(repo_path, branch)

            if not current_sha or current_sha == last_sha:
                continue

            commits = get_new_commits(repo_path, branch, last_sha)

            # 更新 state
            state[state_key] = current_sha
            save_state(state)

            # 首次运行不发通知
            if not last_sha:
                log(f"  {repo_name}/{branch}: 首次记录 ({current_sha[:8]})")
                continue

            if not commits:
                continue

            log(f"  {repo_name}/{branch}: {len(commits)} 个新提交")

            if len(commits) > 10:
                log(f"  超过 10 个，只处理最新 10 个")
                commits = commits[:10]

            for commit in reversed(commits):
                member = match_member(commit["email"], members)
                if not member:
                    log(f"    ⊘ 跳过非成员提交: {commit['author']} <{commit['email']}>")
                    continue
                display = member
                log(f"    → {display}: {commit['message'][:60]}")

                stat = get_commit_stat(repo_path, commit["sha"])
                files = get_commit_files(repo_path, commit["sha"])
                diff = ""
                if do_review and files:
                    diff = get_commit_diff(repo_path, commit["sha"], max_diff)

                if display not in grouped:
                    grouped[display] = []
                grouped[display].append({
                    "commit": commit,
                    "repo_name": repo_name,
                    "branch": branch,
                    "stat": stat,
                    "files": files,
                    "diff": diff,
                })

    # 没有新提交
    if not grouped:
        return

    # 按组员合并发送
    for member_name, items in grouped.items():
        # 合并所有 diff 送 Claude 一次性审查
        review = None
        if do_review:
            combined_parts = []
            for item in items:
                if item["diff"]:
                    combined_parts.append(
                        f"--- {item['repo_name']}/{item['branch']} | {item['commit']['message']} ---\n"
                        f"{item['diff']}"
                    )
            combined_diff = "\n\n".join(combined_parts)
            if combined_diff:
                all_files = []
                for item in items:
                    all_files.extend(item["files"])
                commit_msgs = " | ".join(i["commit"]["message"] for i in items)
                review = claude_review(combined_diff, commit_msgs, member_name, all_files)

        # 构建合并消息
        msg = format_grouped_msg(member_name, items, review)
        tg_send(tg_token, tg_chat, msg)
        log(f"  已发送 {member_name} 的合并通知（{len(items)} 个提交）")
        time.sleep(3)

    if notified:
        log(f"本轮发送 {notified} 条通知")


def main():
    config = load_config()
    interval = config.get("interval_seconds", 180)

    # PID
    with open(PID_FILE, 'w') as f:
        f.write(str(os.getpid()))

    def cleanup(sig, frame):
        log("收到停止信号，退出")
        try:
            os.remove(PID_FILE)
        except:
            pass
        sys.exit(0)

    signal.signal(signal.SIGTERM, cleanup)
    signal.signal(signal.SIGINT, cleanup)

    log("=" * 50)
    log("🤖 Git Review Bot 启动")
    log(f"   仓库: {len(config['repos'])} 个")
    log(f"   分支: {', '.join(config.get('branches', []))}")
    log(f"   间隔: {interval}s")
    log(f"   审查: {'开启' if config.get('enable_review') else '关闭'}")
    log("=" * 50)

    tg_send(
        config["telegram"]["bot_token"],
        config["telegram"]["chat_id"],
        "🤖 <b>Git Review Bot 已启动</b>\n"
        f"监控 {len(config['repos'])} 个仓库，间隔 {interval}s\n"
        f"审查: {'开启' if config.get('enable_review') else '关闭'}"
    )

    while True:
        try:
            run_once(config)
        except KeyboardInterrupt:
            break
        except Exception as e:
            log(f"运行错误: {e}")
            import traceback
            traceback.print_exc()
        time.sleep(interval)


# ═══════════════════════════════════════════
#  CLI 入口
# ═══════════════════════════════════════════

if __name__ == "__main__":
    if len(sys.argv) > 1:
        cmd = sys.argv[1]

        if cmd == "--once":
            log("单次运行模式")
            run_once(load_config())
            log("完成")

        elif cmd == "--status":
            if os.path.exists(PID_FILE):
                with open(PID_FILE) as f:
                    pid = f.read().strip()
                try:
                    os.kill(int(pid), 0)
                    print(f"✅ 运行中 (PID {pid})")
                except ProcessLookupError:
                    print("❌ 已停止（PID 文件残留）")
                    os.remove(PID_FILE)
            else:
                print("❌ 未运行")

        elif cmd == "--get-chat-id":
            config = load_config()
            token = config["telegram"]["bot_token"]
            try:
                url = f"https://api.telegram.org/bot{token}/getUpdates"
                resp = urllib.request.urlopen(url, timeout=10)
                data = json.loads(resp.read())
                if data.get("result"):
                    seen = set()
                    for r in data["result"]:
                        chat = (r.get("message") or r.get("channel_post", {})).get("chat", {})
                        if chat and chat["id"] not in seen:
                            seen.add(chat["id"])
                            title = chat.get("title") or chat.get("first_name", "私聊")
                            print(f"  Chat ID: {chat['id']}  →  {title}")
                    print(f"\n将上面的 Chat ID 填入 config.json 的 telegram.chat_id")
                else:
                    print("没有找到消息。\n1. 把 Bot 拉进群\n2. 群里随便发一条消息\n3. 重新运行此命令")
            except Exception as e:
                print(f"请求失败: {e}\n请检查 bot_token 是否正确")

        elif cmd == "--test-telegram":
            config = load_config()
            tg_send(
                config["telegram"]["bot_token"],
                config["telegram"]["chat_id"],
                "🧪 <b>测试消息</b>\nGit Review Bot 配置正确！"
            )
            print("✅ 测试消息已发送，检查 Telegram 群")

        else:
            print("Git Review Bot")
            print("-" * 40)
            print("  python3 monitor.py              启动守护进程")
            print("  python3 monitor.py --once       跑一次就退出")
            print("  python3 monitor.py --status     查看状态")
            print("  python3 monitor.py --get-chat-id  获取群 Chat ID")
            print("  python3 monitor.py --test-telegram  发送测试消息")
    else:
        main()

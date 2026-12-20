# GitHub 提交与上线手册

## 目录

1. 前置检查
2. 本地验证
3. 提交与推送
4. GitHub REST API 鉴权
5. 验证 CI 与读取失败日志
6. 启用并验证 GitHub Pages
7. Tag、Release 与固定 CDN
8. 最终验收与回复
9. 首次上传：建仓、remote 与首次推送

## 1. 前置检查

在仓库根目录执行（PowerShell 用 `;` 分隔命令，`$LASTEXITCODE` 看退出码）：

```powershell
git status --short
git log -1 --oneline
git remote -v
git branch --show-current
```

- 不覆盖用户未提交改动；不在错误分支提交。
- 记住当前 HEAD 作为回滚参照；需要时开分支，但默认按仓库现有流程直接提交到约定分支。
- 本地仓库与远程可能不一致时先 `git fetch` 再决定。

## 2. 本地验证

每次提交前跑目标仓库的完整检查矩阵，并记录退出码：

```powershell
python scripts/sync_tokens.py --check
python scripts/build_dist.py --check
python scripts/check_content_rules.py assets/ index.html --json
python -m unittest discover -s tests -v
```

- 改过单一数据源时先运行生成器（如 `sync_tokens.py`、`build_dist.py`），再跑 `--check`。
- 最低支持版本要实际验证：

```powershell
uv run --python 3.9 --no-project python -m unittest discover -s tests -v
```

- 变更 CI workflow 时检查 npm/action 版本与 runner 镜像兼容性。例子：`ubuntu-latest` 指向 Ubuntu 26.04 后 `actions/setup-python` 没有 Python 3.9，应固定 `runs-on: ubuntu-24.04` 并写注释。
- 文档中的测试数量、日期、命令输出必须在本次运行后更新；CHANGELOG 写错数量要在提交前改。

## 3. 提交与推送

```powershell
git add <明确路径>
git commit -m "fix: <一句话说明>"
git -c http.proxy= -c https.proxy= push origin HEAD
```

- 日常代理可用时不需要 `-c http.proxy=`；只有本机 git 代理导致连接失败时才仅对当前命令禁用。
- `schannel: failed to receive handshake` 等 TLS 抖动：等2–3秒重试一次；仍失败检查网络/VPN 后报告，不伪造成功。
- 推送输出里的 `old..new  HEAD -> main` 才代表远端分支已更新。
- 不要强推 main；tag 仅在发布窗口内确需修正时强制更新，并马上核对 commit SHA。

## 4. GitHub REST API 鉴权

优先从环境变量 `GITHUB_TOKEN` 取；否则用本机 git 凭据填充（不打印密码）：

```python
import json, subprocess, urllib.request, urllib.error

def git_credential_password(host="github.com"):
    out = subprocess.run(
        ["git", "credential", "fill"],
        input=f"protocol=https\nhost={host}\n\n",
        capture_output=True, text=True, check=False,
    ).stdout
    for line in out.splitlines():
        if line.startswith("password="):
            return line.split("=", 1)[1]
    return None

token = git_credential_password()
headers = {
    "Accept": "application/vnd.github+json",
    "User-Agent": "repo-ship-check",
    "X-GitHub-Api-Version": "2022-11-28",
}
if token:
    headers["Authorization"] = f"Bearer {token}"

def gh(method, url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    headers2 = dict(headers)
    if data:
        headers2["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers2)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read().decode("utf-8", "replace")
            return r.status, dict(r.headers), (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            parsed = json.loads(raw)
        except Exception:
            parsed = {"raw": raw[:500]}
        return e.code, dict(e.headers), parsed
```

- token 只放内存，不写入仓库、命令历史或日志；不要在回复/输出中打印。
- 检查 scopes：响应头 `X-OAuth-Scopes`（classic PAT）至少需要 `repo` 与 `workflow` 才能改 Pages/触发工作流；不够就请用户授权，不绕过。
- 用 Python 调 API 可避开 PowerShell 的引号与花括号解析问题。

## 5. 验证 CI 与读取失败日志

```python
st, _, runs = gh("GET", "https://api.github.com/repos/OWNER/REPO/actions/workflows/ci.yml/runs?per_page=3")
for run in runs.get("workflow_runs", []):
    print(run["event"], run["status"], run["conclusion"], run["head_sha"][:7], run["html_url"])
```

- 轮询直到最新 run `status == "completed"`；再查 `run["jobs_url"]`，逐 job 看 `conclusion`。
- 失败时下载日志 ZIP（`/actions/runs/{run_id}/logs`），用 `zipfile` 读取对应 job 的步骤文件，定位真实失败行（常见：setup-python 找不到版本、单测失败、生成文件漂移、链接检查失败）。
- 修改后重新推送，等最新 run 绿了再报告。
- `verify_ship.py --wait 180 --require-green` 会自动轮询并汇总。

## 6. 启用并验证 GitHub Pages

```python
st, _, d = gh("GET", "https://api.github.com/repos/OWNER/REPO/pages")
print(st, d.get("build_type"), d.get("html_url"), d.get("message"))
if st == 404:
    st2, _, d2 = gh("POST", "https://api.github.com/repos/OWNER/REPO/pages", {"build_type": "workflow"})
    print("POST pages", st2, d2.get("message"))
elif st == 200 and d.get("build_type") != "workflow":
    st2, _, d2 = gh("PUT", "https://api.github.com/repos/OWNER/REPO/pages", {"build_type": "workflow"})
    print("PUT pages", st2, d2.get("message"))
```

触发并等待部署：

```python
gh("POST", "https://api.github.com/repos/OWNER/REPO/actions/workflows/pages.yml/dispatches", {"ref": "main"})
```

- 轮询 `/actions/workflows/pages.yml/runs?per_page=3` 直到最新 run `completed` + `success`。
- `GET /repos/OWNER/REPO/pages/builds/latest` 对新式 artifact 部署可能返回 404，不代表失败；以 workflow 结论与实际 HTTP 200 为准。
- 用 `scripts/ship_remote.py` 时可先干跑（不加 `--apply` 不会发 POST/PUT/PATCH）：

```powershell
python scripts/ship_remote.py --repo OWNER/REPO --branch main `
  --ensure-pages --dispatch-workflow pages.yml `
  --set-homepage https://OWNER.github.io/REPO/
# 确认输出 planned 无误后再加 --apply
```

- 必须同时验证根页面和至少几个真实资源（demo、预览图、CSS）都返回 200。
- Pages 只发布 `index.html` 与 `assets/` 时，页面里指向仓库文档的链接要用 GitHub 绝对 URL；语言切换等同理。
- 可选：PATCH `/repos/OWNER/REPO` 设置 `{"homepage": "<pages-url>"}`，让仓库主页直达演示。

## 7. Tag、Release 与固定 CDN

```powershell
git tag -a v0.1.0 -m "project v0.1.0"
git -c http.proxy= -c https.proxy= push origin v0.1.0
git rev-parse v0.1.0
```

创建 Release：

```python
gh("POST", "https://api.github.com/repos/OWNER/REPO/releases", {
    "tag_name": "v0.1.0",
    "name": "v0.1.0",
    "body": "Highlights...\n\nKnown limitations...",
    "draft": False,
    "prerelease": False,
})
```

- 也可用 `scripts/ship_remote.py` 创建或更新 Release（默认 dry-run，确认后加 `--apply`）：

```powershell
python scripts/ship_remote.py --repo OWNER/REPO --create-release v0.1.0 `
  --release-title "v0.1.0" --release-body-file release-notes.md
python scripts/ship_remote.py --repo OWNER/REPO --create-release v0.1.0 `
  --release-body-file release-notes.md --apply
```

- 发布前确认 tag 指向最终 commit（包含 CI 修复）。若已打 tag 后又补了提交，在发布窗口内：
  `git tag -f -a v0.1.0 -m "..." <full-sha>` → `git push -f origin v0.1.0` → 用 `git rev-parse v0.1.0` 与 `git log -1 v0.1.0` 核对。
- jsDelivr 固定 tag 地址：`https://cdn.jsdelivr.net/gh/OWNER/REPO@v0.1.0/dist/file.min.css`。首次访问可能出现短暂 404 或 SSL EOF，等待数秒重试；持续失败检查文件是否已提交且路径大小写一致。
- README 的 CDN 示例必须与标签一致，禁止生产引用 `@main`。

## 8. 最终验收与回复

运行只读核对脚本：

```powershell
python scripts/verify_ship.py --repo OWNER/REPO --branch main `
  --workflow ci.yml --workflow pages.yml `
  --url https://OWNER.github.io/REPO/ --asset assets/muse-tokens.css `
  --require-green --wait 120
```

- 退出码 0 = 最新相关 workflow 全部完成且成功、运行提交对应当前分支 HEAD，且探活 URL/资源均 200；1 = 有失败、过期（旧提交的绿 run）、缺失或非 200；2 = 参数/网络/鉴权错误。它不会修改远端。
- 若仓库使用路径过滤（某些提交本来就不触发某 workflow），加 `--allow-stale` 只跳过"必须对应当前 HEAD"这一条，但仍要求最新 run 成功。
- 回复直接给结果：已交付项（含链接）、验证命令与退出码/测试数/CI 矩阵、发布 tag/Release、仍没做的项。不要把待办写成已完成。

## 9. 首次上传：建仓、remote 与首次推送

适用于第一次把本地 Muse 项目上传到 GitHub。

1. **起名先查惯例**：仓库名不瞎编，先搜同类项目在 GitHub 实际叫什么。技能仓库惯例是**生态前缀+技能本名**（`muse-github-ship`、`claude-release-workflow`），仓库名、SKILL.md 的 `name`、技能文件夹名三者一致；全小写连字符，品类词进名字为搜索起名（如 second-brain、ui-kit），不用自造词。候选名在建仓/改名页真输入校验可用，404 不等于可取（注销名、保留名取不了）。
2. **确认归属与可见性**：先确认 `OWNER/REPO`；用户没明确说公开就默认 `private`，不擅自公开代码。
3. **上传前排查**：检查 `.env`、密钥、token、私有素材、账号数据和大文件；把 `node_modules/`、构建缓存、日志写进 `.gitignore`，不要用 `git add -f` 绕过。需要保留的私有配置改走环境变量或示例文件。
4. **创建仓库**（`ship_remote.py` 默认 dry-run，先预演，确认后再加 `--apply`）：

```powershell
python scripts/ship_remote.py --repo OWNER/REPO --create-repo --visibility private `
  --repo-description "Muse-style UI kit"
python scripts/ship_remote.py --repo OWNER/REPO --create-repo --visibility private `
  --repo-description "Muse-style UI kit" --apply
```

- 仓库已存在时返回 `noop`；个人命名空间调用 `POST /user/repos`，组织命名空间调用 `POST /orgs/{owner}/repos`，`auto_init=false` 避免远程初始化与本地历史冲突。
- 需要使用 SSH 时把 remote URL 换成 `git@github.com:OWNER/REPO.git`。

5. **本地首次提交并推送**：

```powershell
git init -b main            # 已有仓库跳过
git add -A
git commit -m "chore: initial import"
git remote add origin https://github.com/OWNER/REPO.git   # 已有 origin 先核对，不重复添加
git -c http.proxy= -c https.proxy= push -u origin main
```

- 若远程已有 README 或初始提交，先 `git fetch origin` 再决定 merge/rebase，不要直接强推。
- 首次上传完成后按第 6 节启用 Pages、第 7 节发布 Release、第 8 节跑最终验收。
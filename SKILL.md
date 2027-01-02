---
name: muse-github-ship
description: 面向 Muse 项目的 GitHub 上传与提交模板：先按需做"可信度优先"的仓库评审，再把本地项目上传/同步到 GitHub 并完成上线验收（首次建仓、敏感文件排查、commit/push、CI、Pages、Release、固定标签 CDN）；也覆盖给外部开源仓库修真问题提 PR、用 AI 定期自动维护仓库（选问题先查是否有人占、复现验收、正规 PR 文稿、跟进到合并）。当用户说"把这个 Muse 项目上传到 GitHub/同步仓库/提交到 GitHub/评审这个仓库/找检查器假通过/按评审清单分阶段改造/确认 CI、Pages、Release 是否真的上线/给别人的项目提 PR/自动维护 GitHub 仓库"时使用；也适用于把规范库、组件库、Agent Skill、文档型仓库发布到 GitHub。Use as a GitHub upload and release workflow for Muse projects, covering first-time repository creation, push, CI, Pages, release tags, pinned CDN verification, external open-source contributions and AI-assisted repository maintenance.
---

# Muse GitHub 上传与提交（muse-github-ship）

版本：0.7.2。

**适用边界**：本 Skill 是面向 Muse 项目的 GitHub 上传/提交与上线模板，核心覆盖首次建仓、敏感文件检查、commit/push、CI、Pages、Release 与固定标签 CDN；工作流 C 覆盖外部开源贡献与 AI 自动维护仓库；不是 UI 设计或界面生成 Skill。内置的 `references/review-checklist.md` 是发布前的可选体检，适用于规范/组件库/Agent Skill/文档型仓库；普通业务/后端仓库只取假通过排查、测试与 CI 等通用条目，并在评审开头写明裁剪范围。`scripts/verify_ship.py` 只读核对远端状态；建仓、启用 Pages、发 Release 等变更用 `scripts/ship_remote.py`（默认 dry-run，必须 `--apply`）或 `references/github-ship.md` 的配方。

先查"结论可不可信"，再查"内容全不全"；改完按小批次提交，并以远端实际状态验收。

## 核心原则

1. **先修假通过，再扩覆盖**：检查器静默跳过、白名单绕过、文档与实现不一致，比缺一条规则更危险。
2. **分清事实、推断、规范**：实测、源码静态分析、推断、项目自定约束必须分级；未测不能写成通过。
3. **先声明范围**：评审前列出读过的分支/文件、跑过与没跑过的命令；没读的部分直接说没读。
4. **一批一提交**：每批包含实现、测试、生成产物和同步文档；生成文件不手改，改单一数据源后跑生成器与 `--check`。
5. **推送不等于上线**：以 GitHub Actions 的 job conclusion、Pages URL 与资源返回 200、Release/tag/CDN 可访问为准。
6. **凭据只进内存，首次上传先保隐私**：用 `GIT_TERMINAL_PROMPT=0` 或 `git credential fill` 取 token，禁止打印、写入文件或提交；首次把本地项目上传到 GitHub 时，用户没明确说公开就默认私有，先检查 `.env`、密钥、私有素材和大文件；不擅自发 npm、不改仓库名或品牌归属、不加入未授权字体/图标/Lottie/品牌素材。
7. **收尾给证据**：写清 commit、测试数量与退出码、CI 版本矩阵结果、线上 URL、以及仍没做的项。
8. **起名先查惯例，不瞎编**：给仓库/技能/空间起名前，先搜同类项目在 GitHub 等平台实际叫什么、遵循什么命名规矩，再给候选。技能仓库惯例是**生态前缀+技能本名**（如 `muse-github-ship`、`claude-release-workflow`），仓库名与 SKILL.md 的 `name`、技能文件夹名三者一致，全小写连字符，为搜索起名（品类词进名字，如 second-brain、ui-kit），不 invent 自造词。候选名要在目标平台真校验可用（改名/建仓页输入看提示），404 不等于可取。

## 先读哪份

| 情况 | 读取或运行 |
| --- | --- |
| 第一次把本地 Muse 项目上传到 GitHub | `references/github-ship.md` §9 + `scripts/ship_remote.py --create-repo`（先干跑再加 `--apply`） |
| 只做评审、找问题、排优先级 | `references/review-checklist.md` |
| 仓库是普通业务/后端项目 | 只读 `references/review-checklist.md` 的 A、B、C、8 节，跳过 UI/Windows/移动专项，先写明裁剪 |
| 要把评审落地并提交、推送、打标签、上线 | `references/github-ship.md` |
| 需要核对远端 CI / Pages / Release / URL 真实状态 | 运行 `scripts/verify_ship.py`（只读，不改远端；默认核对最新工作流是否对应当前分支 HEAD，路径过滤导致不触发时加 `--allow-stale`） |
| 改端口行为或检查规则前 | 直接读目标仓库的脚本、测试、CI 与生成器源码，别凭文件名猜 |
| 给外部开源仓库修问题提 PR / AI 自动维护仓库 | `references/external-contribution.md`（工作流 C） |
| 做/改仓库 README 展示页 | `references/readme-template.md`（热门模板结构：居中标题、真徽章、真截图首屏、功能表格、细节折叠） |

## 工作流 A：只评审

1. 写审查范围：分支、实际读过的文件、是否运行脚本、未覆盖项。
2. 专找"假通过"：
   - 不存在的路径被 skip，混合有效目录时仍返回 0；
   - 组件白名单提前 return，跳过可访问名称/长度/标点检查；
   - 把 `aria-labelledby` 属性值当名称，不解析目标文本、不查悬空引用；把 `title` 当合法 `aria-label`；
   - CSS 只匹配单个规则块，后续同优先级规则可覆盖；
   - 主 CTA 截断清单漏类，只看按钮自身 class 不看内部文本容器，把尺寸/布局类当主操作；
   - 只扫 `<button>`，漏 `img alt`、`input[type=button|submit]`、`role="button"`；隐藏 `sr-only` 文本计入字数；
   - 缺少带理由的行内豁免机制，导致 SKIP 白名单无限膨胀。
3. 查回归保障：退出码矩阵、错误码触发/不触发 fixtures、空按钮/悬空引用/mixed 文案/隐藏文本用例；CI 多 Python 版本并自检仓库自己的样板；浏览器层检查多宽度、浅/深色、减弱动效下的横向溢出、CTA 裁切、遮挡、对比度、可访问名与焦点可见性。
4. 查证据与单一数据源：证据等级（实测/静态分析/推断/项目规范）、覆盖矩阵、版本兼容矩阵、日期与提交一致；静态分析不得写成登录态逐屏验证；令牌/尺寸只留一个数据源并自动生成 CSS 与文档，CI 跑 `--check`。
5. 查可执行约束：Skill frontmatter 可触发、正文简短、参考文件按需读；高频任务有 recipe（读取顺序/必用类/禁止项/验收命令/交付清单）；组件状态覆盖 hover/active/focus-visible/disabled/loading/error/empty/长文案/混排/RTL/减弱动效；可访问性含焦点陷阱、Esc、焦点归还、`aria-live`、44px 命中区与对比度；移动端模拟与真机分栏；Windows 区分可复刻壳层与宿主注入并提供降级。
6. 查分发与边界：在线演示是真正渲染页，不是源码页；固定 tag/CDN 或合并 dist；README 双语与命名澄清（非官方/不关联）；`NOTICE`/`CONTRIBUTING`/Issue 表单/PR 模板；法律边界前置，预览图不含真实账号、头像、邮箱、Logo。
7. 输出按严重度排序：**误报为通过 > 测试/CI > 证据/单一数据源 > Skill/可访问性/状态 > 分发/边界**。每项给验收标准；最后按收益给 PR 顺序，并指出"如果只做一件事"先做哪项。

## 工作流 B：分阶段提交上线

1. **落地前核对**：`git status --short`、`git log -1 --oneline`、`git remote -v`、当前分支；不吞掉用户的未提交改动，不在错误分支上动刀。若没有仓库或 remote（首次上传），按 `references/github-ship.md` §9 执行：确认 `owner/repo` 与 public/private（未指定默认 private），检查 `.env`、密钥、私有素材和大文件，用 `scripts/ship_remote.py --repo owner/repo --create-repo --visibility private` 先干跑再加 `--apply` 建仓，然后 `git init -b main`、`git add`、`git commit`、`git remote add origin https://github.com/OWNER/REPO.git`、`git push -u origin main`。
2. **只落一个批次**：写实现 → 加测试/fixtures → 更新文档与生成产物 → 运行目标仓库的 sync/check/build/test 命令，记录每个退出码。
3. **本地覆盖 CI 关键版本**：如本机有 `uv`，对库/脚本跑 `uv run --python 3.9 --no-project python -m unittest discover -s tests -v` 验证最低支持版本。CI runner 会漂移（例：`ubuntu-latest` 切到 Ubuntu 26.04 后 `setup-python` 没有 Python 3.9）；需要旧版本时固定 `runs-on: ubuntu-24.04` 并在提交信息说明。
4. **提交与推送**：`git add <changed files>` → `git commit -m "<type>: <summary>"` → 推送。推送到 GitHub 失败时，先只对当前命令禁用异常代理：`git -c http.proxy= -c https.proxy= push origin HEAD`；遇到 `schannel: failed to receive handshake` 等待2–3秒重试一次，不凭空判定成功。
5. **核对 Actions 真实结果**：用本地 git 凭据或环境变量里的 token 调 GitHub REST，读取最新 run 的 status/conclusion 与各 job 结果；失败时下载 job 日志定位步骤。不要只看 push 输出就报告 CI 绿。
6. **需要 Pages 时**：GET `/repos/{owner}/{repo}/pages`；404 则 POST `{"build_type":"workflow"}`；已启用但不是 workflow 构建则 PUT 同 body；然后触发 `POST /repos/{owner}/{repo}/actions/workflows/pages.yml/dispatches {"ref":"<branch>"}`，轮询 run 成功，再 GET Pages 根 URL 与关键 `assets/...` 确认 200。可用 `scripts/ship_remote.py --ensure-pages --dispatch-workflow pages.yml` 执行：默认 dry-run 只预演，必须显式加 `--apply` 才真正发 POST/PUT/PATCH。
7. **标签与发布**：在所有修复完成后对最终 commit 打 annotated tag 并推送；用 API `POST /repos/{owner}/{repo}/releases` 或 `scripts/ship_remote.py --create-release <tag> --release-body-file <file> --apply` 建 Release；用固定 tag 的 jsDelivr URL 实测 200。首次 404 或 SSL EOF 可能是缓存传播，重试2–3次；若发布窗口内又把 CI 修复补进 tag，用 `git tag -f -a` 后 `push -f origin <tag>`，并核对 tag 与 HEAD 的完整 commit SHA 和远端 ref。
8. **最终核对**：运行 `scripts/verify_ship.py`；回复里写交付项、验证命令结果、线上链接与未做项。未测项（真机、npm 发布、无法访问的权限项等）明确说明，不冒充完成。

## 工作流 C：外部贡献与自动维护

细节见 `references/external-contribution.md`，要点：

1. **选项目与关口先查**：只找最近新发布的项目、不限星数、不留新手 issue 保底、自己审计找真问题；不收 PR 的项目直接淘汰。潜力摆四样依据（涨势/背后有人/赛道主线/进得去）。动手前查清关口：收 PR/CLA/同时开放 PR 上限/回归登记/AI 披露/安全报告通道。选问题先查占用：用关键词查 open PR/issue 并打开命中项看改动文件；审计清单是公共猎场，已有人修的不要重复做。可达性排序：公开 API/CLI 能碰到 > 内部模块 > 死代码。
2. **一个 PR 一个问题**；相同问题才合并成一个 PR，不同问题不合并（同主题/同类不算相同），有同时开放 PR 上限就按严重程度排队逐个提、排队不着急（2027-01-02 用户定）。真实问题、复现确凿、文稿正规时连续提交多个 PR 是正常节奏，不自我限速，但每个都要过验收闸。禁用 AI 的项目不参与；要披露就披露；CLA/DCO 签字停用户关口。
3. **审计与验收分离**：可用 Arena Direct 模式强模型先审（提示词模板见参考文件第六节：查重 Issue/PR、至少10个、不要建站、MD 文件下载）；审计包不直接提交——豆包（DeepSeek V4.1 Flash）逐个复现、奶蛙抽查最重的，确认真问题才拆 PR。派本地 agent 改代码时简报只给目标与边界，验收独立看 diff、重跑复现与测试，不信自述；任务用文件派单不用剪贴板，点名模型思考拉满。完成通知只用完成标记：任务文件写明最后一步写 `Downloads\<任务名>-DONE.md`（含报告路径），查标记判断完成，不用盯梢脚本或主动发消息。
4. **文稿越详细越正规越好**：有仓库模板按模板，没有用六段式（背景/问题/改动表格/验证/影响范围/检查清单）；提交信息 Conventional Commits；作者用 noreply 邮箱。安全问题先判定：文档未承诺的行为是公开普通 bug，真在 SECURITY Scope 内或隔离突破才私下报；硬编码密钥私下通知维护者轮换。
5. **跟进到合并**：定期查 PR 状态，要求小改同分支改好再推；含金量看合并率、问题真实度、难度递增。维护自己仓库定期查 CI/issue/PR/Release 同步，小问题直接修，删仓/改可见性/合并外部 PR/代回复陌生人先问；不刷提交不刷 Star。
6. **借鉴开源范式**：OpenHands（label 触发、draft PR）、SWE-agent（先复现测试、最小 patch）、PR-Agent（结构化 PR 描述与审查）、GitHub Agentic Workflows/Repo Assist（只读默认、safe outputs、一次一个有界任务）。共同点：调度层挑任务验收、执行层改代码、人类保留合并权，写操作走 PR 不直推主分支。

## 常见坑

- 检查器退出 0 可能是路径写错或白名单提前返回；JSON 里要能看出 invalid_inputs 与 errors。
- 文档里的令牌表、测试数量、日期必须由单一数据源生成或在提交前重算；CHANGELOG 写错测试数会直接打脸。
- 在线预览链接指向仓库源码页而不是渲染页；Pages 只部署 `index.html` 与 `assets/` 时，页面里指向文档的链接必须用 GitHub 绝对 URL。
- 标签打在 CI 修复前的 commit 上；CDN 引用 `@main` 不可复现。
- 强制全量截图回归容易跨字体/系统抖动；优先在固定 CI 体系里覆盖聊天首页、输入框、底部弹层、设置页等关键视口，并设合理容差。
- 回复风格：数字与汉字/字母之间不加空格（如25区块链一班、1939年10月）；不生成需要用户双击的 `.bat`；能自己执行的命令直接执行，不反复确认；方案分析同时给可执行落地路径，不只讲风险。

## 资源

- `scripts/verify_ship.py`：只读查看 GitHub 仓库的默认分支、最新各工作流运行、Release、Pages，以及可选 URL/资源探活；按工作流定向查询最新 run，并对比当前分支 HEAD（旧提交的绿 run 会标为 STALE，`--allow-stale` 用于路径过滤工作流）；`--wait` 等待运行结束，`--require-green` 对失败/缺失/过期返回非零。
- `scripts/ship_remote.py`：需要改远端时使用（首次建仓、启用 Pages、触发 workflow_dispatch、创建/更新 Release、设置 homepage）；默认 dry-run 只预演，必须显式 `--apply` 才发变更请求，不做 git push/tag。
- `tests/`：自测脚本。在 Skill 目录运行 `python -m unittest discover -s tests -v`；覆盖 `verify_ship.py` 的过滤/过期判定/退出码，`ship_remote.py` 的 dry-run 与幂等分支（远端请求全部 mock），以及 SKILL frontmatter 与引用文件一致性。
- `references/review-checklist.md`：评审维度、严重度、验收标准与 PR 顺序模板。
- `references/github-ship.md`：提交/推送命令、GitHub REST API 配方、Pages/Release/CDN 验收与故障排查。
- `references/external-contribution.md`：外部开源贡献与 AI 自动维护（选问题查占用、复现验收、正规 PR 文稿、跟进合并、开源同类项目范式）。
- `references/readme-template.md`：README 展示页模板（awesome-readme 共识结构、徽章与截图规则、首屏检查清单）。
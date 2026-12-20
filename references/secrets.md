# 敏感信息扫描（推送前必做）

## 目录

1. 为什么必须先扫
2. 本地一键扫描
3. pre-commit 接入
4. CI 接入
5. 命中后的处理顺序
6. 误报与豁免
7. 边界

## 1. 为什么必须先扫

凭据一旦推上远端，即使随后删除文件也仍然留在 git 历史里；公开仓库还会被
爬虫和告警机器人抓到。所以扫描必须发生在第一次 `git push` 之前，而不是
推完再补。人工看 `.env` 和密钥文件不够，脚本要能扫全仓库。

## 2. 本地一键扫描

在 Skill 目录运行：

```bash
python scripts/scan_secrets.py            # 扫当前目录
python scripts/scan_secrets.py path/to/repo --json
python scripts/scan_secrets.py --max-file-size 1048576
```

退出码：

| 退出码 | 含义 |
|---|---|
| 0 | 扫描完成，没有命中 |
| 1 | 有命中，先处理再推 |
| 2 | 输入无效（路径不存在，或没有任何可扫描文件） |

内置规则常开：私钥头、GitHub token、AWS access key id、Slack token、
`Authorization: Bearer …`、以及 `api_key/secret/token/passwd/password = "…"`
这类通用赋值（值至少16个字符）。装了 gitleaks 就多一路引擎，它需要目标是
git 仓库；`--no-gitleaks` 可以只用内置规则。JSON 输出里的 `engines.gitleaks`
会写明是否可用、是否真的用了、失败原因。

输出只给掩码后的片段（前4位+末2位），不会把完整凭据打印出来。

## 3. pre-commit 接入

用 gitleaks 的官方 pre-commit 钩子，在提交阶段就拦下：

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/gitleaks/gitleaks
    rev: v8.24.2
    hooks:
      - id: gitleaks
```

装好后 `pre-commit install` 生效。钩子可以被 `SKIP=gitleaks git commit` 绕过，
所以它只是第一层，CI 那一层不能省。

## 4. CI 接入

```yaml
name: secret-scan
on: [push, pull_request]
permissions:
  contents: read
jobs:
  gitleaks:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0   # 不加就只能扫到最新一次提交
      - uses: gitleaks/gitleaks-action@v2
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
```

`fetch-depth: 0` 是关键：默认的浅克隆拿不到历史，扫描形同虚设。组织仓库需要
`GITLEAKS_LICENSE`，个人账号不需要。

## 5. 命中后的处理顺序

1. **先轮换凭据**：在服务商后台吊销并重新生成，旧的立刻作废。
2. **再清理工作区**：删掉文件或改成读环境变量。
3. **最后才谈历史**：仓库还没推送过就直接重新提交；已经推送过再决定是否
   用 `git filter-repo` 改写历史，改写后所有克隆都要重新拉。
4. **不要**只删文件就提交，历史里的值仍然有效。

## 6. 误报与豁免

- 行内豁免：在同一行加 `secret-scan-ignore` 注释，内置规则跳过该行。
- gitleaks 误报用 `.gitleaksignore` 记指纹，别直接关规则。
- 豁免必须写清理由；测试里的假凭据一律用占位值加豁免标记，不要写真实格式的
  token，避免触发平台推送保护。

## 7. 边界

- 不扫二进制文件、超过 `--max-file-size` 的大文件、`.git`、`node_modules`、
  `__pycache__`、虚拟环境目录。
- 不扫脚本自身（规则定义里会出现这些模式）。
- 扫不到不等于没有：压缩包、加密文件、运行时注入的凭据都要人工判断。
- 平台侧还有推送保护（push protection），命中会直接拒绝推送；它是最后一道
  闸门，不能当扫描的替代品。

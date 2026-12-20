# muse-github-ship

面向 Muse 项目的 GitHub 上传与提交技能——并且证明它真的上线了。
English: [README.md](README.md)。

推送不等于上线。这个技能让你的智能体以远端真实状态验收：Actions
结论、Pages URL 返回 200、Release 与固定标签 CDN 可访问，全核对完才
能跟你说“搞定了”。

## 覆盖什么

- **首次上传**：按惯例起名（生态前缀+技能本名）、密钥与私有文件排查、
  建仓、首次推送
- **发布前评审**：找检查器假通过、回归保障、证据分级、分发边界
- **小批次提交**：一批一提交，本地测试覆盖 CI 版本矩阵
- **核对远端**：`scripts/verify_ship.py`（只读）按当前 HEAD 核对
  工作流、Pages、Release 与 URL
- **安全改远端**：`scripts/ship_remote.py` 建仓、启用 Pages、触发
  workflow、发 Release——默认 dry-run，加 `--apply` 才真正发送

## 安装

把这个仓库链接发给你的 Muse 让它装，或克隆到技能目录：

```bash
git clone https://github.com/saulships/muse-github-ship.git
```

技能本体是 `SKILL.md` 加 `references/`、`scripts/`
（Python ≥ 3.9，纯标准库，零依赖）。

## 测试

```bash
python -m unittest discover -s tests -v
```

38 个测试，网络请求全部 mock。

## 许可

MIT © saulships。非官方社区项目，与 Meta 无关联、未获背书。
见 [NOTICE.md](NOTICE.md)。

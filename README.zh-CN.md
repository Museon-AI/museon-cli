<p align="center">
  <img src="./assets/readme/museon-icon.png" width="84" alt="Museon Logo">
</p>

<h1 align="center">Museon CLI</h1>

<p align="center">
  <strong>让你正在使用的 Agent 接手社媒运营。</strong><br>
  调研、创作、发布、复盘；重要操作仍由你决定。
</p>

<p align="center">
  <a href="https://www.museon.ai/zh/mel#cli">产品页面</a> ·
  <a href="./skills/museon-content-workflow-base/SKILL.md">Workflow Skills</a> ·
  <a href="./README.md">English</a>
</p>

Museon CLI 给你正在使用的 AI Agent 一套真正能执行的社媒工具：寻找内容机会、
了解内容为什么有效、生成新内容、经过你确认后发布，再根据真实表现调整下一轮。

你不需要换掉现在的 Agent。Museon 会给它完成社媒工作所需的能力，让一个想法
真正变成可以执行的运营工作。

随 CLI 分发的基础 Skill 内置了 **Mel——你的 AI 社媒运营** 的定位。
处理 Museon 任务时，Agent 会围绕你的目标推进调研、创作、已授权的执行和效果复盘，
通过 Museon CLI 执行并核实结果。这段定位会随 `museoncli setup` 一起安装。
产品介绍与 CLI 使用指引统一见 [MEL 页面](https://www.museon.ai/zh/mel#cli)。

## 把这段话交给 Agent

将下面这段话复制给 Codex、Claude Code、Cursor，或其他能够安装 Skill 并执行
Shell 命令的 Agent：

```text
请严格按照这份引导，为当前 Agent 配置 Museon CLI：
https://www.museon.ai/cli/install.md
```

这是推荐的安装方式。你不需要自己克隆仓库、研究 CLI 参数或手动配置凭证。

## 接下来会发生什么

1. **Agent 安装 Museon CLI。** 它会安装 GitHub Release 中固定版本的 Python wheel，
   并确认 CLI 命令真正可用。
2. **Museon CLI 安装 Skills。** CLI 会同时安装按任务结果拆分的工作流 Skills 和 Instagram Hook
   调研 Skill；需要登录态浏览时，再单独安装并初始化 ego lite。
3. **你在浏览器里完成授权。** 登录 Museon，然后选择允许 Agent 使用的组织。
4. **你只需要描述工作。** Agent 会自己找到合适的 Museon 能力并继续完成任务，
   不需要你提供命令。

连接完成后，可以先试试这样的需求：

```text
调研最近在 TikTok 和 Instagram 上增长较快的 AI 笔记产品内容，告诉我反复出现的
开场方式和用户问题，再为我们的产品提出 3 个多页图文方向。没有经过我确认，先
不要发布。
```

## Agent 可以做什么

保留 `research`、`campaign`（两种 Campaign：UGC 与内容追踪）、`content-analysis`、`routines`、`skills`，
新增 `hireaicreator` 领域，围绕既有 API 执行查询、规划、版本化编辑与交付回读。
新增 `media` 的本地文件上传、图片 URL 导入和媒体回读，并恢复 `artifacts` 的本地校验、
托管和分享；`social-account` 精确保留账号连接、读取、云手机、表现和资料编辑；
`ai-slideshow` 保留素材、独立生成与旧 slideshow 发布。集成的 Skill 分别承载基础原子能力、研究、slideshow 与 Campaign（campaigns）流程，由 `museoncli setup` 安装并随 CLI 同步，不会覆盖你本地改过的内容。Agent 使用这些原子命令编排工作流。
写入后必须回读所属业务状态，不能把请求成功当成任务完成。

HTML 上传现在默认开启链接分享。执行
`museoncli html-documents +upload --file ./proposal.html --title "客户方案"`，
把返回的 `data.share_url` 发给客户，对方无需登录即可打开，任何持有链接的人均可查看。
内部资料请加 `--private`；已有文档仍保持私密，直到用 `html-documents +share --id <文档ID>`
主动开启分享。`+unshare --id <文档ID>` 停止通过当前链接访问；重新分享恢复预留的自定义名，
没有自定义名时生成新的随机链接。上传或分享时加 `--share-slug manus-proposal`，即可选择
`museon.ai/share/manus-proposal`；私有上传也能预留名字，文档仍不会公开。
用 `html-documents +share --id <文档ID> --random-link` 可清空自定义名、切回随机链接。

要在原链接更新页面，先用 `museoncli html-documents +list` 查找文档 ID，再运行
`museoncli html-documents +update --id <文档ID> --file ./academy.html`。
更新后，原分享链接和分享状态都会保留。
上传结果不确定时先用 `+list` 找回文档和分享链接，重复上传会新建文档。
此改动依赖支持 HTML 分享的服务端版本。

某件事该用哪个命令？`museoncli guide` 按章节列出所有任务（UGC Campaign 运营按实际工作顺序排列，
另有内容追踪、数据分析、账号与发布、AI 图文、调研、组织）；`museoncli guide <task-id>` 给出该任务按顺序的命令、
必填参数、风险和注意事项；`museoncli guide --search <词>` 用用户自己的话（中英文都可）查任务和命令。
它在本地运行，不需要登录。同一份指南也以 [`guide.md`](docs/guide.md) 发布，并由 [`llms.txt`](docs/llms.txt) 索引。

升级前请阅读[迁移说明](docs/cli-2-migration.md)。HireAICreator 业务域已包含在这个未发布候选中。
后端能力和数据没有随命令面退役而删除；权限仍由后端按用户、组织角色和 Campaign 范围检查。

## 只有组织（1.0.0）

MuseOn 只有组织：访问权限由组织角色加 Campaign 范围决定。每个请求都用 `X-Organization-Id`
指向所选组织；单次调用其他组织时给命令加 `--organization-id <org>`。1.0.0 删除了 0.25 保留的工作区别名：

| 旧（0.25 及更早） | 新（1.0.0） |
| --- | --- |
| `museoncli workspace list` | `museoncli org list`（含 role、`campaign_scope`、`is_default`） |
| `museoncli workspace current` | `museoncli org current` |
| `museoncli workspace select --id <ws>` | `museoncli org select --id <organization-id>` 或 `--name <组织全名>` |
| 命令上的 `--workspace-id <ws>` | 去掉；单次跨组织调用用 `--organization-id <org>` |
| `--args-json` / `--args-file` 里的 `workspace_id` | 去掉 |
| 输出信封 `.workspace` | 输出信封 `.organization`（`{id, name}` 或 `null`） |

- `museoncli workspace ...` 与 `--workspace-id` 不再是有效命令或参数（usage error，退出码 2）；
  结构化输入里的 `workspace_id` 在发请求前就被拒绝。
- `agentic-campaign` 与 `hireaicreator` 在 1.0.0 保持不变：迁到组织之前仍保留弃用的 `--workspace-id`
  和输出信封的 `workspace` 键。
- Museon API 的纯组织路由上线后要求 CLI 1.0.0 及以上；更旧的 CLI 会收到 HTTP 426 `cli_outdated`
  和升级命令。完整变更见 [CHANGELOG](CHANGELOG.md#100)。

## 重要操作仍由你决定

- 调研和其他只读工作可以直接服务于当前任务。
- 创建、修改、排期、发布或删除内容时，Agent 必须遵守对应操作的确认要求。
- 重要操作执行前，Agent 会先说明具体要改变什么。
- 凭证保存在 Agent 所在的本地环境。Museon CLI 会优先使用系统凭据存储；只有
  无头环境无法使用系统凭据存储时，才会回退到权限为 `0600` 的本地文件。最终的
  权限判断始终由 Museon 服务端完成。

## 不通过 Agent 手动安装

如果你希望自己安装，请准备 Python 3.11+ 和 `uv`，然后安装 GitHub Release 中
固定版本的 wheel：

```bash
uv tool install "https://github.com/Museon-AI/museon-cli/releases/download/v3.13.0/museoncli-3.13.0-py3-none-any.whl"
```

安装成功后继续配置 Skills 和浏览器授权：

```bash
museoncli setup --agent codex
museoncli auth start
museoncli auth finish --wait
museoncli skills +list
museoncli whoami
```

Claude Code 和 Cursor 分别使用 `--agent claude-code`、`--agent cursor`；
`--agent auto` 会优先识别当前运行的 Agent；没有运行环境标记时，只会在唯一一个
已有的 Agent 目录中安装。如果检测到多个目录，请明确选择一个 Agent，或使用
`--agent all`。安装 Skills 后需要重启 Agent。完成授权后，`skills +list` 会列出当前组织可用的业务 Skill。`auth finish --wait` 默认等待授权最多
五分钟，可以通过 `--timeout` 调整。CLI 可以使用 `museoncli`，也可以使用更短的
别名 `museon`。

### 版本与升级

`museoncli version`（或 `museoncli --version`）显示当前版本、最新稳定版、安装方式和升级命令。
官方 `uv tool` 安装会在命令执行前自动升级；升级失败时命令仍用已安装版本执行，并在 JSON 的
`_notice.update` 里说明。也可以用 `museoncli upgrade` 立即升级，`museoncli upgrade --to X.Y.Z`
安装指定版本并固定（例如 CI），直到再运行一次不带参数的 `museoncli upgrade`。用 pip、pipx
等其他方式安装时 CLI 无法替换自己：每条命令的 JSON 都会带 `_notice.update`（含升级命令，
由 Agent 转告你），终端每天提示一行，`museoncli upgrade` 会给出要运行的命令。设置
`MUSEONCLI_UPDATE_CHECK=0` 也能保持已安装版本；源码环境和托管 runtime 由其维护方更新。

<details>
<summary><strong>参与 Museon CLI 开发</strong></summary>

[![CI](https://github.com/Museon-AI/museon-cli/actions/workflows/ci.yml/badge.svg)](https://github.com/Museon-AI/museon-cli/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-7C65C1)

```bash
uv sync --frozen --all-groups
uv run ruff check .
uv run pytest -q
uv run python scripts/gen_command_docs.py --check
uv run python scripts/gen_command_contract.py --check
uv build --wheel
uv run python scripts/verify_public_artifacts.py
```

命令定义位于 `museoncli/domains/`。修改命令后，需要重新生成文档和可移植的命令
契约：

```bash
uv run python scripts/gen_command_docs.py
uv run python scripts/gen_command_contract.py
```

</details>

参与贡献请阅读 [CONTRIBUTING.md](CONTRIBUTING.md) 和
[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)，版本变化记录在
[CHANGELOG.md](CHANGELOG.md)。安全问题请按照 [SECURITY.md](SECURITY.md) 私下报告。

## 开源协议

Museon CLI 使用 [Apache License 2.0](LICENSE) 开源。

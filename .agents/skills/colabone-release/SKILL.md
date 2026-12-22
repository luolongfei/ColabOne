---
name: colabone-release
description: >-
  Prepare, tag, publish, or resume ColabOne releases using a clean-worktree local
  preflight hard gate (tools/release_preflight.py: full offline checks, Playwright
  E2E, and WSL2 native Windows go test) followed by remote GitHub Actions
  (release.yml), enforcing automatic patch (+1) version bumping, manifest
  synchronization, bilingual (Chinese + English) annotated release notes, GitHub
  Actions tracking, same-version failure recovery, and GitHub Release artifact
  verification.
---

# ColabOne Release

## 项目级使用与路径

本 skill 随 ColabOne 仓库维护，入口是 `.agents/skills/colabone-release/SKILL.md`。拉取包含此目录的仓库后，Antigravity 与 Codex 会自动发现本 skill，无需复制到用户目录。

- `scripts/`、`references/` 和 `agents/` 相对于本 skill 目录；其余仓库路径与 shell 命令相对于 ColabOne 仓库根目录
- `scripts/prepare_release.py` 与 `scripts/github_actions.py` 根据自身位置定位仓库根目录，不依赖用户名、克隆路径或当前工作目录；可用 `--repo-root` 显式指定检出目录
- 发布说明默认写入操作系统临时目录（`colabone-vX.Y.Z-release-notes.md`），可用 `--notes-output` 指定路径；打标签时始终使用脚本实际输出的路径，不假设临时目录位置
- 必须先完成受版本控制的版本清单更新、轻量一致性核对与提交，再创建**附注标签**；`.github/workflows/release.yml` 会读取附注标签的标题和正文作为 GitHub Release 说明
- 在 WSL2/Linux 非交互式 shell 中执行命令与脚本前，先将 `$HOME/.local/bin` 放到 `PATH` 最前、将 `$HOME/.local/sysroot/usr/lib/x86_64-linux-gnu` 放到 `LD_LIBRARY_PATH` 最前，并重定向标准输入（`< /dev/null`）；不要在 Linux shell 中调用 Windows 的 `/mnt/c/.../node.exe` 或 `npx.cmd`

## 纯净 Worktree 本地预检硬门禁与同版本号直至成功原则

- **推标签前必须通过纯净 Worktree 本地预检硬门禁（消除远端首轮失败与失败邮件）**：
  - 每次准备发版（修改版本清单和打标签）之前，必须在提交好待发布代码后的 `HEAD` 上运行 `python3 tools/release_preflight.py`：
    1. **纯净临时 `git worktree` 隔离**：基于当前 `HEAD` 的精确提交 SHA 创建只读分离 worktree，100% 隔离本地未提交的并行改动，保证本地验证的字节与推送到 GitHub 的提交完全一致。
    2. **全量离线校验**：执行 `tools/install.py --check --scope full --pytest-reruns 1`（Python 字节码、嵌入式服务包、MyGo 绑定、图标、前端构建、本机与跨平台 `go vet`、Linux `go test`、全量 `pytest tests`、Vitest、纯 Go `--self-test`）。
    3. **本地 Playwright UI 回归 E2E**：当本次发布相对最新标签改动了 `frontend/`、`console/mygo.json`、`console/resources/` 或 CI/构建脚本（或传 `--scope all` / 首次发版）时，自动检查并同步匹配版本的 Chromium 浏览器，复用刚构建的 `dist` 并以 `CI=1` 参数运行全量 Playwright E2E。
    4. **WSL2 宿主机真机 Windows `go test`**：在具备 WSL Interop 的 WSL2 主机上，只要改动涉及 `console/`、`server/`、`common/`、`catalog/` 或发版脚本（或 `--scope all`），将轻量资产与交叉编译出的 `.test.exe` 暂存到 Windows 原生 NTFS 临时目录，在真实 Windows 内核上执行 `GOOS=windows go test ./...`。
    5. **按 `(head_sha, tree_sha)` 签发门禁凭证**：全部通过后写入 `.git/colabone-release-preflight.json`；`scripts/prepare_release.py` 在真实仓库中**默认强制校验证明**，只要缺失或提交发生变更就会直接阻断发版（禁止在常规发版中使用 `--skip-preflight`）。
  - 完成本地预检后，再运行 `prepare_release.py` 同步三处版本清单，并执行秒级版本与服务包一致性确认：
    1. 三处版本清单与目标标签一致性校验：`python3 tools/release_version.py --tag "v$VERSION"`
    2. 核对三处清单 `git diff`，确认没有混入无关改动
    3. 嵌入式远端服务包只读一致性校验：`python3 tools/sync_service_bundle.py --check`
  - 远端 `ci.yml` 仍保留作为最终跨平台认证与签名打包矩阵（整体约 4–5 分钟）：
    1. `verify (ubuntu-latest)`：运行 `tools/install.py --check --scope full`
    2. `e2e (ubuntu-latest, 1/3)`、`e2e (ubuntu-latest, 2/3)` 与 `e2e (ubuntu-latest, 3/3)`：在 Linux 上三分片并行跑全量 Playwright UI 回归
    3. `check (windows-latest)` 与 `check (macos-latest)`：运行 `tools/install.py --check --scope host` 及 `tools/package.py`（原生 `.exe`/`.dmg` 安装包、签名更新包与真机二进制 `--self-test`）
  - 常规发版通过本地 `tools/release_preflight.py` 后直接推送 `main` 与附注标签触发 `release.yml` 即可，不在打标签前额外触发一轮 `ci.yml`；仅当需要不打标签单独诊断某提交在远端全矩阵的表现时，才按需使用 `scripts/github_actions.py` 的 `dispatch --workflow ci.yml` 与 `preflight-status --require-green`。
- **同版本号直至发布成功原则（零空版本 / 零不可用版本）**：
  - 若远端 `release.yml` 仍因平台差异或遗漏缺陷失败，**绝不因为线上检测失败就将版本号 `+1` 另发新版本**。
  - 正确做法：读取远端失败日志定位根因，直接在 `main` 上修复问题（保持三处版本清单仍锁定为当前目标版本 `X.Y.Z`，不递增至下一版本号；并在本地复现验证通过），推送 `main`，删除该版本残留的失败/草稿/不完整 GitHub Release（如已创建）以及远端和本地的旧 `vX.Y.Z` 标签（`git push origin :refs/tags/vX.Y.Z`、`git tag -d vX.Y.Z`），在修复后的提交上重新创建附注标签 `vX.Y.Z` 并推送触发远端重新验证发布，直至同一个版本 `vX.Y.Z` 全部通过并可用。
- **继续已有发布（非源码故障）**：仅因外部网络/runner 抖动中断时，复用原标签与提交 SHA，不递增版本，不重新运行准备脚本、不重复提交。
- 推送标签前、推送标签后以及查询或恢复已有发布时，先读取 [references/github-actions.md](references/github-actions.md)。
- 发布前使用只读请求检查 GitHub Actions 访问能力；Git 可推送不代表 Actions API 可读写，不要通过重跑探测写权限。
- 优先使用已认证且可用的 `gh`；无 `gh` 或命令不适用时，使用 `scripts/github_actions.py`（仅依赖 Python 标准库，复用现有凭据，无需临时编写 API 脚本）。

## 版本选择规则

- **默认行为（未指定版本）**：每次发版默认将版本号最后一位（patch）`+1`：
  - 若仓库已有 `v*` 标签，取最新 SemVer 标签，校验源码版本清单与该标签完全一致后递增 patch（例如 `v0.1.1` 递增至 `0.1.2`）
  - 若仓库尚无 `v*` 标签，校验源码版本清单一致后直接从当前源码版本递增 patch（例如 `0.1.0` 递增至 `0.1.1`）
  - 若最新标签或当前版本为预发布版（如 `0.2.0-rc.1`），不自动猜测下一预发布号或正式号，停止并要求显式指定 `--version`
- **显式指定版本**：用户明确给出版本时（如 `0.2.0`、`v0.2.0`、`0.2.0-rc.1`），规范化可选 `v` 前缀，校验合法 SemVer、目标标签不存在、严格高于最新已有标签且不降级当前源码版本
- 在修改任何文件前只确定一次目标版本；版本清单、提交说明、发布说明、附注标签与推送全程使用同一版本
- 除非用户明确要求，否则绝不自行修改 major 或 minor

## 发布流程

1. **检查仓库与标签状态**
   - 同步远端标签：`git fetch --tags --prune origin`
   - 检查分支、工作区与最近标签：`git branch --show-current`、`git status --short`、`git tag --list 'v*' --sort=-v:refname | head -n 10`
   - 校验三处版本清单当前一致：`python3 tools/release_version.py --check`
   - 检查工作区全部未提交改动；不要将无关改动混入发布提交，**禁止**执行 `git add .` 或 `git add -A`
   - 若存在待发布的功能/修复改动，先按常规提交单独提交并推送到 `main`（此时不改版本号）
   - 查看自上次发布以来的提交以归纳用户可见变更：`git log <latest_tag>..HEAD --oneline`（首次发版时查看最近提交记录）
   - 按 [references/github-actions.md](references/github-actions.md) 做一次只读 Actions 权限探测
2. **运行纯净 Worktree 本地预检门禁（推标签前必做）**
   - 在提交好待发布代码后的 `HEAD` 上运行：
     `python3 tools/release_preflight.py < /dev/null`
   - 脚本会在独立临时 `git worktree` 中执行离线全量检查、按改动自动触发 Playwright E2E 与 WSL2 宿主机 Windows 原生 `go test`，通过后在 `.git/colabone-release-preflight.json` 写入与当前 `HEAD` 绑定的凭证；后续 `prepare_release.py` 会强制校验该凭证，未通过则自动阻断。
3. **准备发布版本与中英双语发布说明**
   - 可先加 `--dry-run` 预览解析出的目标版本、更新文件列表与中英双语发布说明，确认无误后再正式写入
   - 运行 `scripts/prepare_release.py`，**必须同时传入成对的中英文发布说明条目**：
     - 中文区块（上方）：`--added-zh` / `--changed-zh` / `--fixed-zh`（兼容 `--added` / `--changed` / `--fixed` 别名）
     - 英文区块（下方）：`--added-en` / `--changed-en` / `--fixed-en`
     - 未指定版本时省略 `--version`（默认最后一位 `+1`）
   - 脚本会强校验本地预检凭证（当前 `HEAD` 已通过 `tools/release_preflight.py`）以及双语完整性：任一有内容的分类都必须同时提供数量一致的中文与英文条目，否则拒绝写入；确认通过后原子更新 `console/mygo.json`、`frontend/package.json`、`frontend/package-lock.json`（含 `packages[""].version`），并生成附注标签用的中英双语发布说明文件（写入失败自动回滚）
   - 发布说明面向用户，简洁描述可见功能、体验改进或问题修复，不直接照搬内部实现细节或重构流水账；英文区块应使用自然地道的英文准确表达对应变更（避免生硬直译），便于国际用户直接阅读
4. **版本清单与服务包二次核对**
   - 使用与 CI 完全一致的校验器核对目标标签：`python3 tools/release_version.py --tag "v$VERSION"`
   - 核对 diff，确认三处版本文件仅包含预期版本变更（无任何无关代码变动）：
     `git diff -- console/mygo.json frontend/package.json frontend/package-lock.json`
   - 快速核对嵌入式远端服务包与 `server/`、`common/`、`catalog/` 字节级一致（如发现不同步，先单独同步提交并重跑预检后再发版）：
     `python3 tools/sync_service_bundle.py --check`
   - 详细检查项见 [references/release-checklist.md](references/release-checklist.md)
5. **提交、创建附注标签并推送触发远端发布**
   - 仅暂存受版本清单管理的文件：
     `git add console/mygo.json frontend/package.json frontend/package-lock.json`
   - 提交说明格式固定为：`chore: release X.Y.Z`
   - 将脚本输出的发布说明实际路径赋给 `RELEASE_NOTES_FILE`，创建附注标签并保留 Markdown 格式：
     `git tag -a "vX.Y.Z" -F "$RELEASE_NOTES_FILE" --cleanup=verbatim`
   - 核对标签指向提交及标签内容，再先推分支、后推标签：
     `git push origin main`
     `git push origin "vX.Y.Z"`
   - 注意：推送 `main` 不会自动触发 `ci.yml` 或 `release.yml`；推送 `v*` 标签后会自动触发 `.github/workflows/release.yml`（需配置仓库 Secret `MYGO_UPDATER_PRIVATE_KEY` 用于签名 MyGo 自动更新包与增量补丁；工作流会先校验标签与源码版本，再在远端调用 `ci.yml` 并行完成 `verify (ubuntu-latest)`、`e2e (ubuntu-latest, 1/3)`、`e2e (ubuntu-latest, 2/3)`、`e2e (ubuntu-latest, 3/3)`、`check (windows-latest)` 与 `check (macos-latest)`，将附注标签的中英双语发布说明自动注入 `update-*.json` 并在 GitHub Release 正文附加直链下载指引，生成 `SHA256SUMS.txt`，最后先以草稿模式上传产物并原子发布 GitHub Release）
6. **跟进远端 GitHub Actions 并验收 GitHub Release**
   - 按 workflow（`release.yml`）、`push` 事件、标签和提交 SHA 精确匹配本次运行，不拿仓库最新运行代替本次运行
   - 持续跟踪运行与各任务状态（`Validate release metadata`、`verify (ubuntu-latest)`、`e2e (ubuntu-latest, 1/3)`、`e2e (ubuntu-latest, 2/3)`、`e2e (ubuntu-latest, 3/3)`、`check (windows-latest)`、`check (macos-latest)`、`Publish GitHub Release`）
   - 若任务失败，读取对应尝试的失败日志并先定位根因：
     - 若属外部环境/网络抖动等非源码原因且已确认恢复，允许对已授权的同标签同 SHA 自动执行一次 `rerun-failed`；同因再次失败则停止重跑并报告阻塞
     - 若属源码、测试或构建缺陷，不能靠直接重跑旧提交解决，也**绝不因为线上检测失败就将版本号 `+1` 另发新版本**：直接在 `main` 上修复问题（保持版本清单仍锁定为当前目标版本 `X.Y.Z`，本地仅按需做定向复现验证，无需重跑全套本地预检），推送 `main`、删除该版本残留的失败/草稿/不完整 GitHub Release（如有）以及远端和本地的旧 `vX.Y.Z` 标签（`git push origin :refs/tags/vX.Y.Z`、`git tag -d vX.Y.Z`），重新对修复后的提交创建附注标签 `vX.Y.Z` 并推送触发远端重新发布，直至同一个版本全部检查通过且产物完整可用
   - 工作流完成后，使用 `gh release view "v$VERSION"` 或 `scripts/github_actions.py release --tag "v$VERSION"` 核实 GitHub Release 已创建且非草稿、预发布标记正确、中英双语发布说明（上方中文、下方英文）已完整写入，且 7 个必选附件齐全且非空：
     - `ColabOne-<version>-windows-x64-setup.exe`
     - `ColabOne-<version>-macos-arm64.dmg`
     - `colabone-<version>-windows-amd64.tar.gz`
     - `colabone-<version>-darwin-arm64.tar.gz`
     - `update-windows-amd64.json`
     - `update-darwin-arm64.json`
     - `SHA256SUMS.txt`（以及前序版本存在时的 `.delta` 增量补丁）
   - 汇报时附带 Actions 运行链接、GitHub Release 链接及产物验收结果；如有部分失败、等待或未核实项需明确说明

## 发布说明格式

发布说明必须为**中英双语**，拆分为上下两个独立区块（**最上方是中文区块，下方是英文区块**），中间以水平分隔线（`---`）隔开，**不额外添加“中文 / English”之类的语言总标题**，让中英文用户都能直接阅读：

- 第一行固定为 `ColabOne vX.Y.Z`（作为附注标签标题）
- 空一行后直接输出上方中文区块，按固定顺序仅输出有内容的二级标题：`## 新增功能`、`## 修改点`、`## 修复的 bug`
- 空一行后输出水平分隔线 `---`
- 空一行后直接输出下方英文区块，按固定顺序仅输出有内容的二级标题：`## New Features`、`## Changes`、`## Bug Fixes`
- 每类下用 `- ` 列表记录，每行一句、简洁清晰，且中英文各分类的条目一一对应、语义一致（英文区块采用自然地道的英文表达，不生硬机翻）

渲染模板示例：

```markdown
ColabOne vX.Y.Z

## 新增功能
- 支持新功能示例

## 修改点
- 优化交互体验示例

## 修复的 bug
- 修复已知问题示例

---

## New Features
- Add example new feature

## Changes
- Improve example user experience

## Bug Fixes
- Fix example known issue
```

## 常用命令

在仓库根目录执行（WSL2/Linux shell 建议先设置 `PATH` 与 `LD_LIBRARY_PATH` 并重定向 `< /dev/null`）：

```bash
export PATH="$HOME/.local/bin:$PATH"
export LD_LIBRARY_PATH="$HOME/.local/sysroot/usr/lib/x86_64-linux-gnu:${LD_LIBRARY_PATH:-}"
PYTHON_BIN=$([ -x .venv/bin/python ] && printf '%s' .venv/bin/python || command -v python3)

# 1. 在纯净临时 worktree 上执行本地发版预检硬门禁（签发 HEAD 凭证）
"$PYTHON_BIN" tools/release_preflight.py < /dev/null

# 2. 预览下一版本（默认最后一位 +1，不改文件）
"$PYTHON_BIN" .agents/skills/colabone-release/scripts/prepare_release.py \
  --dry-run \
  --added-zh '支持新功能示例' \
  --changed-zh '优化交互体验示例' \
  --fixed-zh '修复已知问题示例' \
  --added-en 'Add example new feature' \
  --changed-en 'Improve example user experience' \
  --fixed-en 'Fix example known issue' < /dev/null

# 3. 正式准备发布（默认最后一位 +1，自动强校验第 1 步生成的本地预检凭证）
"$PYTHON_BIN" .agents/skills/colabone-release/scripts/prepare_release.py \
  --added-zh '支持新功能示例' \
  --changed-zh '优化交互体验示例' \
  --fixed-zh '修复已知问题示例' \
  --added-en 'Add example new feature' \
  --changed-en 'Improve example user experience' \
  --fixed-en 'Fix example known issue' < /dev/null

# 4. 二次核对版本清单与嵌入式服务包一致性
"$PYTHON_BIN" tools/release_version.py --tag "v0.1.1" < /dev/null
git diff -- console/mygo.json frontend/package.json frontend/package-lock.json
"$PYTHON_BIN" tools/sync_service_bundle.py --check < /dev/null

# 5. 提交、打附注标签并推送触发远端 release.yml（RELEASE_NOTES_FILE 使用准备脚本实际输出的路径）
git add console/mygo.json frontend/package.json frontend/package-lock.json
git commit -m "chore: release 0.1.1"
git tag -a v0.1.1 -F "$RELEASE_NOTES_FILE" --cleanup=verbatim
git push origin main
git push origin v0.1.1

# （可选）仅在显式需要不打标签的远端全矩阵诊断时，再手动触发 ci.yml：
PREFLIGHT_SHA=$(git rev-parse HEAD)
"$PYTHON_BIN" .agents/skills/colabone-release/scripts/github_actions.py dispatch \
  --workflow ci.yml --ref main --sha "$PREFLIGHT_SHA" < /dev/null
"$PYTHON_BIN" .agents/skills/colabone-release/scripts/github_actions.py preflight-status \
  --branch main --sha "$PREFLIGHT_SHA" --require-green < /dev/null
```

## 参考

- 详细文件映射、校验约束与回滚说明：[references/release-checklist.md](references/release-checklist.md)
- GitHub Actions 凭据、轮询、日志读取、失败重跑与 Release 验收：[references/github-actions.md](references/github-actions.md)

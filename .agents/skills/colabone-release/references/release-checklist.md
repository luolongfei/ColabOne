# ColabOne 发布检查清单

## 文件映射

以下路径均相对于 ColabOne 仓库根目录：

- `console/mygo.json`：桌面端应用清单，`version` 字段同时被 `console/splash.go` 嵌入到 Go 二进制、`frontend/vite.config.ts` 注入为 `__COLABONE_APP_VERSION__`、以及 `tools/package.py` 用作安装包文件名版本
- `frontend/package.json`：前端包清单，`version` 字段与 `console/mygo.json` 保持同步
- `frontend/package-lock.json`：npm 锁文件，顶层 `version` 与 `packages[""].version` 均与 `console/mygo.json` 保持同步
- `tools/release_version.py`：CI 与本地共用的版本清单校验/更新工具（`--check`、`--tag`、`--set`）
- `tools/release_preflight.py`：纯净临时 `git worktree` 本地预检门禁（执行离线全量检查、按改动自动跑全量 Playwright E2E 与 WSL2 宿主机 Windows 原生 `go test`，通过后在 `.git/colabone-release-preflight.json` 签发与 `(head_sha, tree_sha)` 绑定的通过凭证）
- `tools/sync_service_bundle.py`：嵌入式远端服务包同步与只读一致性校验工具
- `tools/install.py`：离线检查入口，支持 `--scope full`（默认，用于开发自测和远端 `ubuntu-latest`：涵盖 Python 字节码编译、嵌入式服务包校验、`mygo generate` 绑定校验、图标校验、前端构建、本机与跨平台 `go vet`、`go test`、全量 `pytest tests`、`vitest` 与纯 Go `--self-test`，加 `--with-e2e` 时追加 Playwright）以及 `--scope host`（用于远端 `windows-latest` 与 `macos-latest`：仅运行嵌入式服务包校验、本机 `go vet`、`go test` 与主机打包/发版契约 `pytest`）
- `tools/package.py`：原生安装包构建与敏感信息审计脚本，在 CI 中分别产出 `ColabOne-<version>-windows-x64-setup.exe` 与 `ColabOne-<version>-macos-arm64.dmg`（以及 MyGo 签名自动更新产物），并对构建出的原生二进制执行 `--self-test`
- `.github/workflows/ci.yml`：仅响应 `workflow_dispatch`（支持可选 `inputs.ref` 锁定精确提交 SHA）与 `workflow_call`，按运行环境并行执行 `verify (ubuntu-latest)`、三分片 `e2e (ubuntu-latest, 1/3)` / `2/3` / `3/3`，以及 `check (windows-latest)` 和 `check (macos-latest)` 并上传双平台安装包与更新包 artifact
- `.github/workflows/release.yml`：响应 `v*` 标签推送与手动 `workflow_dispatch`；依次校验标签与提交、校验三处源码版本、调用 `ci.yml` 完成全量远端验证与双平台原生安装包构建、生成带下载指引的 Release 说明与 `SHA256SUMS.txt` 并创建/更新 GitHub Release
- `.agents/skills/colabone-release/scripts/prepare_release.py`：发布准备脚本，默认强制校验当前 `HEAD` 的本地预检凭证（由 `tools/release_preflight.py` 签发），默认将最后一位（patch）`+1`，原子更新三处版本清单并输出中英双语（上方中文区块、下方英文区块）附注标签发布说明
- `.agents/skills/colabone-release/scripts/github_actions.py`：GitHub Actions 远端全矩阵预检触发（`dispatch`）、预检状态门禁（`preflight-status`）、查询、日志下载、安全重跑失败任务与 GitHub Release 产物验收脚本
- `tests/test_release_workflow.py` 与 `tests/test_colabone_release_skill.py`：覆盖版本脚本、CI/Release 工作流契约、发布准备脚本及 Actions 客户端的离线单元测试

## 版本行为

- **默认策略**：未传 `--version` 时，总是将版本号最后一位（patch）`+1`：
  - 已有 `v*` 标签时：取最高 SemVer 标签，校验三处源码清单均等于该标签版本，然后递增 patch（如 `v0.1.1` 递增至 `0.1.2`）
  - 尚无 `v*` 标签时：校验三处源码清单一致，直接对当前源码版本递增 patch（如 `0.1.0` 递增至 `0.1.1`）
  - 最新版本为预发布版（如 `0.2.0-rc.1`）时：拒绝自动推断，要求显式提供 `--version`
- **显式指定版本**：支持 `MAJOR.MINOR.PATCH` 或 `MAJOR.MINOR.PATCH-prerelease`（可选 `v` 前缀）；拒绝前导零、已存在标签、旧于/等于最新已有标签的版本以及降级当前源码版本
- `console/splash.go`、`frontend/src/colabOneVersion.ts` 与 `tools/release_version.py` 中的 `0.1.0` 常量仅作兜底默认值；`server/app.py` 的 `/health` 接口版本契约不属于发版清单，不要改动

## 准备失败后的恢复

`prepare_release.py` 会先在同目录写出临时文件并 `fsync`，替换前备份原文件；任意一步失败时按逆序自动回滚已替换文件。若极端情况下回滚本身失败，报错信息会列出受影响文件及保留的备份副本路径：先解除文件占用或权限问题，用备份还原并运行 `python3 tools/release_version.py --check` 确认一致后，再重新执行发布准备。

## 发版前纯净 Worktree 本地预检硬门禁

推标签前必须在纯净临时 `git worktree` 中完成本地预检，将远端 CI 中可本地复现的测试（全量离线检查、Playwright UI E2E、WSL2 宿主机 Windows 原生 `go test`）全部拦截在推 tag 之前。WSL2/Linux 环境下请始终设置 `PATH`、`LD_LIBRARY_PATH` 并重定向 `< /dev/null`：

```bash
export PATH="$HOME/.local/bin:$PATH"
export LD_LIBRARY_PATH="$HOME/.local/sysroot/usr/lib/x86_64-linux-gnu:${LD_LIBRARY_PATH:-}"
PYTHON_BIN=$([ -x .venv/bin/python ] && printf '%s' .venv/bin/python || command -v python3)

# 1. 在纯净临时 worktree 中执行本地预检硬门禁（通过后签发 .git/colabone-release-preflight.json）
"$PYTHON_BIN" tools/release_preflight.py < /dev/null

# 2. prepare_release.py 更新三处版本清单后，核对版本与 diff（无无关业务代码改动）
"$PYTHON_BIN" tools/release_version.py --tag "v$VERSION" < /dev/null
git diff -- console/mygo.json frontend/package.json frontend/package-lock.json

# 3. 快速只读校验嵌入式远端服务包字节级一致（< 1 秒）
"$PYTHON_BIN" tools/sync_service_bundle.py --check < /dev/null
```

若第 3 步提示嵌入式服务包不同步，先运行 `python3 tools/sync_service_bundle.py` 并单独提交同步变更（不要混入三处版本清单），重新通过 `tools/release_preflight.py` 后再进入准备与打标阶段。

## 附注标签与推送

必须使用附注标签，因为 `.github/workflows/release.yml` 读取 `%(contents:subject)` 与 `%(contents:body)` 作为 GitHub Release 说明。将脚本实际输出的发布说明路径赋给 `RELEASE_NOTES_FILE`：

```bash
git add console/mygo.json frontend/package.json frontend/package-lock.json
git commit -m "chore: release $VERSION"
git tag -a "v$VERSION" -F "$RELEASE_NOTES_FILE" --cleanup=verbatim

# 核对标签指向与双语渲染正文（确认上方中文区块、中间 ---、下方英文区块）
git rev-parse "v${VERSION}^{commit}"
git for-each-ref --format='--- SUBJECT ---%0a%(contents:subject)%0a--- BODY ---%0a%(contents:body)' "refs/tags/v${VERSION}"

# 先推分支，再推标签
git push origin main
git push origin "v$VERSION"
```

## 推送后的验收

- 按 [references/github-actions.md](github-actions.md) 持续跟踪 `.github/workflows/release.yml` 对应标签和提交 SHA 的运行结果
- 全部阶段均需成功：`Validate release metadata`、`verify (ubuntu-latest)`、`e2e (ubuntu-latest, 1/3)`、`e2e (ubuntu-latest, 2/3)`、`e2e (ubuntu-latest, 3/3)`、`check (windows-latest)`、`check (macos-latest)`、`Publish GitHub Release`
- 最终核实 GitHub Release 非草稿、预发布标记与标签一致、中英双语发布说明（上方中文区块、下方英文区块）完整写入，且包含完整且非空的 7 个必选附件：
  - `ColabOne-<version>-windows-x64-setup.exe`
  - `ColabOne-<version>-macos-arm64.dmg`
  - `colabone-<version>-windows-amd64.tar.gz`
  - `colabone-<version>-darwin-arm64.tar.gz`
  - `update-windows-amd64.json`
  - `update-darwin-arm64.json`
  - `SHA256SUMS.txt`（以及如有前序签名版本时的 `.delta` 增量补丁）
- 推送标签本身不代表发布完成；只有工作流全部成功且 Release 附件验收通过后，才报告发布完成
- 若发布构建或线上检测失败，**绝不递增版本号跳过失败版本**：在 `main` 上持续修复问题（保持版本清单仍为目标版本 `X.Y.Z`，本地仅按需做定向复现验证），推送 `main` 并删除已生成的失败、草稿或不完整旧 Release（如有）及远端/本地旧标签 `vX.Y.Z`，重新创建附注标签 `vX.Y.Z` 并推送触发远端 `release.yml` 重新验证发布，直至同一版本号完整可用、不留空版本

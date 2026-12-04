# HexALLinOnePack

从 [hexaddons](https://github.com/SamsTheNerd/hexaddons) 自动聚合 **咒法学（Hex Casting）** 附属模组，解析 Modrinth / CurseForge / GitHub Releases 依赖，并生成符合 Modrinth 规范的 `.mrpack` 整合包及可读模组清单。

## 环境要求

- Python **3.10+**
- 可选：`java`（仅 `server-test` 冒烟测试需要）
- 可选 API Token（提高限额与 CF 回退）：
  - `CURSEFORGE_API_KEY` — [CurseForge for Studios](https://console.curseforge.com/) API Key
  - `GITHUB_TOKEN` 或 `GH_TOKEN` — GitHub API（拉取 Release 资产）

## 安装

```bash
pip install -e .
```

## 配置

默认配置见 [`config.default.yaml`](config.default.yaml)。可在仓库根目录创建 `config.yaml` 覆盖任意字段。

| 配置项 | 说明 |
| --- | --- |
| `blacklist` | 按 Mod ID / Slug / hexaddons 名称屏蔽模组 |
| `blocked_versions` | 按 Slug 排除指定版本号 |
| `server_blacklist` | 默认服务端不兼容模组（冒烟测试后维护） |
| `source_priority` | 源优先级，默认 `mr → cf → gh` |
| `hexaddons.include_interop` | 是否纳入 hexaddons 中的 interoperability 条目 |

## CLI 用法

```bash
# 构建 Fabric 1.20.1 整合包（索引外链，体积小）
hexpack build --loader fabric

# 将 JAR 打入 overrides/，并生成 CurseForge 兼容 manifest.zip
hexpack build --loader fabric --bundle-jars --curseforge-zip

# 解析时排除客户端专属（Modrinth env.server=unsupported）
hexpack build --loader fabric --server-safe

# Forge 版本
hexpack build --loader forge

# 对 .mrpack 做 Fabric 服务端冒烟测试
hexpack build --loader fabric --server-safe
hexpack server-test dist/hex-casting-all-in-one-fabric-1.0.0.mrpack --clean
```

产物输出到 `dist/`：

- `hex-casting-all-in-one-<loader>-<version>.mrpack`
- `MODLIST_<LOADER>.md`
- 可选：`hex-casting-all-in-one-<loader>-<version>.zip`（CurseForge 导入辅助）

## BMCL 与国内镜像

构建工具集成 [BMCLAPI](https://bmclapidoc.bangbang93.com/)（默认 `https://bmclapi2.bangbang93.com`），在官方源失败时按文档规则重写下载地址，覆盖：

- Mojang 版本/服务端、`libraries.minecraft.net`
- Fabric：`meta.fabricmc.net`、`maven.fabricmc.net`（含 Fabric Installer）
- Forge / NeoForge Maven 等

BMCL **不**提供 Modrinth/CurseForge 元数据 API。`config.default.yaml` 中 `mirrors.mod_platform` 可在 `api.modrinth.com` / `api.curseforge.com` 不可达时回退到兼容镜像（默认 MCIM），CDN 下载同样会尝试镜像。可在 `config.yaml` 中关闭或替换。

服务端冒烟测试默认接受 EULA（`server_test.accept_eula: true`）。

## 依赖解析说明

1. 拉取 `hexaddons.json`，按加载器 / 版本 / 类型过滤。
2. 对每个附属按 `source_priority` 解析最佳 compatible 版本。
3. 基于 Modrinth `required` 依赖 **BFS 递归** 展开，去重并按黑名单跳过。
4. 校验 `license` 元数据；不允许再分发的模组写入 `MODLIST`「Skipped」并在日志中标记。
5. `version_promote_slugs` 将核心库（如 `fabric-api`、`hex-casting`、`patchouli`）升到当前 MC 版本下的最新兼容版；可选 `jar_scan_dependencies` 从 `fabric.mod.json` 补全 depends。
6. `license_allow_slugs` 可按 slug 放行 Patchouli（`CC-BY-NC-SA-3.0`）等经 Modrinth 分发的依赖。

HTTP 请求使用指数退避重试，响应缓存在 `.cache/hexallinonepack/`。

## GitHub Actions / Release

| 工作流 | 何时运行 | 耗时 |
| --- | --- | --- |
| [`ci.yml`](.github/workflows/ci.yml) | 每次 push/PR 到 `main` | ~1 分钟（仅安装 + CLI 冒烟） |
| [`build-release.yml`](.github/workflows/build-release.yml) | **仅** `v*` 标签或手动 `workflow_dispatch` | 数十分钟（完整 `hexpack build`） |

**不要在每次 PR 上跑全量整合包解析**（会反复请求 Modrinth、极耗 Actions 分钟）。需要产物时：

1. 打标签 `v1.0.0` 推送，或  
2. 在 Actions 页手动运行 **Build modpacks (release)**。

Release 构建使用 `config.ci.yaml` 覆盖项（关闭 JAR 扫描）。本地完整构建照旧：`hexpack build --loader fabric --server-safe`。

在仓库 Settings → Secrets 中配置 `CURSEFORGE_API_KEY`（可选）。

## 服务端开箱配置

`config.default.yaml` 中的 `server_blacklist` 根据云端冒烟测试维护，用于排除 VR/调试类客户端模组等。若启动失败，请查看 `sandbox/fabric-server/smoke-test-output.log` 与 `suggested-blacklist.json`，将条目合并进 `config.yaml`。

## 英文文档

See [README_EN.md](README_EN.md).
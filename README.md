# Muse Launcher Plugins Registry

[Muse Launcher](https://github.com/seekstars306/muse-launcher) 官方扩展插件商店索引仓库（**纯目录 Registry + 审核发版模式**）。

主程序保持极致轻量（不包含任何内置游戏或扩展资源），本仓库也**不存放任何插件源码或 `.zip` 安装包**——每个插件都在各自独立的 GitHub 仓库开发并通过 GitHub Releases 发版，开发者之间**完全零同步、零冲突**；本仓库仅维护一插件一文件的 `registry/<id>.json`，经自动化校验与维护者审核合并后自动生成客户端消费的 `index.json`。

## 客户端在线目录地址

Muse Launcher 默认内置以下清单地址（打开 App 抽屉 → **扩展插件** → **在线插件库** 即可一键安装与更新）：

```text
https://raw.githubusercontent.com/seekstars306/muse-launcher-plugins/main/index.json
```

## 已上架插件

| ID | 名称 | 平台 | 版本 | 独立仓库 | 简介 |
| --- | --- | --- | --- | --- | --- |
| `hadal-rescue` | 海沟 3800 · 铁肺盲航 | `mobile`（仅手机） | `0.3.5` | [muse-plugin-hadal-rescue](https://github.com/seekstars306/muse-plugin-hadal-rescue) | 《Iron Lung》式 7 分钟深海盲航 × Muse AI 领航求生。 |
| `night-watch` | 深夜门禁 · 3号值班室 | `multi`（PC / 手机） | `1.0.1` | [muse-plugin-night-watch](https://github.com/seekstars306/muse-plugin-night-watch) | 硬核雨夜值班室伪人甄别游戏：随机住户、微瑕文书、动态暴雨、镜头出示实物与延迟揭晓。 |

## 仓库结构

```text
muse-launcher-plugins/
├── registry/
│   ├── hadal-rescue.json       # 一插件一文件：仅指向该插件仓库的不可变 GitHub Release
│   └── night-watch.json        # 多人同时提 PR 互不冲突
├── index.json                  # 禁止手改！PR 审核合并后由 GitHub Actions 自动聚合生成
├── scripts/
│   └── verify_registry.py      # 远程下载 Release zip，强校验 SHA-256、路径安全、manifest 一致性与 JS 语法
└── .github/
    ├── PULL_REQUEST_TEMPLATE.md
    └── workflows/
        ├── verify-pr.yml       # PR 自动审核：禁止改 index.json + 远程拉包强校验 + 输出审计表
        └── publish-index.yml   # 合并进 main 后自动重新校验并提交最新的 index.json
```

## 第三方开发者上架 / 发版流程（审核发版模式）

1. **创建你的独立插件仓库**  
   直接点击官方模板仓库 [**seekstars306/muse-plugin-template**](https://github.com/seekstars306/muse-plugin-template) 的 **Use this template** 创建自己的独立仓库（自带本地浏览器模拟器 `dev-harness.html` 与自动发版 Workflow），完全无需拉取其他插件代码。
2. **在自己的仓库打 Tag 发版**  
   修改 `manifest.json` 版本号并推送同版本标签（如 `git tag v1.0.0 && git push origin v1.0.0`），模板自带的 Action 会自动构建确定性 `.zip`、发布 GitHub Release，并在 Release 说明中直接输出对应的 `registry/<id>.json` 内容。
3. **向本仓库提交审核 PR**  
   Fork 本仓库，**仅新增或更新 `registry/<你的插件id>.json`**（不要改动 `index.json`）并提交 PR：
   - `verify-pr.yml` 会自动从你的 GitHub Release 下载 `.zip`，校验 `downloadUrl` 归属、`sizeBytes`、`SHA-256`、Zip 路径安全、`manifest.json` 逐字段一致性、权限白名单及内联 JS 语法，并在 Action Summary 生成审核清单；
   - 维护者审核通过并点击 **Merge** 后，`publish-index.yml` 会自动聚合生成最新的 `index.json`，全球客户端即刻可一键在线安装/更新。

## 🙏 致谢与相关链接

特别感谢 **[LINUX DO](https://linux.do/)** 社区以及各位佬友在插件生态构想、测试与反馈中给予的大力支持！

- [LINUX DO](https://linux.do/) — 交流、讨论与反馈社区
- [Muse Launcher for Android](https://github.com/seekstars306/muse-launcher) — Android 版客户端
- [Muse Launcher for Windows](https://github.com/seekstars306/muse-launcher-windows) — Windows 桌面版客户端
- [Muse Launcher for iOS](https://github.com/seekstars306/muse-launcher-ios) — iOS / iPadOS 原生客户端
- [Muse Launcher Plugin Template](https://github.com/seekstars306/muse-plugin-template) — 官方插件开发模板仓库

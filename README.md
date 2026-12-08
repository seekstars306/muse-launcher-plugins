# Muse Launcher Plugins

[Muse Launcher](https://github.com/seekstars306/muse-launcher) 的独立官方扩展插件仓库。  
主程序保持极致轻量（不包含任何内置游戏或扩展资源），所有扩展插件均通过本仓库按需在线下载或离线 `.zip` 导入，并支持 Android / 后续桌面端共用同一套 `MusePluginHost`（`bridgeVersion: 1`）协议。

## 在线插件目录地址

Muse Launcher 默认内置以下在线目录清单（打开 App 抽屉 → **扩展插件** → **在线插件库** 即可一键安装与更新）：

```text
https://raw.githubusercontent.com/seekstars306/muse-launcher-plugins/main/index.json
```

## 已收录插件

| ID | 名称 | 平台 | 版本 | 简介 |
| --- | --- | --- | --- | --- |
| `hadal-rescue` | 海沟 3800 · 铁肺盲航 | `mobile`（手机适配） | `0.3.0` | 纯正《Iron Lung》式 7 分钟深海盲航 × Muse AI 领航求生：驾驶舵台 / 船尾相机与无标纸图 / 舱壁机电箱三工位割裂切换、惯性推杆、游荡深海未知实体，以及由 Muse 主动下发坐标、指导多步排障与解锁上浮。 |
| `night-watch` | 深夜门禁 · 3号值班室 | `multi`（多平台） | `1.0.0` | 硬核雨夜保安室伪人甄别游戏：程序化全楼随机住户、微瑕文书核验、动态暴雨与三档淋湿、对话触发实物出示、内线座机与延迟揭晓，由你的 Muse 账号实时驱动角色盘问。 |

## 目录结构

```text
muse-launcher-plugins/
├── index.json                  # 客户端拉取的在线商店清单（含 downloadUrl 与 sha256）
├── plugins/
│   └── <plugin-id>/            # 单个插件源码目录
│       ├── manifest.json       # 插件元信息与权限声明
│       └── index.html          # 插件入口（纯离线自包含 Web 应用）
├── dist/
│   ├── <id>-v<ver>.zip         # 确定性构建的插件安装包
│   └── <id>-v<ver>.zip.sha256  # SHA-256 校验文件
└── scripts/
    └── build_catalog.py        # 校验 manifest/JS 语法、打包 zip、刷新 index.json
```

## 本地打包与发布流程

修改或新增 `plugins/<plugin-id>/` 下的源码后，执行：

```bash
python3 scripts/build_catalog.py
```

脚本会自动完成：
1. 校验每个插件的 `manifest.json`（ID 规则、安全入口路径、权限白名单）与内联 JS 语法；
2. 生成确定性打包的 `dist/<id>-v<version>.zip` 与 `.sha256` 文件；
3. 自动重写根目录的 `index.json`（含精确 `sizeBytes` 与 `sha256`）。

提交并推送到 `main` 分支后，客户端即可直接拉取并一键在线更新。

## Bridge v1 宿主接口简明规范

插件运行在主程序隔离沙箱 WebView（`https://plugin-<id>.muse.local/`）中，禁止直接访问外网，按 `manifest.json` 声明的权限通过 `window.MusePluginHost` 与宿主交互：

- `MusePluginHost.getContext()`：同步获取当前燃料模式（`live` / `demo`）、账号名与登录状态；
- `MusePluginHost.sendTurn(prompt, { newChat, stopMarker, onChunk })`（需 `muse.fuel` 权限）：调用用户选定的 Muse 账号完成一轮对话并流式回传文本；
- `MusePluginHost.storage.get(key) / set(key, val) / remove(key) / clear()`（需 `storage` 权限）：独立持久化存档；
- `MusePluginHost.stt.isAvailable() / start(callbacks) / stop()`（需 `stt` 权限）：原生语音听写输入；
- `MusePluginHost.tts.*`（需 `tts` 权限）：标准系统语音播报接口。

## 插件发布审核申请

- **插件 ID**：`<!-- 例如：night-watch -->`
- **发布版本**：`<!-- 例如：v1.0.1 -->`
- **插件源码仓库**：`<!-- 例如：https://github.com/owner/repo -->`
- **GitHub Release 链接**：`<!-- 例如：https://github.com/owner/repo/releases/tag/v1.0.1 -->`
- **更新说明**：
  - 

### 提交前自检（请勾选）
- [ ] 已在独立插件仓库推送与 `manifest.json` 一致的 `vX.Y.Z` 标签并成功生成 GitHub Release（含 `.zip` 资产）
- [ ] 本次 PR **仅新增或修改** `registry/<plugin-id>.json`，**未手动修改**根目录 `index.json`
- [ ] 插件遵循沙箱规范，未声明多余权限，且已在本地或真机测试通过

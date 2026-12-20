# Agent 使用说明 · B29 专属速查

先读总仓的[通用 Agent 使用说明](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.md)（[English](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.en.md)）。确认用户需要 **2019 年日服 V2.9 中文离线版**，核对已有材料和设备的 32 位 ARM 或 x86 兼容性。开发约定见 [AGENTS.md](../AGENTS.md)。

1. 从[总仓](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases/tag/v1.1.1)取得 Windows x64 底座，已有兼容版本可沿用。升级前备份 `user-data`。
2. 下载 [B29 V0.3.0](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/tag/v0.3.0) 的主包和补充包，按同页校验表验证两份文件。仅向底座导入 Builder-Main，Supplements 在 B29 界面选择。旧版补充包无法沿用。
3. 请用户提供日服 2.9 APK、日服原始 190 OBB、国服 2.9 外置 files 目录。文件名与目录层级见 [README](../README.md#build)。手机选 A32，模拟器选 X86。
4. 构建后核对 `receipt.json`，安装对应架构的 APK，在启动页导入同次构建的 `client-resources.zip`。覆盖升级也需重新导入资源包。更换签名前先导出存档，卸载和覆盖个人数据前须确认授权。协议由用户自行处理。
5. 排查时保留版本、输入摘要和脱敏错误信息。不要上传原档、私钥、口令、设备标识或原始客户端。

# B29 协作开发约定

面向 2019 年日服 Android V2.9。协助用户构建或游玩时，请先读[总仓通用指南](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.md)及 [B29 速查](docs/agent-guide.md)。修改代码前请读 [README](README.md)、[源码说明](docs/source.md)与[已知限制](docs/KNOWN_ISSUES.md)。

- 使用 `BH-LOCRENASCI-main`、`host_api 1` 和现有 `bh2019` 配置边界，一次构建 `armeabi-v7a` 与 `x86` 两份 APK，共用资源 ZIP。主包变更优先在本仓实现，保持通用底座与其他版本独立。
- 原始游戏、补充素材、测试存档、设备日志、签名和工作目录仅在本地保留。主包与 Supplements 分开交付。运行时采用清单，不加入生成或校验脚本。
- 服务端修改需验证失败响应、重复请求、重启和存档迁移。无法确认的线上规则注明离线假设。变更构建链后复核主包导入、签名、资源摘要和实际安装范围。
- 使用 `vX.Y.Z` 标签与 `B29-VX.Y.Z` 标题。中英文发布稿注明用户可见的变化和实测边界，区分新增、尝试恢复和已知限制。先准备草稿，发布或变更仓库可见性需得到维护者确认。

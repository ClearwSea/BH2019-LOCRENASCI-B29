# 已知限制与排查 / Known limitations

| 情况 | 建议 |
| --- | --- |
| 无法安装 | 检查 Android 7.0+ 与 32 位 ARM 兼容性。核对旧包签名，先导出存档，勿直接卸载。 |
| 底座导入失败 | 仅导入 Builder-Main，使用 1.1.1 或兼容版本。不要导入 Supplements 或 GitHub 源码压缩包。 |
| 输入缺失或摘要不符 | 检查日服 190 原始 OBB、国服目录层级、两个发布附件的 SHA-256。勿混用不同来源的修改包。 |
| 路径过长或空间不足 | 将底座移至短路径。输入框支持粘贴。临时盘和输出盘都需要可用空间。输出目录已存在时请换到空目录。 |
| 资源导入异常 | 使用同次构建的 APK 和完整的 client-resources.zip，检查手机空间和文件读取权限。 |
| 月签看起来已勾选 | 此前日期会提前显示勾选，点击领取才会按当期规则合并发放。满仓部分可暂存。 |
| 历史主题为静态图 | 部分主题只提供静态图，动态资源不可用时也会回退。 |

实测覆盖不同轮次，包含 ARMv7 真机原档启动、干净安装与首次导入、换档、签到、补给和部分关卡。最终发布附件清理了模板来源路径并重新构建，未对这一字节版本重新执行整套真机流程。在线排行、活动时序和部分养成规则采用本地模拟。

**English** · Check ARM32 compatibility, signing identity, free space, input hashes and matching APK/resource pairs. Use a short base path. Some banners are static. Earlier days may appear checked before you collect catch-up rewards. Device checks span several builds. The rebuilt release with sanitized provenance metadata was verified on desktop. Online rankings and some schedules and progression rules are simulated.

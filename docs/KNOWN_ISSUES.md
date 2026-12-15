# 已知限制与排查 / Known limitations

| 情况 | 建议 |
| --- | --- |
| 无法安装 | 检查 Android 7.0+ 与 32 位 ARM（A32）或 32 位 x86（X86）兼容性。核对旧包签名，先导出存档，勿直接卸载。 |
| 底座导入失败 | 仅导入 Builder-Main，使用 1.1.1 或兼容版本。不要导入 Supplements 或 GitHub 源码压缩包。 |
| 输入缺失或摘要不符 | 检查日服 190 原始 OBB、国服目录层级、两个发布附件的 SHA-256。勿混用不同来源的修改包。 |
| 路径过长或空间不足 | 将底座移至短路径。输入框支持粘贴。临时盘和输出盘都需要可用空间。输出目录已存在时请换到空目录。 |
| 资源导入异常 | 使用同次构建的 APK 和完整的 client-resources.zip，检查手机空间和文件读取权限。 |
| 月签看起来已勾选 | 此前日期会提前显示勾选，点击领取才会按当期规则合并发放。满仓部分可暂存。 |
| 历史主题为静态图 | 部分主题只提供静态图，动态资源不可用时也会回退。 |
| 部分剧情切换为中文 | 日语模式下，第一、二章部分缺失录音的台词使用中文。无语音配置的对白仍为文字。首次启动建议额外预留 300 MB。 |
| 回退旧版 | 先导出存档。回到 V0.1.0 后重新导入原版资源包，以恢复原始语音文件。 |

V0.2.0 成品在 Android 12 手机和 Android 14 模拟器上用已有资源验收到舰桥及公告。Android 9、全新安装与首次导入由早期轮次覆盖。深渊对手、活动时序和部分养成规则采用本地模拟。

**English** · Check 32-bit ARM or x86 support, signing identity, storage and file hashes. Use the V0.1.0 supplement with the V0.2.0 main ZIP. Some missing Japanese lines use Chinese audio. Back up your save and reimport the original resource ZIP if reverting to V0.1.0. Android 9 and fresh imports were tested in earlier builds. Abyss rivals and some schedules and progression rules are simulated.

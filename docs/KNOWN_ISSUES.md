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
| 升级后视频仍为日文 | 重新下载 V0.3.0 主包和补充包，构建并导入同次生成的 ZIP。仅替换清单中的 17 段剧情动画及版本宣传片，未更改原始 OBB。已看过或跳过的宣传片可能不再播放。 |
| 回退旧版 | 旧版导入器可能拒绝新版视频清单。先在应用外保管升级前导出的存档，建议在独立的干净环境使用旧版 APK、旧资源包和旧存档。请勿直接清除现有数据。 |

V0.3.0 能识别 V0.1.0 和 V0.2.0 的原始视频清单，也能识别启动游戏后附带补给条目的清单。遇到未知内容会停止导入。深渊对手、活动时序和部分养成规则采用本地模拟。

**English** · Verify the device ABI, signing key, storage and file hashes. Use both V0.3.0 ZIPs and import the new resource ZIP after upgrading. Only 17 story videos and the promotional video were replaced. Previously viewed videos may stay marked as watched. Unknown video indexes stop the import. Older builds may reject the new index. For rollback use the earlier APK, corresponding resources and a pre-update save in a separate clean installation. Abyss rivals and some schedules and progression rules are simulated.

## 玩法与显示 / Gameplay and display

| 操作 | 当前表现与处理方式 |
| --- | --- |
| GM 重置编年史本篇挑战 | 首关可进，其余关卡重新上锁。底部通关数和首通掉落预览可能到重新登录后才更新。左侧百分比属于档案目标，单独清挑战时会保留。 |
| 在福利页内切满级预设 | 已打开的页面可能保留新手按钮，点击不会发奖。退出福利再进即可使用常规签到。 |
| 查看名片 | 收藏分是本地可确认条目的展示值。未记录的成就总数和详情战力可能显示为 0。展示权限只在本机保存。 |
| 邮件已领取 | 邮箱可保留已读历史。可领数量以附件状态为准，重新登录后可见历史条数可能变化。 |
| 深渊跨期 | 旧榜不会自行关闭。退出榜单再进入可查看预约结果或重新选择。当前验证使用旧周期测试档。 |
| 试用与战斗 | 四张缺原始时长的卡暂按 3 天。两端只验局外，未测局内掉落、试用结算、实际绑定装备、磁卡、入侵和断线重连。 |

**English** · Sign in again for stale Chronicle clear counts and first-clear previews. Archive objectives survive a challenge-only reset. Reopen the welfare panel after switching presets and reenter the Abyss board when a season changes. Profile totals use local data. Read mail can remain visible after collection. This revision has been checked outside combat.

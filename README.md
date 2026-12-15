<div align="center">
  <img src="docs/assets/logo.png" alt="BH2019-LOCRENASCI-B29 Logo" width="164"><br>
  <h1>BH2019-LOCRENASCI-B29</h1>
  <p>崩坏3·2019 独立版｜面向日服 Android V2.9 的本地离线运行方案，内置 Python 服务端，支持中文资源与本地存档。</p>

简体中文 | [English](README_ENG.md)

  <p>
    <img src="https://img.shields.io/badge/platform-Android%20ARMv7-007ec6" alt="Platform">
    <img src="https://img.shields.io/badge/runtime-Python-3776ab" alt="Runtime">
    <a href="https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/latest"><img src="https://img.shields.io/github/v/release/ClearwSea/BH2019-LOCRENASCI-B29" alt="Latest Release"></a>
    <a href="https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/latest"><img src="https://img.shields.io/github/downloads/ClearwSea/BH2019-LOCRENASCI-B29/total" alt="Total Downloads"></a>
    <a href="LICENSE"><img src="https://img.shields.io/github/license/ClearwSea/BH2019-LOCRENASCI-B29" alt="License"></a>
  </p>

  <p>
    <a href="https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/latest">📥 下载构建主包</a> ·
    <a href="https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases/latest">🧱 下载通用底座</a> ·
    <a href="#start">🚀 快速上手</a> ·
    <a href="#build">🛠️ 构建说明</a> ·
    <a href="#source">📖 文档与源码</a> ·
    <a href="https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.md">🤖 Agent 协作</a> ·
    <a href="https://github.com/ClearwSea/BH2019-LOCRENASCI-B29">⭐ 点亮小星星</a>
  </p>

  <table>
  <tr>
    <th colspan="4" align="center">BH-TIMEMACHINE</th>
  </tr>
  <tr>
    <td colspan="4" align="center">
      <b>通用打包器</b>：<a href="https://github.com/ClearwSea/BH-LOCRENASCI-Builder">BH-LOCRENASCI-Builder</a>
    </td>
  </tr>
  <tr>
    <th align="center">2016</th>
    <th align="center">2017</th>
    <th align="center">2018</th>
    <th align="center">2019</th>
  </tr>
    <tr>
      <td align="center"><a href="https://github.com/ClearwSea/BH2016-LOCRENASCI-B10">BH2016-V10</a></td>
      <td align="center"><a href="https://github.com/ClearwSea/BH2017-LOCRENASCI-B16">BH2017-V16</a><br><a href="https://github.com/ClearwSea/BH2017-LOCRENASCI-B19">BH2017-V19</a></td>
      <td align="center"><a href="https://github.com/ClearwSea/BH2018-LOCRENASCI-B24">BH2018-V24</a><br><a href="https://github.com/ClearwSea/BH2018-LOCRENASCI-B25">BH2018-V25</a></td>
      <td align="center"><a href="https://github.com/ClearwSea/BH2019-LOCRENASCI-B29"><b>BH2019-V29</b></a><br><a href="https://github.com/ClearwSea/BH2019-LOCRENASCI-B33">BH2019-V33</a></td>
    </tr>
</table>
</div>

---

## BH2019-LOCRENASCI-B29 是什么

**崩坏3·2019 独立版**面向《崩坏3》日服 Android V2.9 客户端。你可以在 Windows 上用日服客户端、国服资源和配套补充包构建中文离线版。安装后，游戏与内置 Python 服务端都在手机上运行，日常游玩无需电脑常开。

本项目沿用 **总仓底座 + 版本构建主包** 的分发方式。[总仓](https://github.com/ClearwSea/BH-LOCRENASCI-Builder) 提供 Windows 离线打包器，本仓提供 B29 的自有源码与[版本发布](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/latest)。已有兼容底座的舰长可以直接导入 B29，与 B19、B24 共存。详见[更新日志](CHANGELOG.md)。

> [!NOTE]
> - **AI / LLM / Agent 入口**　请先阅读总仓的[通用 Agent 使用说明](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.md)（[English](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.en.md)）和 [B29 专属速查](docs/agent-guide.md)，与用户确认目标版本及已有材料。
> - 本项目主要采用 **VIBECODING** 方式开发。欢迎[提交 Issue](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/issues)，请附启动页版本、设备型号、Android 版本、复现步骤和脱敏截图。

## ✨ 核心能力

- **本地服务与存档**　可选择含首登引导的开荒档、跳过首登引导的开荒档或满级档。启动页提供存档编辑、导入与导出。
- **战斗与养成**　尝试恢复主线、编年史、开放世界、家园与宿舍，串联任务、签到、商店、装备锻造和角色培养。
- **两种深渊**　每期可选无尽深渊或迪拉克之海。需要换边时可在 GM 控制台重新选择，两边分别保留进度与领奖记录。
- **历史补给**　可通过 GM 切换历史主题，联动奖池、保底和海报。部分主题沿用动态界面，无法加载时使用静态图。
- **本地玩法选项**　可调整伤害倍率、补给与货架等。部分活动规则、奖励权重和刷新时间采用离线设定，与当年线上环境可能有差异。

## ⚠️ 重要说明与前提边界

> [!CAUTION]
> 本项目为非官方的旧版本保存与研究项目，仅供个人学习、研究和怀旧体验。请自行准备有权使用的原始材料。原游戏及相关素材版权归各自权利人所有。请勿出售或上传游戏成品、私人存档和签名文件。

> [!WARNING]
> **仅提供 A32（armeabi-v7a）**，要求 Android 7.0 及以上，系统须能运行 32 位 ARM 应用。纯 64 位系统无法安装，当前没有 ARM64 或 x86 构建。安装前请核对设备兼容性。
>
> 更新前请先从启动页导出存档。覆盖安装须使用同一签名。请妥善备份底座的 `user-data/keys/bh2019/`，不要公开密钥或口令。签名不同请先确认备份可用，直接卸载会清除应用数据。

<a id="start"></a>
## 🚀 选择使用方式

| 你的目标 | 从哪里开始 |
| --- | --- |
| 第一次构建 | 按下方顺序准备底座、主包、补充包和三项原始输入 |
| 已在使用 B19 或 B24 | 核对底座版本，导入 B29 主包，切换到「崩坏3·2019 独立版」 |
| 阅读源码或复核构建 | 查看[源码与复核说明](docs/source.md) |

<a id="build"></a>
## 🧱 Windows 构建器：首次使用与更新

| 文件 | 来源 | 用法 |
| --- | --- | --- |
| `BH-LOCRENASCI-Builder-Base-Windows-x64.zip` | [总仓 V1.1.1](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases/tag/v1.1.1) 或兼容新版 | 解压至短路径，如 `C:\BH3Builder`，运行 `构建器.exe` |
| `BH2019-LOCRENASCI-B29-Builder-Main-v0.1.0.zip` | [B29 发布页](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/latest) | 保持 ZIP 原样，点击「导入构建主包」，选中 B29 并打开构建界面 |
| `BH2019-LOCRENASCI-B29-Supplements-v0.1.0.zip` | [B29 发布页](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/latest) | 保持 ZIP 原样，在 B29 界面选择「补充包」 |
| `SHA256SUMS.txt` | 同一发布页 | 核对两份 ZIP，避免混用同名旧文件 |

已有兼容底座无需重下。更新主包后，需要重新构建并在手机上安装新 APK。GitHub 自动生成的 Source code 压缩包不能导入底座。

## 📦 准备材料与生成运行

| 自备材料 | 对应文件或目录 | 获取参考 |
| --- | --- | --- |
| 日服 2.9 APK | `com.miHoYo.bh3rdJP.apk` | [外部链接·谨慎使用](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29) |
| 日服 190 OBB | `main.190.com.miHoYo.bh3rdJP.obb`，使用完整原件 | [外部链接·谨慎使用](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29) |
| 国服 2.9 外置资源 | `com.miHoYo.enterprise.NGHSoD/files`，保留 `Data/data`、`Resources`、`StreamingAsb` 和 `assets` 的目录结构 | [外部链接·谨慎使用](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29) |

> 「获取参考」暂时指向本仓库首页。本项目不提供以上三项原始材料，请自行准备并核对来源。

1. 在 B29 界面填入上述三项、补充包和输出目录。临时目录和输出目录同盘建议预留 10 GB，分盘各预留 5 GB。路径较长时可直接粘贴。
2. 点击「开始构建」。完成后打开 `B29-v0.1.0-A32`，将 **APK 与 `client-resources.zip`** 一起复制到手机。`receipt.json` 供核对成品使用。
3. 安装 APK，在启动页选择 `client-resources.zip`，创建或选择本地存档，再点「开始游戏」。首次导入需额外解包空间。OBB 随资源自动落地，无需手动复制或另行解压。
4. 按手机提示完成首次启动。再次进入时，若资源核验通过，可以直接启动。

<a id="source"></a>
## 📚 详细参考、源码导航与实测列表

| 入口 | 内容 |
| --- | --- |
| [本地服务端](server29/) | 登录、存档、玩法模块与测试 |
| [Android 宿主](android-host29/) | 启动页、资源导入、编辑器和内置服务 |
| [B29 构建程序](tools/release29/) | 构建界面、组装、签名与校验 |
| [已知限制与排查](docs/KNOWN_ISSUES.md) | 设备、存储、签名、资源和实测范围 |

Android ARMv7 真机分轮验证过首次导入、开荒与满级档、舰桥、签到、补给切换和同签覆盖。部分战斗与养成链路采用抽样验证，未覆盖全部机型及所有关卡。

## 🔗 关联项目

- [BH-LOCRENASCI-Builder](https://github.com/ClearwSea/BH-LOCRENASCI-Builder) · 通用打包器与 Agent 指南
- [BH2017-LOCRENASCI-B19](https://github.com/ClearwSea/BH2017-LOCRENASCI-B19) · 2017 国服 V1.9
- [BH2018-LOCRENASCI-B24](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24) · 2018 东南亚服 V2.4

## ❤️ 许可与致谢

项目自有源码采用 [MIT 许可证](LICENSE)。游戏资源、补充包、第三方组件和预编译内容的边界见 [NOTICE](NOTICE.md)。

感谢参与开发、研究、测试与反馈的各位舰长，特别鸣谢 **@Hssssssssi**、**@你为什么不笑**，以及 ChatGPT、DeepSeek、Claude、Gemini 在开发与文档工作中的帮助。

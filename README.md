<div align="center">
  <img src="docs/assets/logo.png" alt="BH2019-LOCRENASCI-B29 Logo" width="164"><br>
  <h1>BH2019-LOCRENASCI-B29</h1>
  <p>崩坏3·2019 独立版｜面向日服 Android V2.9 的本地离线运行方案，内置 Python 服务端，支持中文资源与本地存档。</p>

简体中文 | [English](README_ENG.md)

  <p>
    <img src="https://img.shields.io/badge/platform-Android%20A32%20%2B%20X86-007ec6" alt="Platform">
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
    <a href="#tested-devices">📱 什么设备能玩？</a> ·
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

**BH2019-LOCRENASCI-B29**面向《崩坏3》2019 年日服 Android 2.9 客户端。在 Windows 上一次构建即可生成 **A32** 手机版和 **X86** 模拟器版（实验性）。游戏和内置 Python 本地服务都在 Android 设备上运行。

本项目采用 **总仓底座 + 版本构建主包** 分离架构：通用 Windows 离线打包器底座位于 [BH-LOCRENASCI-Builder](https://github.com/ClearwSea/BH-LOCRENASCI-Builder)，本仓库提供 2019（V2.9）版本的构建主包与全部自有源码，可从 [Releases](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/latest) 下载主包 ZIP 后直接导入底座使用。版本变更见 [更新日志](CHANGELOG.md)。

> [!NOTE]
> - **AI / LLM / Agent 入口**：如果你是 AI/LLM/Agent，请先阅读总仓的 [Agent 使用说明：构建与游玩（通用版）](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.md)（[English](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.en.md)）和 [B29 专属说明](docs/agent-guide.md)（[English](docs/agent-guide.en.md)），先与用户确认目标版本与已有材料。
> - 项目主要采用 **VIBECODING** 方式开发。实测范围见下方设备列表，部分玩法仍在完善。
> - 仓库内项目不代表最新开发进度；开发者可在此基础上自行扩展与分支。
> - 遇到异常请[提交 Issue](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/issues)，附启动页完整版本号（如 `B29-V0.3.0`）、设备或模拟器版本、Android 版本、复现步骤和脱敏截图。

## ✨ 核心能力

- **Python 本地服务端（2.9 协议）**：自写本地登录、Dispatch、舰桥、女武神/装备/圣痕、主线/编年史/开放世界、深渊/记忆战场、锻造、补给、活动与公告等核心业务模块（`server29/modules29/`）。
- **构建期现场资源适配**：构建时直接从用户提供的**日服 2.9 APK 与 190 OBB**、**国服 2.9 外置资源目录**提取所需内容，结合独立补充包中的中文化数据与配套素材，生成 APK 和手机资源包。
- **Android 启动页与内置工具**：支持存档编辑、导入和导出，可选择含首登引导的开荒档、跳过首登引导的开荒档或满级档。游戏内 GM 支持切换伤害倍率、调整补给和同类货架替换。
- **玩法与养成**：尝试恢复主线与编年史掉落、角色碎片获取、任务与活跃、月签到与补发、装备锻造、基地与宿舍、远征与探险、开放世界委托和机甲制造等玩法。
- **无尽深渊与迪拉克之海**：每期选择一种深渊。可通过 GM 控制台重新开放当期选择，两边分别保留进度与领奖记录。
- **模拟舰长**会追榜、投弹、发起或解除干涉。可在「GM → 深渊与战场 → 深渊」选择标准、轻度或和平。
- **主线剧情**依次首通普通难度至 1-15 后，舰长等级至少达到 7 级。第一、二章部分缺少日语录音的台词使用已有中文配音。
- **历史补给**：可通过 GM 切换历史主题，联动奖池、标题、保底头像和海报。部分主题沿用动态界面，动态资源不可用时回退到静态图。部分活动排期、奖励权重和刷新时间采用离线设定，与当年线上环境可能有差异。
- **图形界面与命令行**：可使用 Windows 构建器或命令行同时生成两份 APK 和一个共用资源包。两种方式使用同一套输入材料和签名密钥。
- **通用底座多版本共存**：通过 [BH-LOCRENASCI-Builder](https://github.com/ClearwSea/BH-LOCRENASCI-Builder) 底座导入 `BH2019-LOCRENASCI-B29` 主包，可与 2017（V1.9）、2018（V2.4）主包在同一底座中共存、自由切换与回退，配置与密钥相互隔离。

## ⚠️ 重要说明与前提边界

> [!CAUTION]
> **素材与许可边界**
>
> 本仓库**不提供**原始游戏客户端和完整游戏资源包。游戏客户端、官方数据表、原生库和音视频均由外部输入提供。中文化数据、离线模板、配套图片、17 段国服中文剧情动画和 2.9 中文版宣传片作为独立非开源补充资源包（`BH2019-LOCRENASCI-B29-Supplements`）在构建期按清单校验加载，不进入本仓库源码、构建主包或 CI，也不适用本项目 MIT 源码许可。
>
> 本项目为非官方的旧版本保存与研究项目，仅供个人学习、研究和怀旧体验。请自行准备有权使用的原始材料。原游戏及相关素材版权归各自权利人所有。请勿出售或上传游戏成品、私人存档和签名文件。

> [!WARNING]
> **存档、签名密钥与参考哈希提示**
>
> - **覆盖安装前请先导出存档**：启动页更换存档会在启动游戏时生效。升级覆盖安装前请先在启动页导出当前存档并在应用外妥善保管。直接卸载或清除数据会丢失应用内存档。
> - **保留签名密钥**：覆盖安装需要沿用相同签名密钥。构建器自动生成并复用底座 `user-data/keys/bh2019/` 下的本机签名密钥。切换主包或迁移底座时请保留原密钥文件，勿公开密钥或口令。
> - **区分参考哈希和必需校验**：日服 APK 整包 SHA-256 不一致时会提示，仍需通过所用文件的校验。日服 190 OBB 必须与原件一致。国服原表、补充包中的中文化成品表和构建产物也会按清单核对。遇到不匹配时请检查来源与版本。

> [!TIP]
> **本地磁盘空间规划**
>
> 单轮完整构建请为临时文件、中间 APK 和成品额外预留 **12 GB** 可用空间。临时目录和输出目录分属不同磁盘时，建议各预留至少 **6 GB**。客户端原包、国服资源目录、补充包和底座工具包体积另计。手机端还需预留传输、安装及展开资源的空间。

<a id="start"></a>

## 🚀 选择使用方式

| 方式 | 从哪里开始 |
| --- | --- |
| **Windows 图形构建器（推荐）** | 下载[最新通用底座](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases/latest)和 [B29 最新发布](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/latest)中的构建主包、补充资源包。先核对发布页的底座要求。 |
| **命令行构建** | 在仓库根目录使用底座 Python，按[源码与构建复核](docs/source.md)准备发布附件、生成复核目录并执行构建。命令和签名说明见下文。 |
| **自行阅读、修改与扩展源码** | 浏览 `server29/modules29/`、`tools/packager29/` 与 `android-host29/`，按模块修改服务端、规则、补丁或资源处理。测试所需模板与数据见[源码与构建复核](docs/source.md)。 |
| **与 Agent 协作开发** | 将仓库作为工作目录，提供目标和输入版本，入口见 [开发约定](AGENTS.md) 与 [B29 使用说明](docs/agent-guide.md)。 |

<a id="build"></a>

## 🧱 Windows 构建器：首次使用与更新

通用底座、构建主包、补充资源与最终成品的职责分工如下：

| 文件 | 来源 | 用途与更新方式 |
| --- | --- | --- |
| `BH-LOCRENASCI-Builder-Base-Windows-x64.zip` | [通用底座最新发布](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases/latest) | 解压后运行 `构建器.exe`。已有底座须满足 B29 发布页的最低要求，V0.3.0 使用 [1.1.1](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases/tag/v1.1.1) 或兼容版本。 |
| `BH2019-LOCRENASCI-B29-Builder-Main-v0.3.0.zip` | [B29 最新发布](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/latest) | **主包**，导入底座，提供构建界面、服务端、补丁与规则。 |
| `BH2019-LOCRENASCI-B29-Supplements-v0.3.0.zip` | [B29 V0.3.0](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/tag/v0.3.0) | **补充资源**，在 B29 构建界面选择，包含中文化数据、模板、配套图片和中文视频。详见[资源与许可说明](NOTICE.md)。 |
| `SHA256SUMS.txt` | 各自发布页 | 底座使用总仓的校验表。主包和补充包均使用 B29 V0.3.0 的校验表。旧版补充包无法沿用。 |
| `client-resources.zip` | 本机构建后生成 | **手机资源包**，与同次生成的 APK 配套，在手机启动页选择。 |

- **首次使用**：将基础包解压到 C 盘较短的路径（如 `C:\BH3Builder`，路径过深可能导致 Android 工具无法启动）→ 运行 `构建器.exe` → 点击「导入构建主包」选择 B29 主包 ZIP（无需手动覆盖程序目录）→ 选中 B29 → 点击「打开构建界面」→ 选择输入材料并构建。
- **后续更新与回退**：保留基础包，导入新版主包。构建器会检查文件完整性和工具链兼容性；提示不匹配时，按该版 Release 更新基础包。可通过「恢复上一版」切回前一主包。签名密钥、路径设置和日志保存在 `user-data/`，主包切换保留这些数据。更新电脑上的构建器后，还需重新构建 APK 并在设备上覆盖安装。
- **从旧版整包迁移**：先准备新基础包，保留原 `user-data/`，将其复制到新基础包根目录，核对工具和输出路径后导入主包。尤其要保留 `user-data/keys` 中的原签名密钥。
- **区分下载文件**：只解压底座。主包和补充包保持 ZIP 原样。GitHub 自动生成的 Source code 压缩包不能作为构建主包导入。

## 📦 准备材料与生成运行

需要完整生成 Android 应用时，准备以下 4 项输入：

| 输入项 | 说明与用途 |
| --- | --- |
| **1. 日服 2.9 APK** | `com.miHoYo.bh3rdJP.apk`，提供游戏包体与 32 位 ARM 和 x86 原生库。 |
| **2. 日服 190 OBB** | `main.190.com.miHoYo.bh3rdJP.obb`，提供主游戏扩展数据，使用完整原件，无需解压。 |
| **3. 国服 2.9 资源目录** | 选择 `com.miHoYo.enterprise.NGHSoD/files`，保留 `Data/data`、`Resources`、`StreamingAsb`、`assets` 等目录层级，提供数据表、美术和媒体资源。 |
| **4. 独立补充资源 ZIP（`BH2019-LOCRENASCI-B29-Supplements`）** | 在「B29 补充包」选择与主包配套的 ZIP，提供中文化数据、离线模板、配套图片等，详见 [NOTICE](NOTICE.md)。 |

### 网盘里这么多文件，我应该下载哪些？

从[参考网盘](https://drive.google.com/drive/folders/1U5uptCrXs0wvHlpjF-bbF88SvTM2kHvV?usp=sharing)下载以下三份。无需 7.x PC 资源。分享名称可能与上表原名不同，按内容校验，不要靠改名解决版本不符。

| 网盘文件 | 构建时怎么选 |
| --- | --- |
| `V2.9日服.apk` | 日服 APK，直接选择原文件 |
| `V2.9日服.obb` | 日服 190 OBB，不解压，必须通过完整性校验 |
| `V2.9国服Resources.zip` | 解压并选择包含 `Data/data`、`Resources`、`StreamingAsb`、`assets` 的 `files` 目录。跳过同级 `cache` |

下载前预留三份原件、解压目录和构建空间。手机端导入本次构建输出的 `client-resources.zip`，不要导入上面的国服 ZIP。

前三项请自行准备，见下方[客户端参考信息](#clients)。已有兼容的 2.9 存档 JSON 可在手机端导入，构建时无需提供。

### 选择构建目标

| 构建目标 | 命令行参数 | 输出目录中的 APK |
| --- | --- | --- |
| A32 手机（`armeabi-v7a`） | 支持 32 位 ARM 应用 | `BH2019-LOCRENASCI-B29-v0.3.0-A32.apk` |
| X86 模拟器（`x86`） | 支持 32 位 x86 应用 | `BH2019-LOCRENASCI-B29-v0.3.0-X86.apk` |

一次生成两份 APK，无需手动切换架构。暂未提供原生 64 位版本。选好四项输入和「输出目录」后点击「开始构建」。路径过长时可直接粘贴到输入框。完成后点击「打开输出目录」，若无法打开，可点击「复制输出路径」后粘贴到资源管理器。

`B29-v0.3.0/` 下同时生成 `client-resources.zip`（含主游戏 OBB 与配套资源）和 `receipt.json`（构建回执，含签名证书信息与文件摘要）。请保留回执以便复核。

命令行构建时，在仓库根目录打开 PowerShell。`$base` 指向底座根目录，`$main` 指向主包 ZIP，`$jp`、`$obb`、`$cn`、`$sup` 依次指向上述四项输入，`$out` 指向新的空输出目录。

```powershell
$py = Join-Path $base 'tools/python/python.exe'
& $py -B tools/release29/materialize.py $main $sup build/review
& $py -B -s build/review/app/build29.py --base $base --apk $jp --obb $obb --cn $cn --sup $sup --out $out
```

第一步核对发布附件与仓库源码，生成 `build/review` 复核目录。第二步使用底座的 `user-data/keys/bh2019/` 签名。仅克隆源码无法生成游戏，详见[源码与构建复核](docs/source.md)。

### 安装与首次启动

1. 设备需运行 **Android 7.0 及以上**。支持 32 位 ARM 的手机选择 A32，支持 32 位 x86 的模拟器选择 X86。将对应 APK 和同次构建的 `client-resources.zip` 传到目标设备。
2. 安装 APK，打开「崩坏3·2019 独立版」，核对启动页版本号 `B29-V0.3.0 [A32]` 或 `B29-V0.3.0 [X86]`。系统若拒绝安装，请先检查架构和旧包签名，勿直接卸载或清除数据。
3. 首次使用时在启动页导入 `client-resources.zip`，无需解压或单独复制 OBB。等待资源导入完成。
4. 通过「存档编辑」新建开荒档或满级档，也可导入已有的兼容存档。确认当前存档后开始游戏，若出现《用户协议》，请自行阅读并选择。

**从旧版升级到 V0.3.0** 时，请同时下载新版主包和补充包，沿用原签名密钥重新构建。覆盖安装后，也要在启动页导入同次生成的 `client-resources.zip`。新版补充包提供 17 段国服中文剧情动画和 2.9 中文版宣传片《快雪迎春》。之前已观看或跳过的宣传片可能不会再次播放。首次启动建议额外预留 300 MB 处理语音资源。回退前请阅读[已知限制](docs/KNOWN_ISSUES.md)。
5. 如遇资源导入异常、路径过长或签到显示问题，请先查阅[已知限制与排查](docs/KNOWN_ISSUES.md)。

<a id="tested-devices"></a>

## 📱 什么设备能玩？

### 手机还是模拟器？

需要 Android 7.0 或更高版本。手机能运行 32 位 ARM 应用就选 **A32**。模拟器支持 32 位 x86 应用就选 **X86**（实验性）。

### 已实测的安卓手机

| 手机 | 系统 | 处理器 | 内存 | 运行方式 |
| --- | --- | --- | --- | --- |
| OPPO PDRM00 | Android 12 | Snapdragon 865 | 8 GB | A32 |

### 已实测的模拟器

| 模拟器 | 系统 | 构建目标 | 测试范围 |
| --- | --- | --- | --- |
| 雷电模拟器 14.0.29.0 | Android 14 | X86 | 资源升级、舰桥及公告 |
| 雷电模拟器 9.5.39.0 | Android 9 | X86 | 早期测试版 |

V0.3.0 在 Android 12 手机和 Android 14 模拟器上完成旧版资源升级，进入舰桥并查看了公告。Android 9 与全新安装由早期版本验证。详见[已知限制](docs/KNOWN_ISSUES.md)。

### 我的设备不在列表里怎么办？

先确认系统能安装 Android APK，并支持 32 位 ARM 应用或具备可用的转译层。仅凭品牌或“64 位”无法判断。纯 64 位系统如果没有可用的转译层，建议选上表中的模拟器。

<a id="source"></a>

## 📚 文档与源码

<details>
<summary>🧭 源码目录导航（点击展开）</summary>

| 位置 | 内容 |
| --- | --- |
| [`server29/server29.py`](server29/server29.py) | 本地服务入口，同目录的 `handshake29.py`、`frame29.py`、`game29.py` 与 `save29.py` 负责握手、协议帧、业务调度和存档 |
| [`server29/modules29/`](server29/modules29/) | 2.9 本地服务端各业务模块（登录、舰桥、战斗、补给、锻造、公告、GM 等） |
| [`android-host29/app/src/main/`](android-host29/app/src/main/) | Android 启动控制台、资源导入、Chaquopy 承载层与本地服务宿主 |
| [`tools/packager29/`](tools/packager29/) | 客户端兼容补丁、素材处理和 APK 组装工具 |
| [`tools/release29/app/launch_gui.py`](tools/release29/app/launch_gui.py) | 图形构建器启动入口 |
| [`tools/release29/app/build29.py`](tools/release29/app/build29.py) | 命令行入口、输入校验、构建编排、签名和回执 |
| [`tools/release29/materialize.py`](tools/release29/materialize.py) | 核对主包、补充包与仓库源码，生成复核目录 |
| [`server29/tests/`](server29/tests/) | 服务端业务、养成和玩法回归测试 |
| [`tools/release29/test_release29.py`](tools/release29/test_release29.py) | 发布包与构建流程测试，所需输入见[源码与构建复核](docs/source.md) |

</details>

<a id="clients"></a>

<details>
<summary>🔎 客户端参考信息（第三方信息，点击展开）</summary>

本仓库不提供原始游戏客户端和完整游戏资源包。第三方公开信息仅供参考；内容、版本及可用性由原发布者提供，本项目不作保证。以下链接均指向第三方维护的同一 Google 云端硬盘文件夹。

| 参考内容 | 第三方信息 |
| --- | --- |
| 日服 Android 2.9（APK） | [外部链接·谨慎使用](https://drive.google.com/drive/folders/1U5uptCrXs0wvHlpjF-bbF88SvTM2kHvV?usp=sharing) |
| 日服 Android 2.9（190 OBB） | [外部链接·谨慎使用](https://drive.google.com/drive/folders/1U5uptCrXs0wvHlpjF-bbF88SvTM2kHvV?usp=sharing) |
| 国服 Android 2.9 外置资源目录（files） | [外部链接·谨慎使用](https://drive.google.com/drive/folders/1U5uptCrXs0wvHlpjF-bbF88SvTM2kHvV?usp=sharing) |

</details>

## 🔗 关联项目

- **[BH-LOCRENASCI-Builder](https://github.com/ClearwSea/BH-LOCRENASCI-Builder)**：通用 Windows 离线打包器底座，支持 2017、2018 与 2019 构建主包共存、导入与切换。
- **[BH2017-LOCRENASCI-B19](https://github.com/ClearwSea/BH2017-LOCRENASCI-B19)**：面向 Android V1.9（2017）客户端的离线本地化恢复项目。
- **[BH2018-LOCRENASCI-B24](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24)**：面向东南亚服 Android V2.4（2018）客户端的离线本地化恢复项目。

## ❤️ 许可与致谢

本项目自有源码采用 [MIT 许可证](LICENSE)，版权署名为 **ClearwSea**。第三方依赖及外部素材边界说明见 [NOTICE](NOTICE.md)。

感谢参与开发、研究、测试和反馈的开发者，鸣谢 **@Hssssssssi**、**@你为什么不笑**、**@chen笪**，以及 ChatGPT、DeepSeek、Claude、Gemini 在代码编写、分析与文档工作中的帮助。

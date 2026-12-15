<div align="center">
  <img src="docs/assets/logo.png" alt="BH2019-LOCRENASCI-B29 Logo" width="164"><br>
  <h1>BH2019-LOCRENASCI-B29</h1>
  <p>Honkai Impact 3rd · 2019 standalone edition for Android JP V2.9, with an embedded Python server, Chinese resources and local saves.</p>

[简体中文](README.md) | English

  <p>
    <img src="https://img.shields.io/badge/platform-Android%20ARMv7-007ec6" alt="Platform">
    <img src="https://img.shields.io/badge/runtime-Python-3776ab" alt="Runtime">
    <a href="https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/latest"><img src="https://img.shields.io/github/v/release/ClearwSea/BH2019-LOCRENASCI-B29" alt="Latest Release"></a>
    <a href="https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/latest"><img src="https://img.shields.io/github/downloads/ClearwSea/BH2019-LOCRENASCI-B29/total" alt="Total Downloads"></a>
    <a href="LICENSE"><img src="https://img.shields.io/github/license/ClearwSea/BH2019-LOCRENASCI-B29" alt="License"></a>
  </p>

  <p>
    <a href="https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/latest">📥 Download Main Package</a> ·
    <a href="https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases/latest">🧱 Download Universal Base</a> ·
    <a href="#start">🚀 Quick Start</a> ·
    <a href="https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.en.md">🤖 Agent Guide</a>
  </p>

  <table>
    <tr><th colspan="4" align="center">BH-TIMEMACHINE</th></tr>
    <tr><td colspan="4" align="center"><b>Universal Builder</b>: <a href="https://github.com/ClearwSea/BH-LOCRENASCI-Builder">BH-LOCRENASCI-Builder</a></td></tr>
    <tr><th align="center">2016</th><th align="center">2017</th><th align="center">2018</th><th align="center">2019</th></tr>
    <tr>
      <td align="center"><a href="https://github.com/ClearwSea/BH2016-LOCRENASCI-B10">BH2016-V10</a></td>
      <td align="center"><a href="https://github.com/ClearwSea/BH2017-LOCRENASCI-B16">BH2017-V16</a><br><a href="https://github.com/ClearwSea/BH2017-LOCRENASCI-B19">BH2017-V19</a></td>
      <td align="center"><a href="https://github.com/ClearwSea/BH2018-LOCRENASCI-B24">BH2018-V24</a><br><a href="https://github.com/ClearwSea/BH2018-LOCRENASCI-B25">BH2018-V25</a></td>
      <td align="center"><a href="https://github.com/ClearwSea/BH2019-LOCRENASCI-B29"><b>BH2019-V29</b></a><br><a href="https://github.com/ClearwSea/BH2019-LOCRENASCI-B33">BH2019-V33</a></td>
    </tr>
  </table>
</div>

---

> [!NOTE]
> **AI / LLM / Agent** · Read the [universal guide](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.en.md) and [B29 quick reference](docs/agent-guide.en.md) first. Confirm the target version and available files with the user.

## Overview

B29 runs the Japanese Android V2.9 client with Chinese resources and a Python server on the same Android device. Build on Windows once and play offline on the phone. The [universal builder](https://github.com/ClearwSea/BH-LOCRENASCI-Builder) can also host the [2017 B19](https://github.com/ClearwSea/BH2017-LOCRENASCI-B19) and [2018 B24](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24) modules.

- Create a starter save with or without the initial tutorial, or start at maximum level. The launcher supports editing, import and export.
- Explore story stages, Chronicles, Open World, the base and dorm. Some schedules, rewards and rates follow local rules.
- Choose Infinity Abyss or Dirac Sea each cycle. The GM menu allows reselection while keeping separate progress and reward records.
- Switch historical supply themes and adjust local gameplay options in the GM menu.

> [!WARNING]
> **A32 only.** Android 7.0 or later with 32-bit ARM support is required. There is no native x86 or ARM64 build. A 64-bit-only system cannot install this APK. Back up your save before upgrading. Keep the original `user-data/keys/bh2019/` directory private. A different signing key prevents in-place updates. Uninstalling removes local app data.

<a id="start"></a>
## Quick start

1. Use [Builder v1.1.1](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases/tag/v1.1.1) or a compatible newer version on Windows x64. Extract the base to a short path such as `C:\BH3Builder` and run `构建器.exe`. Reuse a compatible installation.
2. Get both ZIPs and `SHA256SUMS.txt` from the [B29 release](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/latest). Verify the hashes. Import `BH2019-LOCRENASCI-B29-Builder-Main-v0.1.0.zip` into the base, select B29 and open its build window. Keep both ZIPs compressed.
3. Provide the four inputs below and an output directory. Allow 10 GB free if output and temporary files share a drive, or 5 GB on each drive.

| Input | What to select | Source reference |
| --- | --- | --- |
| Japanese Android 2.9 APK | `com.miHoYo.bh3rdJP.apk` | [External link · Use caution](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29) |
| Original Japanese expansion | `main.190.com.miHoYo.bh3rdJP.obb` | [External link · Use caution](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29) |
| Chinese 2.9 external data | `com.miHoYo.enterprise.NGHSoD/files` containing `Data/data`, `Resources`, `StreamingAsb` and `assets` | [External link · Use caution](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29) |
| Supplements | `BH2019-LOCRENASCI-B29-Supplements-v0.1.0.zip` | [B29 release](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/latest) |

> The three external links currently point to the repository home page as placeholders. This project does not distribute the original client or game resources. Please obtain them independently and verify their source.

4. Click `开始构建`. Copy the APK and `client-resources.zip` from `B29-v0.1.0-A32` to the phone together. Retain `receipt.json` for verification.
5. Install the APK, choose `client-resources.zip` in the launcher, create or select a save and start the game. Import installs the OBB automatically. Leave room for extraction.

## Scope and support

Device checks across builds covered initial resource import, starter and max-level saves, the bridge, sign-in, supply rotation and same-key updates. Coverage varies by stage and device. Review the [known limitations](docs/KNOWN_ISSUES.md), [source guide](docs/source.md) and [changelog](CHANGELOG.md). For help, [open an issue](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/issues) with the version, device, Android version, reproduction steps and redacted screenshots.

This unofficial preservation project is for personal study and historical exploration. Supply materials you are entitled to use. Original project code is licensed under [MIT](LICENSE). See [NOTICE](NOTICE.md) for assets, binaries and third-party components. Please do not distribute assembled game files, saves or signing credentials.

Thanks to **@Hssssssssi**, **@你为什么不笑**, everyone who contributed or tested, and the AI assistants used in development.

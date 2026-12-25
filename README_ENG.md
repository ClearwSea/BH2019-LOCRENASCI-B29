<div align="center">
  <img src="docs/assets/logo.png" alt="BH2019-LOCRENASCI-B29 Logo" width="164"><br>
  <h1>BH2019-LOCRENASCI-B29</h1>
  <p>Honkai Impact 3rd · 2019 standalone edition for Android JP V2.9, with an embedded Python server, Chinese resources and local saves.</p>

[简体中文](README.md) | English

  <p>
    <img src="https://img.shields.io/badge/platform-Android%20A32%20%2B%20X86-007ec6" alt="Platform">
    <img src="https://img.shields.io/badge/runtime-Python-3776ab" alt="Runtime">
    <a href="https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/latest"><img src="https://img.shields.io/github/v/release/ClearwSea/BH2019-LOCRENASCI-B29" alt="Latest Release"></a>
    <a href="https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/latest"><img src="https://img.shields.io/github/downloads/ClearwSea/BH2019-LOCRENASCI-B29/total" alt="Total Downloads"></a>
    <a href="LICENSE"><img src="https://img.shields.io/github/license/ClearwSea/BH2019-LOCRENASCI-B29" alt="License"></a>
  </p>

  <p>
    <a href="https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/latest">📥 Download Main Package</a> ·
    <a href="https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases/latest">🧱 Download Universal Base</a> ·
    <a href="#start">🚀 Quick Start</a> ·
    <a href="#build">🛠️ Build Instructions</a> ·
    <a href="#tested-devices">📱 Will It Run on My Device?</a> ·
    <a href="#source">📖 Docs &amp; Source</a> ·
    <a href="https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.en.md">🤖 Agent Guide</a> ·
    <a href="https://github.com/ClearwSea/BH2019-LOCRENASCI-B29">⭐ Star this repository</a>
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

## Overview

**BH2019-LOCRENASCI-B29** builds an offline Android client for the 2019 Japanese V2.9 release of Honkai Impact 3rd. One Windows build produces **A32** for phones and **X86** for emulators (experimental). The game and its Python server run on the same device.

The [universal Windows builder](https://github.com/ClearwSea/BH-LOCRENASCI-Builder) supplies the shared offline toolchain. This repository contains the project-owned V2.9 source and supplies the version-specific main ZIP through [Releases](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/latest). Import that ZIP into the base. See the [changelog](CHANGELOG.md) for version history.

> [!NOTE]
> - **AI / LLM / Agent** — Read the [universal guide](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.en.md) ([中文](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.md)) and [B29 guide](docs/agent-guide.en.md) ([中文](docs/agent-guide.md)) first. Confirm the target version and available inputs with the user.
> - This project uses **VIBECODING**. See the device list below for test coverage. Some modes are still under development.
> - The repository may lag behind ongoing development. You are welcome to fork and extend it.
> - [Report issues](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/issues) with the full launcher version (e.g. `B29-V0.3.0`), device model or emulator version, Android version, reproduction steps and screenshots with personal information removed.

## ✨ Features

- **Local Python server for V2.9** — [Gameplay modules](server29/modules29/) handle login, dispatch, the bridge, characters, equipment, stigmata, story stages, Chronicles, Open World, Abyss, Memorial Arena, forging, supplies, events and notices.
- **Build-time resource adaptation** — The builder combines the Japanese APK and 190 OBB with the Chinese V2.9 resource directory and localized data and artwork from the separate supplement.
- **Android launcher and built-in tools** — Edit, import and export saves. Start with or without the tutorial or use a max-level save. GM controls include damage multipliers, supply selection and same-category shop replacements.
- **Gameplay and progression** — Restoration work covers stage drops, fragments, missions, daily activity, monthly sign-in and missed rewards, forging, base and dorm management, expeditions, exploration, Open World errands and mech production.
- **Two Abyss modes** — Choose Infinity Abyss or Dirac Sea each period. GM can reopen the selection while retaining separate progress and reward records for both modes.
- **Simulated rivals** — Captains climb, compete and use items locally. Choose Standard, Light or Peaceful under GM → 深渊与战场 → 深渊.
- **Story** — Chapter 1 first clears bring you to at least Level 7 after Normal 1-15. Some missing Japanese lines in Chapters 1 and 2 use existing Chinese recordings.
- **Historical supplies** — Switching themes updates pools, titles, guarantee portraits and posters. Selected themes use animated layouts with static fallbacks. Offline schedules, reward weights and refresh times may differ from the original service.
- **GUI and command line** — Both use the same inputs and signing key for both APKs.
- **Multiple versions** — Import B29 alongside B19 and B24 in the [universal base](https://github.com/ClearwSea/BH-LOCRENASCI-Builder). Switch versions or roll back while keeping settings and keys separate.

## ⚠️ Requirements and limitations

> [!CAUTION]
> **Assets and licensing**
>
> Supply the original clients and game resources separately. Official tables, native libraries and media come from external inputs. The separate `BH2019-LOCRENASCI-B29-Supplements` archive contains localization data, offline templates, icons, notice headers, supply posters bridge banners, 17 Chinese story videos and the Chinese V2.9 promotional video. Its contents are checked at build time and excluded from the source, main ZIP, CI and MIT license.
>
> This unofficial preservation project is intended for personal study, research and nostalgia. Use inputs you have permission to use. Game assets belong to their respective rights holders. Please do not sell or upload finished builds, private saves or signing files.

> [!WARNING]
> **Saves, signing keys and reference hashes**
>
> - **Export your save before upgrading.** Save changes take effect when you start the game. Keep a copy outside the app before replacing a save, uninstalling or clearing data.
> - **Keep the signing key.** Android requires the original signature for an in-place update. Back up `user-data/keys/bh2019/` before migrating the base. Keep keys and passwords private.
> - **Check the hashes.** A different whole-APK SHA-256 triggers a warning. Required files must still pass verification. The original JP 190 OBB must match exactly. Checks also cover original CN tables, their localized counterparts and build outputs.

> [!TIP]
> **Disk space**
>
> Allow at least **12 GB** for temporary files, intermediate APKs and outputs, or **6 GB each** if temporary files and outputs are on separate drives. Allow additional space for input files, supplements and the base. The phone needs room to transfer, install and unpack the resources.

<a id="start"></a>

## 🚀 Quick Start

| Method | Where to start |
| --- | --- |
| **Windows GUI (recommended)** | Check the [B29 release](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/latest) for the minimum [builder version](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases/latest). Download the main and supplemental ZIPs. |
| **Command line** | Run the base Python from the repository root. Follow [source and build verification](docs/source.md) and the commands below. |
| **Read or extend the source** | Start with `server29/modules29/`, `tools/packager29/` and `android-host29/`. See the [source guide](docs/source.md) for test inputs. |
| **Work with an agent** | Open this repository as the working directory and specify your goal and input versions. See [development conventions](AGENTS.md) and the [B29 guide](docs/agent-guide.en.md). |

<a id="build"></a>

## 🧱 Windows builder setup and updates

| File | Source | Purpose and updates |
| --- | --- | --- |
| `BH-LOCRENASCI-Builder-Base-Windows-x64.zip` | [Builder release](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases/latest) | Extract and run `构建器.exe`. V0.3.0 uses [1.1.1](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases/tag/v1.1.1) or a compatible version. |
| `BH2019-LOCRENASCI-B29-Builder-Main-v0.3.0.zip` | [B29 release](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/latest) | Import the main ZIP for the GUI, server, patches and rules. |
| `BH2019-LOCRENASCI-B29-Supplements-v0.3.0.zip` | [B29 V0.3.0](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/tag/v0.3.0) | Select this ZIP in the B29 GUI for localized data, templates, artwork and Chinese videos. See [NOTICE](NOTICE.md). |
| `SHA256SUMS.txt` | Each release page | Check the base separately. Verify both B29 ZIPs against the V0.3.0 checksums. Download both even if you already have the V0.1.0 supplement. |
| `client-resources.zip` | Generated locally | Import on the phone with the APK from the same build. |

- **First run** — Extract the base to a short path such as `C:\BH3Builder`. Deep paths can prevent Android tools from starting. Run `构建器.exe`, click **导入构建主包** to import the main ZIP, select B29, then click **打开构建界面**.
- **Update and rollback** — Keep a compatible base and import the new main ZIP. If the toolchain check fails, follow the release requirements. Choose **恢复上一版** to revert the main package. Settings, keys and logs stay in `user-data/`. Rebuild and install the APK to update the game.
- **Migrate an existing installation** — Back up `user-data/`, including `keys/`, and copy it to the new base root. Review tool and output paths before importing the main package.
- **Keep the two B29 ZIPs intact.** GitHub’s automatically generated Source code archives cannot be imported into the builder.

## 📦 Build inputs and installation

| Required input | Purpose |
| --- | --- |
| **1. JP V2.9 APK** | `com.miHoYo.bh3rdJP.apk` supplies the Android client and 32-bit ARM and x86 native libraries. |
| **2. JP 190 OBB** | Use the original `main.190.com.miHoYo.bh3rdJP.obb` expansion file without extracting it. |
| **3. CN V2.9 resource directory** | Select `com.miHoYo.enterprise.NGHSoD/files`. Preserve `Data/data`, `Resources`, `StreamingAsb` and `assets` for tables, art and media. |
| **4. Supplemental ZIP** | Select the matching ZIP under **B29 补充包** for localization, templates and images. See [NOTICE](NOTICE.md). |

### Which files should I download?

Get all three files from the [reference share](https://drive.google.com/drive/folders/1U5uptCrXs0wvHlpjF-bbF88SvTM2kHvV?usp=sharing). Skip 7.x PC assets. Share names may differ from the originals above. Check contents instead of renaming mismatched files.

| Shared file | Builder input |
| --- | --- |
| `V2.9日服.apk` | Select the original file as the JP APK |
| `V2.9日服.obb` | Select the intact JP 190 OBB. It must pass the integrity check |
| `V2.9国服Resources.zip` | Extract and select `files` containing `Data/data`, `Resources`, `StreamingAsb` and `assets`. Skip the sibling `cache` folder |

Allow space for all three downloads, the extracted folder and the build. On the device import the resulting `client-resources.zip`, never the CN input ZIP.

Supply the first three inputs yourself. See [client references](#clients). You can import a compatible V2.9 JSON save on the phone later.

### Choose a build target

| Build target | CLI argument | APK output |
| --- | --- | --- |
| A32 phone (`armeabi-v7a`) | 32-bit ARM support | `BH2019-LOCRENASCI-B29-v0.3.0-A32.apk` |
| X86 emulator (`x86`) | 32-bit x86 support | `BH2019-LOCRENASCI-B29-v0.3.0-X86.apk` |

Both APKs are built together. There is no native 64-bit build. Select the four inputs and **输出目录**, then click **开始构建**. Paste long paths directly into the fields. Use **打开输出目录** to open the result or **复制输出路径** to copy the path into Explorer.

Keep `client-resources.zip` (OBB and resources) and `receipt.json` (signing certificate information and file digests) alongside both APKs in `B29-v0.3.0/`.

For command-line builds, open PowerShell at the repository root. Set `$base` to the base directory, `$main` to the main ZIP, `$jp`, `$obb`, `$cn` and `$sup` to the four inputs above, and `$out` to a new empty output directory.

```powershell
$py = Join-Path $base 'tools/python/python.exe'
& $py -B tools/release29/materialize.py $main $sup build/review
& $py -B -s build/review/app/build29.py --base $base --apk $jp --obb $obb --cn $cn --sup $sup --out $out
```

The first step checks the release files against the source and prepares `build/review`. The second signs the build with the key under `user-data/keys/bh2019/`. A source checkout alone is insufficient. See [source and build verification](docs/source.md).

### Install and update

1. Use Android 7.0 or later with 32-bit ARM (A32) or 32-bit x86 (X86) support. Transfer the matching APK and the shared `client-resources.zip` from the same build to the device.
2. Install the APK, open **崩坏3·2019 独立版** and check the launcher version (`B29-V0.3.0 [A32]` or `B29-V0.3.0 [X86]`). If installation fails, check architecture and signing compatibility before uninstalling or clearing data.
3. Import `client-resources.zip` in the launcher. Wait for completion. You do not need to extract it or copy the OBB separately.
4. Use **存档编辑** to create a starter or max-level save or import a compatible save. Check the selected save and start the game. Read and respond to the user agreement if prompted.

**Upgrading to V0.3.0** requires both new ZIPs. Use the original signing key and import the newly built `client-resources.zip` in the launcher, even on an existing installation. The 17 Chinese story videos and the Chinese V2.9 promotional video are in the new supplement. Previously watched or skipped videos may stay marked as viewed. Allow another 300 MB for voice processing. See [known limitations](docs/KNOWN_ISSUES.md) before rolling back.
5. For import errors, long paths and sign-in issues, see [known limitations](docs/KNOWN_ISSUES.md).

<a id="tested-devices"></a>

## 📱 Will It Run on My Device?

### Phone or emulator?

Requires Android 7.0 or later. Choose **A32** for phones that run 32-bit ARM apps. Choose **X86** (experimental) for emulators that run 32-bit x86 apps.

### Tested Android phones

| Phone | OS | Processor | RAM | Target |
| --- | --- | --- | --- | --- |
| OPPO PDRM00 | Android 12 | Snapdragon 865 | 8 GB | A32 |

### Tested emulators

| Emulator | OS | Target | Coverage |
| --- | --- | --- | --- |
| LDPlayer 14.0.29.0 | Android 14 | X86 | Resource upgrade, bridge and notices |
| LDPlayer 9.5.39.0 | Android 9 | X86 | Earlier test build |

The Android 12 phone and Android 14 emulator both imported the new resources over the previous resource layout and displayed the notice on the bridge. Earlier builds also covered Android 9 and clean installation. See [known limitations](docs/KNOWN_ISSUES.md).

### What if my device isn’t listed?

Check whether your system can install Android APKs and run 32-bit ARM apps natively or through translation. The brand or a 64-bit label alone cannot tell you. On a 64-bit-only system without working translation, try a listed emulator.

<a id="source"></a>

## 📚 Documentation and Source

<details>
<summary>🧭 Source directory guide</summary>

| Location | Contents |
| --- | --- |
| [`server29/server29.py`](server29/server29.py) | Local server entry point, with handshake, framing, game dispatch and save handling in the same directory |
| [`server29/modules29/`](server29/modules29/) | V2.9 gameplay modules, including login, bridge, battles, supplies, notices and GM |
| [`android-host29/app/src/main/`](android-host29/app/src/main/) | Android launcher, resource import, Chaquopy and embedded service host |
| [`tools/packager29/`](tools/packager29/) | Client compatibility patches, asset processing and APK assembly tools |
| [`tools/release29/app/launch_gui.py`](tools/release29/app/launch_gui.py) | Desktop GUI entry point |
| [`tools/release29/app/build29.py`](tools/release29/app/build29.py) | Command line entry point, input checks, build steps, signing and receipts |
| [`tools/release29/materialize.py`](tools/release29/materialize.py) | Check both release ZIPs against source and prepare the review directory |
| [`server29/tests/`](server29/tests/) | Server, progression and gameplay tests |
| [`tools/release29/test_release29.py`](tools/release29/test_release29.py) | Package and build tests. See [source and verification](docs/source.md) for prerequisites |

</details>

<a id="clients"></a>

<details>
<summary>🔎 Client references (third-party information)</summary>

This project does not distribute the original clients or complete game resources. Third-party information is for reference only. Availability and version accuracy depend on the original provider. All three links lead to the same Google Drive folder maintained by a third party.

| Reference | Third-party information |
| --- | --- |
| JP Android V2.9 APK | [External link · Use caution](https://drive.google.com/drive/folders/1U5uptCrXs0wvHlpjF-bbF88SvTM2kHvV?usp=sharing) |
| JP Android V2.9 190 OBB | [External link · Use caution](https://drive.google.com/drive/folders/1U5uptCrXs0wvHlpjF-bbF88SvTM2kHvV?usp=sharing) |
| CN Android V2.9 external resources (files) | [External link · Use caution](https://drive.google.com/drive/folders/1U5uptCrXs0wvHlpjF-bbF88SvTM2kHvV?usp=sharing) |

</details>

## 🔗 Related projects

- [BH-LOCRENASCI-Builder](https://github.com/ClearwSea/BH-LOCRENASCI-Builder) — Shared offline Windows builder for importing and switching between 2017, 2018 and 2019 packages.
- [BH2017-LOCRENASCI-B19](https://github.com/ClearwSea/BH2017-LOCRENASCI-B19) — Android V1.9 (2017).
- [BH2018-LOCRENASCI-B24](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24) — SEA Android V2.4 (2018).

## ❤️ License and acknowledgements

Project-owned source code is licensed under [MIT](LICENSE), copyright **ClearwSea**. Game clients, official tables, media and supplemental packs remain the property of their respective rights holders. See [NOTICE](NOTICE.md).

Thanks to everyone who contributed development, research, testing and feedback, especially **@Hssssssssi** and **@你为什么不笑**, and to ChatGPT, DeepSeek, Claude and Gemini for assistance with code, analysis and documentation.

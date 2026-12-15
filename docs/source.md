# 源码与构建复核 / Source and build verification

源码包含 Android 宿主、Python 运行时、业务模块、测试、资源适配工具和版本构建入口。原始客户端、数据表、离线模板、预编译宿主和版本差异清单由外部材料与发布附件提供。仅克隆源码无法生成游戏。

## 复核 V0.2.0

在 Windows x64 上使用 [1.1.1 底座](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases/tag/v1.1.1) 自带的 Python，从仓库根目录执行。`$main` 指向 [V0.2.0 主包](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/tag/v0.2.0)，`$sup` 沿用 [V0.1.0 正式版补充包](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/tag/v0.1.0)。`$base` 指向底座根目录。`$jp`、`$obb`、`$cn` 是 [README](../README.md#build) 所列原始材料。`$out` 为新输出目录。

```powershell
$py = Join-Path $base 'tools/python/python.exe'
& $py -B tools/release29/materialize.py $main $sup build/review
$env:B29_RELEASE_APP = (Resolve-Path build/review/app).Path
& $py -B tools/release29/test_release29.py
& $py -B -s build/review/app/build29.py --base $base --apk $jp --obb $obb --cn $cn --sup $sup --out $out
& $py -B tools/release29/verify.py --main $main (Join-Path $out 'B29-v0.2.0')
```

复核工具会核对两份附件与仓库源码，将 `plan.json`、`host.zip` 和 `x86-host.zip` 与源码及补充数据组装进新目录。测试通过后，构建器用同一个本地密钥签名两份 APK。证书不同会改变整包摘要。最后一步对照 `receipt.json` 与主包清单复核两份 APK 和共用资源包。请保留本地签名。重建宿主与资源配方需要维护者的基线输入和工具环境，普通构建无需运行 `package_dual.py`。

## 目录与测试

- [server29](../server29/) 中的模块处理存档、登录、玩法和结算。`build/review/server29` 是本地复核副本，包含所需模板和表。测试如需抓包样例请自行准备，未随仓库提供。
- [android-host29](../android-host29/) 管理资源导入和进程生命周期。[packager29](../tools/packager29/) 包含编译、素材和补丁工具。
- [release29](../tools/release29/) 中的 `app` 是底座入口源码。发布内容按 SHA-256 严格配对，勿将不同版本的清单、脚本与宿主混用。

**English** · Use the V0.2.0 main ZIP and the original V0.1.0 supplement with Builder 1.1.1 on Windows x64. Supply your own JP APK, OBB and CN directory. The commands check the release against source, run the release tests, build both APKs with the same local signing key and verify both APKs and the shared resource ZIP. Rebuilding the underlying host and historical asset recipes requires additional maintainer inputs.

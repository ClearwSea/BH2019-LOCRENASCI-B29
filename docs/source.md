# 源码与构建复核 / Source and build verification

源码包含 Android 宿主、Python 运行时、业务模块、测试、资源适配工具和版本构建入口。原始客户端、数据表、离线模板、预编译宿主和版本差异清单由外部材料与发布附件提供。仅克隆源码无法生成游戏。

## 复核 V0.1.0

在 Windows x64、Python 3.11+ 和 [1.1.1 底座](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases/tag/v1.1.1) 环境下，使用仓库根目录作为工作目录。`$main` 与 `$sup` 指向[同一版发布](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/latest)的两份 ZIP。`$base` 指向底座根目录。`$jp`、`$obb`、`$cn` 是 [README](../README.md#build) 所列原始材料。`$out` 为新输出目录。

```powershell
$py = Join-Path $base 'tools/python/python.exe'
& $py -B tools/release29/materialize.py $main $sup build/review
& $py -B -s build/review/app/build29.py --base $base --apk $jp --obb $obb --cn $cn --sup $sup --out $out
```

第一步核对两份附件、仓库中构建代码与运行时源文件，将主包所含 `plan.json` 和 `host.zip` 与源码及补充数据组装进新目录。第二步在本机签名，证书不同会改变 APK 摘要。对照 `receipt.json` 和实际文件，保留本地签名。若要从头重做资源适配，需要维护者的原始基线输入和工具环境。`prepare.py`、`host29.py` 与 `refresh.py` 用于维护流程，使用者无需运行。

## 目录与测试

- [server29](../server29/) 中的模块处理存档、登录、玩法和结算。`build/review/server29` 是本地复核副本，包含所需模板和表。测试如需抓包样例请自行准备，未随仓库提供。
- [android-host29](../android-host29/) 管理资源导入和进程生命周期。[packager29](../tools/packager29/) 包含编译、素材和补丁工具。
- [release29](../tools/release29/) 中的 `app` 是底座入口源码。发布内容按 SHA-256 严格配对，勿将不同版本的清单、脚本与宿主混用。

**English** · Run the commands above from a clean checkout with Windows x64, the matching release ZIPs and user-supplied JP APK, OBB and CN directory. The first command verifies source bytes against the release and stages external inputs. The second builds using the base's local signing key. Rebuilding the underlying host and historical asset recipes requires additional maintainer inputs.

# 源码与构建复核 / Source and build verification

源码包含 Android 宿主、Python 运行时、业务模块、测试、资源适配工具和版本构建入口。原始客户端、数据表、离线模板、预编译宿主和版本差异清单由外部材料与发布附件提供。仅克隆源码无法生成游戏。

## 复核 V0.3.0

在 Windows x64 上使用 [1.1.1 底座](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases/tag/v1.1.1) 自带的 Python，从仓库根目录执行。`$main` 指向 [V0.3.0 主包](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/tag/v0.3.0)，`$sup` 指向同一发布页的 V0.3.0 补充包。`$base` 指向底座根目录。`$jp`、`$obb`、`$cn` 是 [README](../README.md#build) 所列原始材料。`$out` 为新输出目录。

```powershell
$py = Join-Path $base 'tools/python/python.exe'
& $py -B tools/release29/materialize.py $main $sup build/review
$env:B29_RELEASE_APP = (Resolve-Path build/review/app).Path
& $py -B tools/release29/test_release29.py
& $py -B -s build/review/app/build29.py --base $base --apk $jp --obb $obb --cn $cn --sup $sup --out $out
& $py -B tools/release29/verify.py --main $main (Join-Path $out 'B29-v0.3.0')
```

复核工具会核对两份附件与仓库源码，将 `plan.json`、`host.zip` 和 `x86-host.zip` 与源码及补充数据组装进新目录。测试通过后，构建器用同一个本地密钥签名两份 APK。证书不同会改变整包摘要。最后一步对照 `receipt.json` 与主包清单复核两份 APK 和共用资源包。请保留本地签名。重建宿主与资源配方需要维护者的基线输入和工具环境，普通构建无需运行 `package_dual.py`。

V0.3.0 的 [media29.py](../tools/release29/media29.py) 供维护者核对视频、索引和补充包。主包按清单读取 17 段国服剧情动画、中文版 PV 及视频索引，生成共 263 项的共享资源 ZIP。原始 190 OBB 保持不变。升级导入时先验证所选资源包，只有原始旧索引及其带补给条目的版本可迁移。等全部资源通过校验后再切换索引。

## 目录与测试

- [server29](../server29/) 中的模块处理存档、登录、玩法和结算。`build/review/server29` 是本地复核副本，包含所需模板和表。测试如需抓包样例请自行准备，未随仓库提供。
- [android-host29](../android-host29/) 管理资源导入和进程生命周期。[packager29](../tools/packager29/) 包含编译、素材和补丁工具。
- [release29](../tools/release29/) 中的 `app` 是底座入口源码。发布内容按 SHA-256 严格配对，勿将不同版本的清单、脚本与宿主混用。

**English** · Use the V0.3.0 main ZIP and the V0.3.0 supplement with Builder 1.1.1 on Windows x64. Supply your own JP APK, OBB and CN directory. The commands check the release against source, run the release tests, build both APKs with the same local signing key and verify both APKs and the shared resource ZIP. Rebuilding the underlying host and historical asset recipes requires additional maintainer inputs.

## 历史开发流程 / Earlier development workflow

以下是早期候选包的构建记录。复核 V0.3.0 请使用本页开头的命令。The candidate steps below are historical. For V0.3.0 use the commands above.


在已备齐 server29/fixtures 和静态表的维护者工作区，使用已有 V0.2.0 构建目录（含原回执和三个输出文件）、原签名底座、空的新路径及自备国服 3.0 或 3.3 APK。以下命令会生成两个本地测试 APK 和共用资源 ZIP。保留日服原始 OBB 和版本 PV，仅接受清单中逐文件 SHA-256 匹配的 17 段外置剧情视频。

```powershell
$py = Join-Path $base 'tools/python/python.exe'
& $py -B tools/packager29/story_candidate.py $previousOutput $base $newDirectory $cnApk
```

如需使用自备的 2.9 中文版宣传片，在上述命令末尾追加 `--pv "$preparedPv"`。R113 本地测试片保留 30 fps 源片第 119 帧起的全部内容，以 48 kHz 音轨第 190400 个采样点为起点，保留水印及春节活动。仅新增外置 `Video/PV.mp4` 与索引记录，原 OBB、PV0 和 start 不变。未指定该选项时沿用日服 PV。

R129 起，候选包使用底座 Python 中的 UnityPy 同步两份 APK 的新手引导表。原包的表必须一致。表结构或目标条目的原值不符时停止构建。V0.3.0 正式主包按配方生成相同的引导表，并从同版补充包读取中文视频。

**English** · Use the Builder Python environment with UnityPy for both architectures. The build checks the source tutorial rows before editing them. Append `--pv "$preparedPv"` to include a locally prepared 2.9 trailer. This adds an external PV.mp4 and its index entry, preserving the OBB, PV0 and start.

### 主线长程回归 / Extended story audit

在仓库根目录指定临时测试目录后分别运行以下命令。使用独立新档，按每章终点逆推主线前置，体力不足时按缺口模拟自然恢复。普通主路线 155 关要求不回刷、不等体力。加上 `--all-stages` 时继续检查支线、困难和噩梦。只模拟服务器胜利结算、重复提交与章节重载，不代表真实战斗难度或包含每日任务的养成速度。

```powershell
$env:BH3_P1_TEST_DIR = $scratch
python -B server29/tests/story_route_audit.py
python -B server29/tests/story_route_audit.py --claim
python -B server29/tests/story_route_audit.py --all-stages
```

**English** · The second run claims eligible story missions. Each run checks the 155-stage path without grinding or waiting, retries settlements and reloads between chapters. The third run adds all remaining stages with simulated stamina recovery. These are server simulations.

首章普通 1-5 补齐绯红，舰长 9 级补齐战车。连续通关经验按下方 R118 规则执行。上述规则依据客户端提示和关卡表离线实现。首次主数据同步会检查既有进度及已完成的新手剧情引导，建议先用隔离档复核。活动、开放世界引导不因等级达标批量发奖。

**English** · For maintainer QA, supply the original V0.2.0 output directory with its receipt, the signing base, a new destination and a CN 3.0 or 3.3 APK. The local workspace needs the runtime fixtures and tables. The command builds both APKs and one shared ZIP. It checks the 17 external story videos by hash and preserves the JP expansion and version PV. Offline progression grants the starter characters at normal 1-5 and captain level 9 and applies the R118 progression rules below. Main data sync reconciles existing saves. Test migration on an isolated save.

### R115 任务与存档 / R115 mission saves

常驻剧情、编年史和章节星级奖励要求整笔入库。容量不足时，清理背包后可重新领取。日常任务和每日、每周活跃奖励的溢出部分独立保存在 `mission_pending` 中，下一次主数据同步会重试。已达到的穿戴、装备和部分周期成绩目标由 `story_earned` 保留，领奖资格与当前任务列表一致。

旧档首次同步时按已领取的剧情任务检查装备。若背包内没有对应装备或其进化形态，按离线补偿规则补一件，满仓延后。旧档缺少完整的出售、分解记录，可能补回玩家主动处理的装备。处理结果记入 `mission_gear_delivered`，避免重复补发。不能从领取记录确认历史损失的消耗品不追补。时序旋涡入口仍关闭，9801 只接受已有开启证据。

**English** · Permanent mission rewards require enough space for the whole payout. Daily and weekly overflow stays pending across resets. Previously earned equipment objectives survive inventory changes. A legacy save may receive one replacement for a claimed story item if neither it nor an evolved form remains. This can replace previously sold gear because old saves lack disposal history. Consumables are not reconstructed from claim history. The Dungeons entrance remains unavailable.

### R116 养成与掉落 / R116 growth and drops

角色卡、里程碑与碎片解锁共用入队逻辑。只有碎片的角色无法作为自有角色出战。经验材料批量使用时，角色按舰长等级允许的经验上限、装备按当前形态满级所需经验扣除，最后一件材料仍整件消耗。装备强化的金币费用沿用离线规则。需要同类武器的进化配方要求提交具体实例，不能消耗已穿戴、受保护、训练中或编年史绑定的武器。

主线、编年史和曜日结算按开战时的掉落清单核验。胜利时保证首通奖励，普通掉落仍需上报拾取。上述关卡掉落和开放世界剧情、事件奖励的溢出部分进入 `mission_pending`，主数据同步时重试。未记录的历史掉落无法追溯。回归入口为 `server29/tests/test_growth116.py`。

**English** · Recruitment preserves fragments and grants one starter weapon. Only owned characters can fill normal battle slots. EXP feeds stop at the current cap and consume the final item whole. Evolution recipes that use spare weapons require eligible inventory instances. Story, Chronicles and weekday stages validate pickups against the battle plan and guarantee first-clear rewards on victory. Overflow from these drops and open-world story and event payouts is retried on main data sync. Missing historical drops cannot be reconstructed.

### R117 主线准入与进度 / R117 story access and progress

主线地图、战斗、复活、次数重置和难度入口任务使用同一份通关记录。新关要求舰长等级达标、开放对应难度、满足表内全部前置和同章同难度的星数。只有进度达到关卡规定值的记录才算通关，挑战编号去重后计星。旧档已通关关卡保留重玩资格，仍需满足等级和次数限制。普通章节完成标记按章节终点重算，单独的标记不再解锁关卡。

困难入口结合普通 10205 和任务 10041 对应的 10206，噩梦入口要求困难 20101 和 20220。旧档保留已获难度资格和领奖记录。按 2.9 配置，第八至十一章普通首关仍以 10101 和舰长 29 级为条件。第七章 702 区域的困难和噩梦各只有一关，离线将三档奖励门槛从 2、4、6 星调整到 1、2、3 星，保留奖励编号和领取索引。原客户端的门槛文字尚未复核。

**English** · Stage selection and battle requests now share the same level, difficulty, prerequisite and medal checks. Chapter completion follows normal story endpoints. Existing clears remain replayable within level and attempt limits. The JP table allows normal chapters 8–11 after 10101 at captain level 29. For the single-stage hard and nightmare versions of act 702, the offline server uses one, two and three medals for the existing reward tiers. Client labels remain unverified.

### R118 离线开荒节奏 / R118 offline progression

舰长升级表、等级门槛、自然恢复速度和每日次数保持原值。普通第二章至第七章入口按连续首通数，在相邻等级门槛之间分配累计经验。困难和噩梦分别统计不要求星数的已通关关卡，以各自下一批关卡开放等级计算经验下限，最高分别到 60 和 76 级。三条线取最高下限，按现有总经验只补差额。旧档在主数据同步时检查，不追发过去的体力返还、金币或出战经验。

|首通范围|出战角色经验倍率|金币倍率|体力返还|
|---|---:|---:|---:|
|普通第一章|1|1|无|
|普通第二章|5|1|无|
|普通第三、四章|8|2|无|
|普通第五至十一章|5|2|无|
|困难|4|2|一半，向下取整|
|噩梦|6|2|一半，向下取整|

入场仍需备足原价体力，日常按原价记录。返还只随首通胜利结算，升级赠送的体力可以超过自然恢复上限。复刷与远征不享受首通倍率或返还。二者按关卡展示池抽一次，材料或碎片占 74%，装备占 1%，空掉占 25%。缺失的品类仍为空，困难和噩梦的养成道具另见 R122。这些是离线平衡参数，未确认历史线上概率。

**English** · The offline server interpolates cumulative captain EXP between normal story gates. Hard and nightmare use separate counts of unique clears without medal requirements. Only the gap to the highest applicable target is credited. Older saves receive this EXP reconciliation on main sync. Combat training, coin boosts and stamina rebates apply only to new first wins. Hard and nightmare refund half the original cost rounded down, after full daily credit. Repeat and expedition draws use 74% materials or shards, 1% gear and 25% empty. An absent category yields nothing.

### R120 开放世界 / R120 open world

普通激活天命总部要求舰长 50 级及剧情 308。剧情按轮回等级、前置、接取、进度和完成回执校验，轮回奖励按本图顺序领取。旧档保留既有回执，不推测过去由激活补写的剧情是否实际完成。

以下采用离线规则，历史线上时间和倍率未确认。

- 仅可接取本图候选，进行中及待领奖共用地图表的 5 个槽位，按 slot_cost 占用。接取时按 stamina_cost 扣体力，完成时计入日常消耗，进行中放弃按实扣值退一次。既有委托不追扣，无扣费记录不退款。跨图无效旧委托从该图列表移除。
- 总部剧情按奖励表芯片数计科技，至少按 1 枚计算。总部委托按表中芯片数与体力成本除以 5 向上取整的较大值计算，每枚折合 500 经验，不额外向背包发放芯片。事件按上报的实际芯片数计，同一事件只结算一次。没有独立的地图采集点及掉落清单可供逐点复核。
- 北京时间周一 04:00 清理已领委托、候选和挑战积分，恢复 99 次候选刷新及 5 次机甲防守。保留未完成、已完成待领、关键委托领奖资格、一次性事件、冒险等级、科技和防守最佳评级。无周标记的旧档首次按本周接入，下一周释放已领委托。历史已被覆盖的最高评级不可恢复。

回归入口为 `server29/tests/test_world120.py`。测试使用隔离存档与模拟时钟。

**English** · HQ activation requires level 50 and story 308. Story completion and ordered cycle claims require prior progress. Offered quests debit stamina once on acceptance and refund the recorded cost only on cancellation before completion. HQ commissions grant research EXP based on the greater of chip drops and the stamina cost divided by five, rounded up. Monday 04:00 UTC+8 resets completed commissions, offers, challenge score and defense attempts. Outstanding rewards and best defense grades persist. Timing and research rates are offline assumptions.

### R121 任务历史和补领 / R121 mission history

任务页每次只显示一个当前组。每组全部任务都已领取才计完成。达到表中关闭等级时，未达标条件可以跳过，当前组已达标的未领奖励仍可直接领取。强制前置组仍要达标并领奖。存档中的 `story_cursor` 保留推进位置，旧档用后续领取记录辅助判断已越过的可跳过组。

存档时检查尚未展示的装备穿戴和强化、技能、编年史挑战、战场、深渊和开放世界等条件。按单期最高总分记录战场成绩，跨期不相加。离线规则将同难度的无限深渊和狄拉克之海有效成绩用于深渊目标。旧档在主数据同步时依据现存记录追认，不能重建已被覆盖且无回执的历史。委托按同图有效完成单数与既有计数的较大值确认。

已经越过的组后来达标时，按任务生成一封无到期时间的补领邮件。邮件和任务使用同一份领取记录，附件整笔入库，空间不足时清理后重试。未达标不发奖。该邮件路径为离线实现，技能点数量另在正文列明。回归入口为 `server29/tests/test_story121.py`。

**English** · Only fully claimed steps count as finished. Optional expired objectives no longer reopen earlier steps. Late achievements create non-expiring in-game mail with the same claim receipt as the mission. A full inventory leaves the payout available for retry. Historical credit uses surviving evidence, including the best single arena period and equivalent abyss tiers in both modes.

### R122 中后期养成供给 / R122 training supplies

困难和噩梦主线按关卡展示池增加指定养成道具。下表各列按困难、噩梦顺序列出。首通保底取原有同类首行和表中数量的较大值，独立奖励行不变。经验材料已有首通行时按倍率计算，缺行按该倍率对应的件数补入。复刷和远征保底与 R118 随机抽取并存。普通主线沿用 R118。

|展示道具|首通|复刷保底|
|---|---|---|
|角色碎片|3、5，困难 10302 为 12|1、2|
|9003 / 9004|4、6 / 12、18|2、3 / 4、6|
|4004、4008、4012|各 1|无|
|5005 至 5024|3、4|各 1|
|1003 至 1005 / 1006 至 1008|3、4 倍 / 4、5 倍|各 2|

每章第一幕第三档星级奖励在困难增加 2 技能点及 5 件 2005，噩梦增加 3 技能点及 5 件 2008。第三章起噩梦该档另有 1 件 6001。沿用星级回执，背包满时清理后重试。旧档可复刷并领取尚未领取的档位，已结算首通和已领取档位不追发。以上数量为离线平衡假设。回归入口为 `server29/tests/test_story122.py`。

**English** · Hard and nightmare add training supplies from each stage’s display pool. Repeat wins and expeditions keep the R118 draw alongside guaranteed items. The highest reward tier of each chapter’s first act adds skill points and materials. Existing saves keep their original receipts and active plans. Previously cleared stages and claimed tiers receive no retroactive grants. These quantities are offline estimates.

### R125 邮件补领 / Mail collection

一键收取可以混入已领邮件。回包只列本次实际发放的附件。全已领、同一请求重复编号、未知编号、未领但已过期或背包不足均整批失败，不写入部分奖励。任务和补领邮件共用领奖记录。

Android 冷启动按存档中的 `mail_cache_key` 切换 `mail_backup/<uid>`。无法确认归属的旧版已读缓存放在应用外部文件目录的 `mail_archives/<uid>/legacy`。运行中换档需要重启。R131 同时核对 Unity 中的邮件记录和实际领取凭据。回退到相同标识的旧进度时，失效的本地回执移到 `mail_archives/<uid>/stale-*`。任务领奖和已发附件均保留。

**English** · Bulk collection skips previously collected mail and returns only newly delivered keys. Invalid batches and inventory overflow leave all pending rewards intact. Android startup separates mail by save key, reconciles Unity read flags against the save and archives stale receipts, including after a rollback under the same key. Restart after switching saves.

### R126 装备进化任务 / Evolution objectives

离线规则要求目标装备在进化表中有前置形态，同时满足原星级门槛。95355、95410、95463 首次进化后达标，95440 要求最终四星形态。旧档重新核对前三项未领奖成绩，保留已有领取记录。柯尔特 20 级任务 95356 也能证明已进化。缺少独立证据时，旧的误发邮件编号作废，实际达标后可重新取得资格。已经出售且没有其他记录的装备无法完整追溯。

**English** · Evolution objectives require an upgraded form and the configured rarity. Existing payouts stand. Unclaimed legacy credit is rechecked against inventory and independent progression records. Invalidated mail keys cannot be reused. Sold equipment without surviving evidence may require earning the objective again.

专项回归见 `server29/tests/test_mail_evolution126.py`。

### R127 女武神入队 / Avatar recruitment

客户端请求完整角色列表后，新角色入队时先同步装备，再同步引用该装备的角色。碎片解锁也支持重连后直接操作。武器和战力仍由客户端根据装备实例计算。日服客户端首次入队时的 5002 提示在离线环境中显示为空，登录时仅在 128 回包中将该提示标记为已处理。不会据此写入存档或发放引导奖励。旧客户端实际发送的 5002 报告可重复确认。回归入口为 `server29/tests/test_recruitment127.py`。

**English** · The live roster receives starter equipment before the new character so the client can resolve the weapon and calculate combat power immediately. The offline guide list suppresses the empty JP prompt 5002 without granting rewards or writing a synthetic completion to the save.

### R129–R131 开荒引导与装备同步 / Early progression and equipment

进化保留存档中的装备编号和穿戴关系。客户端先清除旧实例，收到新形态后再刷新角色。进化后继续强化可直接看到新等级上限。武器与圣痕使用同一顺序。

普通 1-5 解锁绯红，9 级解锁战车。1-9 后的补给引导最早在 7 级提供原引导的一张标配补给卡，已完成 1-10 的存档仍有机会领取，是否使用由玩家决定。1-13 的汉娜（上）引导在选择页结束，避免强制卸下现有圣痕。上阵提示区分自由编队与指定试用关，早期档误报的第三人提示可在 9 级后再次出现。背包满时，缺失的初始装备与新角色仍需腾出空间后再同步。

**English** · Evolution preserves the equipment ID used by the save, reloads the new form and refreshes the wearer. Mei still joins after normal 1-5 and Bronya at captain level 9. The original supply ticket is available from level 7 after 1-9, including after 1-10. Spending it is optional. The Hannah tutorial leaves the choice of item to the player. The team tip respects trial rosters. Earlier saves that saw it prematurely can see it again when eligible.

日服 190 客户端在普通 2-3 用开战请求的角色栏发送 501。离线端按当前关卡的 `LevelTrialData` 和 `AvatarTrialData` 将它识别为试用 1281。主线 76 个试用关共用 32 个试用编号，其中 14 关允许额外编入自有角色。试用角色不加入账号，也不使同名自有角色获得经验。原有的试用编号请求仍可使用。模拟流程使用实际角色栏格式，未编入自有角色的试用关只推进舰长经验和关卡成绩。

**English** · The JP 190 client sends suit 501 in the normal party slots on 2-3. The offline server resolves it to trial preset 1281 for that stage. The same lookup covers all 76 story trials, including 14 with personal slots. Presets do not grant ownership or train a matching personal suit. Explicit trial IDs remain supported.

冷启动切换开荒档时，主线入口按该档可进的章节重新定位。宽高比至少为 2 的设备在普通第一、二章尚未打过首关且没有镜头记录时，使用 PDRM00 实测的初始位置。启动时的修正不会接管游戏内拖动。在关卡列表和章节列表间来回切换时，客户端可能清掉这个位置。向右拖动地图可回到首关。

**English** · On a cold save switch the early story shortcut follows the selected save. A wide display with no saved camera position gets an initial hint for an unplayed opening stage in chapter 1 or 2. The client can discard the hint on manual chapter reselection. Drag the map to the right to return to the opening stage.

专项测试见 `server29/tests/test_progression129.py`。使用本地原表运行 `tools/packager29/test_story_cg29.py` 时，`BH3_CG_BASE_APK` 必须指向未修改目标引导条目的源包。

### R132 战斗、编年史与装备 / Stage settlement and loadouts

周末金币关 101601–101604 按胜利时上报的拾取金额结算，受各关上限和金币持有上限约束。缺报计零，超出关卡上限可在原局重新提交。曜日次数只能在活动已开放时兑换。活动券旧档待返余额按背包余量分次领取。试用卡按实际装甲检查重复与觉醒冲突。远征为进行中的实战保留体力和同关次数。

同一场战斗的开局重试沿用原掉落、助战和复活记录。在线时先退出当前战斗才能换关。客户端中断后重新登录，重新进入原关原队可继续，首次有效开局选择其他关卡或队伍视为放弃旧局，已使用的复活费用不退。明确标记为重试的复活请求只返回已有次数。

编年史 38 个挑战关使用北京时间 04:00 的每日刷新。无日期的旧档首次读取保留已用次数，下次换日刷新。普通模式下重置挑战只解除难度选择和队伍绑定，保留通关、勋章、成就、领取记录和当日次数。GM 主动清空进度仍是独立操作。214821–214828 和 214911–214914 的固定经验为 75，原校验上限为 50，允许额外上报恰好 75。受击数缺报仍不计作零。

挑战按入场装备绑定，每区最多累计三名角色。无章节参数的切装请求优先采用最近通关的挑战章，缺少对应记录时按该角色有明确绑定的最大章节号选择。所有章节用过的实例和切换前保存的常用装备都受到保护。只有汇总编号的旧档不推断归属。旧档若已售出某件常用装备，切回时该槽保留现有穿戴。进化保留编号，同时检查已保存配装的类型和负重。神之键、待选词缀及训练中的物品不能作为消耗材料。目标已丢失的宿舍训练在主数据或宿舍同步时清理，仅按有记录的支出返还体能，受体能上限约束。

金币结算、刷新时间、缺失装备处理及重新登录后的选关行为采用离线规则。服务端测试使用模拟战报，实际拾取、经验与受击字段以及客户端显示仍需实机确认。专项用例见 `server29/tests/test_battle132.py`、`test_chronicles132.py` 和 `test_equipment132.py`。编年史长程用例使用 80 级测试档、充足体力和指定装甲，跨五个模拟业务日检查 107 关、97 项成就和两类章奖。

**English** · Weekend gold stages credit reported pickups on a win, within stage and wallet caps. Expeditions reserve the current fight's stamina and attempt. A reconnect can resume the same fight. Choosing another valid team or stage on return abandons the interrupted fight. Chronicle challenges refresh at 04:00 UTC+8. Resetting a lineup preserves clears, medals, daily usage and claims. The server protects entry gear, alternate loadouts, Grand Keys, pending affixes and training targets. An orphaned training job refunds only recorded energy up to capacity. These offline rules have server-side coverage. Client reports and screen updates still need device checks.

### R133 奖励、开放世界与双深渊 / Rewards, open world and Abyss

- 新建、编辑器和两条 GM 重置入口共用首登模板。预设切换先同步装备，再同步角色、队伍、关卡、引导、任务、邮件和名片。训练场 10998 可以在保留有效对局的情况下编辑。设置发布失败可重试。存档先写同目录的独立临时文件，刷新到磁盘后再替换原文件。
- 混合领取跳过已领、过期和失效的邮件。相同键和相同奖励只给一次。同键存在冲突附件时保留原记录，暂停该键领取，其他信件仍可领。未知键、无效奖励与单次领取超出容量仍会让整批退回。训练室依照四阶扩建表封顶 20，保留已有的更高等级。精炼厂只减去实际收到的金币。好感事件按存档记录候选和 25 秒冷却，今日计数按业务日刷新。
- 开放世界出战检查已拥有的角色、重复成员和派遣占用。首领复位前须领走已获奖励，复位后须重新击杀。重置樱色轮回时，总部若失去前置 308 则取消激活，保留原进度。重新生成委托时为已满足条件的最早一项关键委托保留一席。图纸按说明匹配机型，候选内等概率。料理、神之键升级和技能先核对整笔材料。神之键同步按同一键下不同武器形态判断，调律不可逆。没有可靠计价公式的优惠券请求会被退回。
- 双深渊共用已观察到的时间，结算先处理到期入侵，再按当期选择和时间顺序发放。限时奖励溢出进入待发记录，主资料同步时重试。迪拉克海的道具耗尽后推送零值。150020 磁卡在场景机关状态实际改变时扣除，150040 清除陷阱并免疫到下一战结束。对局和入侵凭据分开保存。跳台动作异常后恢复触发器，训练场写回失败时只重试回执。
- 委托轮换、图纸权重、神之键升级与同步、磁卡扣除时点和跨期处理采用离线规则。实机上仍需核对消息顺序、机关效果、结算和界面刷新。回归入口为 `server29/tests/test_*133.py`、`tools/packager29/test_tower_jump29.py` 与 `test_battle_lab_lua29.py`。

**English** · New accounts and resets share one profile. GM presets send equipment before characters. An active practice session can survive edits. Expired and previously claimed mail no longer block valid receipts. Conflicting copies of a single key stay on disk for review. The refinery keeps unpaid production. Open-world resets invalidate old kills and keep headquarters progress behind its prerequisites. Key quests receive one eligible offer slot. Crafting and Grand Key operations check all costs before payment. Both Abyss modes use a shared clock and settle earned rewards once. Dirac Sea reports depleted stacks and tracks item effects by encounter. The Lua overlays recover from jump and receipt errors. Rotation, crafting weights, synchronization, switch timing and settlement are offline approximations. The device UI and native request order still need testing.

### R135 周末金币、编年史试用与签到刷新 / Weekend coins, Chronicles and sign-in

- 关卡预览和战斗掉落计划忽略非正道具编号，保留关卡和有效道具。周末金币关 101601–101604 沿用原上限内的拾取规则。更高金额须满足 `13500 × 档位 + 45 × 得分`。普通得分是 0 至 768 的 6 的倍数，加成得分是 0 至 1152 的 9 的倍数。客户端只上报总额，离线端按两种可达范围验证。胜利按背包余量实际入账，未拾取或缺报记零。
- 编年史 107 关通关后同步完成标记。旧档按已存进度补标记，保留星数、已领奖励及装备绑定。六篇各只有一个挑战难度。剧情全通且篇章、等级和区域满足条件时，关卡列表和难度查询同步开放首关。无需满星或先领篇章奖励。手动重置仍解除难度和绑定，须重新选择。
- 32 个固定试用关使用原表队伍，兼容普通队员栏中的装甲编号和独立试用栏中的试用编号。无需持有同名装甲，试用不会给本体增加经验。旧局仅在装甲与预设一致时转换队伍。已结算记录不回扣经验。切换 GM 预设或调整舰长等级时刷新新手福利，刷新本身不领取奖励。
- 回归入口为 `server29/tests/test_regression135.py` 和 `test_extra_story.py`。本轮限服务端自动化及既有样本回放，客户端图标、切换按钮和签到弹窗仍待设备验证。

**English** · Stage previews omit placeholder items. The four weekend stages accept amounts above the old limits only when the pickup score can produce them. Chronicles restores clear flags from saved progress without replaying rewards. Completing a story and meeting its level and area gates opens the sole challenge difficulty. Explicit resets keep it unselected. The 32 fixed teams use borrowed suits and leave personal experience unchanged. GM presets refresh sign-in eligibility. Automated tests cover the server and recorded inputs. Client rendering and navigation still need device verification.

### R137 编年史、名片、试用与跨期显示 / Chronicles, profiles, trials and season changes

本节记录本地开发版。已发布的 V0.2.0 主包、标签和补充包保持原样。

- 编年史六篇在剧情、等级、前置关与区域条件满足后，向客户端提供本版唯一可选难度和首关。单独释放阵容保留通关历史。GM 清本篇挑战会同步清除对应的关卡和锁定，保留剧情及档案目标。重复领取篇章剧情奖励使用 2.9 客户端定义的“已领取”返回码，失败不附赠奖励。
- 名片支持角色和勋章的分格保存、交换、移除、预览与展示权限。2.9 会在保存时附带隐藏的留言设置，读回设置页只提供战绩和收藏两行。收藏按本地可确认的分类条目计分，仅供展示。师徒、联机社交与线上排行不在此处模拟。
- 97 类试用材料共用激活、扣除、等级、重复与过期检查。背包与角色页即时刷新，重登不会再次触发首次展示。110013 关联稀有强袭样本 120303，沿用 7 天。110081–110084 的 3 天参照 110095 推定，补充四张卡的中文名称与说明。
- 切换预设后重新发送福利资格、签到和曜日日程。领取邮件后立即更新可领列表，已读记录由客户端保留。双深渊换期先更新周期和可选模式，预览榜单不消耗选择。迪拉克之海按本地账号、周期和分组独立抽取 19 套装甲头像，使用各自初始星级，同期固定到对手编号。模拟对手与玩家可能选用同一套装甲。
- 专项入口为 `server29/tests/test_regression137.py`。双设备只验证局外界面和存档。换期采用旧周期测试数据，实战与自然换期另行验证。界面刷新边界见[已知限制](KNOWN_ISSUES.md)。

**English** · This local revision restores eligible Chronicle challenges after a reset, handles repeat reward claims, and updates profile previews, trial activation, mail and weekday schedules. The four cards without a documented duration use a three-day offline estimate. Collection points are for display only. Dirac Sea assigns distinct suits to 19 simulated rivals per group and season. Rankings and player data are unchanged. Device checks covered menus and test saves, including simulated season changes. Combat and a live calendar transition remain untested.

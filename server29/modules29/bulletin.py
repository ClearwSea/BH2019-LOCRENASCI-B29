"""JP 2.9 native bulletins and bridge banners, using the B24 layout."""
import time

CREDIT = '——来自 <color=#00C3FFFF>GITHUB/ClearwSea</color>\n鸣谢 @Hssssssssi，以及各位AI。'
CREDIT_V010 = '——来自 <color=#00C3FFFF>GITHUB/ClearwSea</color>\n鸣谢 @Hssssssssi、@你为什么不笑，以及各位AI。'
GUIDE = (
    '本游戏所展示内容为个人研究、学习及怀旧记录用途下进行的'
    '<color=#FFD78AFF>非官方本地化恢复版本</color>，版权归属米哈游。\n\n'
    '<color=#00C3FFFF>版本说明</color>\n'
    '<color=#FF4040FF>1.详见左侧更新公告</color>\n\n' + CREDIT
)
UPDATE = (
    '<color=#FF4040FF>该公告面向V0.1.0</color>。此版本由独立打包器进行构建，并未同整包进行完善验收，遇见BUG是正常情况，请提交issue反馈\n\n'
    '<color=#00C3FFFF>本次修复与改进</color>\n'
    '1.<color=#FF4040FF>首次发布</color>崩坏3·2019 独立版，尝试将2.9版本游戏离线化。\n'
    '2.<color=#FF4040FF>尝试恢复</color>主线剧情、编年史及活动关卡。\n尝试修复结算异常、掉落缺失及任务无法完成的问题。\n'
    '3.<color=#FF4040FF>尝试恢复</color>女武神养成、灵魂觉醒及增幅核心。\n尝试修复装备无法穿戴、战力显示异常及技能未生效的问题。\n'
    '4.<color=#FF4040FF>尝试恢复</color>无尽深渊与迪拉克之海。每期可任选其一。\n通过<color=#00C3FFFF>GM控制台</color>重选后，两边的进度和领奖记录均保留。\n'
    '5.<color=#FF4040FF>尝试恢复</color>开放世界的冒险委托、天命科技及机甲制造。\n'
    '6.<color=#FF4040FF>尝试恢复</color>家园建设、探险、远征、宿舍训练及互动奖励。\n'
    '7.<color=#FF4040FF>尝试还原</color>1.0～2.9版本的历史补给。\n可在<color=#00C3FFFF>GM控制台</color>切换扩充补给、扩充装备及精准补给A、B。\n各频道的保底进度随存档保留。\n'
    '8.<color=#FF4040FF>尝试恢复</color>动态补给海报、装备整套保底及补给记录。\n'
    '9.<color=#FF4040FF>尝试调整</color>商店分类、商品价格及材料获取途径。\n常规养成商品不限购，可在<color=#00C3FFFF>GM控制台</color>更换同类商品。\n'
    '10.<color=#FF4040FF>尝试修复</color>装备强化、进化、锻造及词缀洗炼异常。\n'
    '11.<color=#FF4040FF>尝试修复</color>背包满仓导致月签卡住的问题。\n腾出空间后<color=#00C3FFFF>重新登录</color>，系统会补发剩余奖励。\n'
    '12.<color=#FF4040FF>尝试优化</color>新手福利及日常活跃奖励，技能点每次可买<color=#00C3FFFF>50点</color>。\n'
    '13.<color=#FF4040FF>尝试优化</color>舰桥互动。摸头可快速提升好感度。\n未开放触摸的女武神仍通过气泡互动。\n'
    '\n<color=#00C3FFFF>更新提示</color>\n'
    '首次游玩请在启动页导入配套资源包，再新建或选择存档。\n本版本仅支持具备32位运行环境的安卓设备。\n'
    '<color=#FF4040FF>覆盖安装前，请先在启动页导出当前存档并妥善保管。</color>\n\n'
    '<color=#00C3FFFF>问题反馈</color>\n如遇异常，请提交issue，并尽可能提供游戏包版本、手机型号、操作步骤、使用角色及报错截图；涉及存档的问题，请同时保留并上传出错时的存档，方便复现与排查，感谢。\n\n' + CREDIT_V010
)


UPDATE_V020 = (
    '<color=#FF4040FF>该公告面向V0.2.0</color>。此版本由独立打包器进行构建，并未同整包进行完善验收，遇见BUG是正常情况，请提交issue反馈\n'
    '\n'
    '<color=#00C3FFFF>本次修复与改进</color>\n'
    '1.\xa0<color=#FF4040FF>新增</color><b>X86架构模拟器支持（实验性）</b>。\n'
    '目标模拟器版本：\n'
    '<color=#00C3FFFF>雷电模拟器14.0.29.0（Android 14）</color>\n'
    '<color=#00C3FFFF>雷电模拟器9.5.39.0（Android 9）</color>\n'
    '2.\xa0<color=#FF4040FF>尝试</color>在启动时进行<b>兼容性检查</b>，提示是否安装了对应架构的版本。\n'
    '3.\xa0<color=#FF4040FF>尝试</color>恢复<b>双深渊中的追榜与攻防</b>。\n'
    '<color=#00C3FFFF>无尽深渊</color>中，模拟舰长会按各自的作息爬层、投弹、拆弹，也有可能向你发起复仇。\n'
    '<color=#00C3FFFF>迪拉克之海</color>中，模拟舰长会逐层追分、发起或解除干涉。若已被扣分，击败干涉怪可取回相应积分。\n'
    '可前往<b>GM → 深渊与战场 → 深渊</b>选择标准、轻度或和平。和平模式保留追榜，不再发起新的攻防。\n'
    '4.\xa0<color=#FF4040FF>尝试</color>修复<b>首登版本 PV 和主线 1-1 开场动画</b>缺失的问题。\n'
    '5.\xa0<color=#FF4040FF>尝试</color>修复<b>主线关卡问题及战斗复活异常</b>的问题。\n'
    '普通难度首章通关后，舰长等级最低可达到<color=#00C3FFFF>7级</color>。旧存档按已完成的首章进度补足经验差额。\n'
    '6.\xa0<color=#FF4040FF>尝试</color>修复<b>部分主线剧情对话没有声音</b>的问题。\n'
    '选择日语配音时，保留已有日语语音，部分缺失的台词将使用中文配音。\n'
    '\n'
    '<color=#00C3FFFF>更新提示</color>\n'
    '请根据设备选择对应架构的客户端。覆盖安装前，请先在启动页导出当前存档并妥善保管。\n'
    '\n'
    '<color=#00C3FFFF>问题反馈</color>\n'
    '如遇异常，请提交issue，并尽可能提供游戏包版本、手机型号、操作步骤、使用角色及报错截图；涉及存档的问题，请同时保留并上传出错时的存档，方便复现与排查，感谢。\n'
    '\n'
    + CREDIT
)


UPDATE_V030 = (
    '<color=#FF4040FF>该公告面向V0.3.0</color>。此版本由独立打包器进行构建，并未同整包进行完善验收，遇见BUG是正常情况，请提交issue反馈\n'
    '\n'
    '<color=#00C3FFFF>本次修复与改进</color>\n'
    '1.\xa0<color=#FF4040FF>尝试</color>修复<b>通关主线后女武神仍未解锁</b>的问题。\n'
    '通关普通主线 <color=#00C3FFFF>1-5</color> 后，解锁雷电芽衣「脉冲装·绯红」。舰长达到<color=#00C3FFFF>9级</color>后，解锁布洛妮娅「女武神·战车」。\n'
    '已有存档会根据通关记录和舰长等级，补齐这两位女武神及初始武器。\n'
    '2.\xa0<color=#FF4040FF>新增</color><b>17段国服中文剧情动画和2.9中文版宣传片《快雪迎春》</b>。\n'
    '中文版PV保留了当年的春节活动片尾。此前已观看或跳过的舰长，更新后可能不会再次看到这段宣传片。\n'
    '3.\xa0<color=#FF4040FF>尝试</color>修复<b>新手引导提前出现或错过后无法继续</b>的问题。\n'
    '通关 1-9 后，补给引导最早在舰长<color=#00C3FFFF>7级</color>时出现。领到的标配补给卡可以留着以后再用。\n'
    '调整 1-13 后的圣痕引导，避免误卸已装备的圣痕。\n'
    '4.\xa0<color=#FF4040FF>尝试</color>调整<b>主线关卡开放条件、首通经验及材料掉落</b>。\n'
    '修正切换难度后部分关卡的前置条件及星数判定。\n'
    '首次通关<color=#00C3FFFF>困难或噩梦</color>主线时，返还本关一半体力，不足1点的部分舍去。入场时仍需备足体力。\n'
    '5.\xa0<color=#FF4040FF>新增</color><b>部分剧情任务奖励的邮件补领</b>。\n'
    '错过的剧情任务，之后达成条件也可通过<color=#00C3FFFF>邮件</color>补领。旧存档会根据已有记录核对，已领取的奖励不会重复发放。\n'
    '背包空间不足时，请先清理背包，再领取附件。\n'
    '6.\xa0<color=#FF4040FF>尝试</color>修复<b>女武神入队时弹窗空白、初始装备和战力未及时刷新</b>的问题。\n'
    '调整碎片解锁、技能升级、武器与圣痕强化及进化。装备进化后可直接继续强化。\n'
    '7.\xa0<color=#FF4040FF>尝试</color>修复<b>编年史挑战无法重新进入、重复点击已领篇章奖励时报错</b>的问题。\n'
    '部分关卡会提供试用女武神，即使尚未拥有也可上阵。限时试用卡可从<color=#00C3FFFF>背包</color>或<color=#00C3FFFF>女武神</color>界面激活。\n'
    '8.\xa0<color=#FF4040FF>尝试</color>修复<b>周末金币关掉落预览异常、部分金币无法结算</b>的问题。\n'
    '调整开放世界的冒险委托、体力消耗、天命科技经验和每周刷新。\n'
    '9.\xa0<color=#FF4040FF>尝试</color>修复<b>无尽深渊与迪拉克之海换期后选择异常</b>的问题。\n'
    '<color=#00C3FFFF>迪拉克之海</color>同组的19名模拟舰长将随机使用不同的女武神头像。同一期内重新登录，头像保持不变。换期后重新抽取。\n'
    '10.\xa0<color=#FF4040FF>尝试</color>修复<b>个人名片无法保存展示角色和勋章、无法打开预览</b>的问题。\n'
    '切换 GM 预设后，若新手福利仍未刷新，请退出福利界面后重新进入。\n'
    '\n'
    '<color=#00C3FFFF>更新提示</color>\n'
    '<color=#FF4040FF>本次请同时下载V0.3.0构建主包和补充包。</color>旧版补充包无法沿用。\n'
    '请根据设备选择对应架构的客户端。覆盖安装前，请先在启动页导出当前存档并妥善保管。\n'
    '重新构建并安装后，请在启动页导入同次生成的 <color=#00C3FFFF>client-resources.zip</color>。\n'
    '\n'
    '<color=#00C3FFFF>问题反馈</color>\n'
    '如遇异常，请提交issue，并尽可能提供游戏包版本、手机型号、操作步骤、使用角色及报错截图；涉及存档的问题，请同时保留并上传出错时的存档，方便复现与排查，感谢。\n'
    '\n'
    + CREDIT
)


def bulletin(save, body, c, catalog):
    req = c.decode(body)
    kind = req.get(1,[1])[0]
    if type(kind) is not int or kind not in (0,1,2,3):
        return 138, c.field(1,1), 1
    ids = set(c.numeric_list(req,2))
    whole = kind in (0,1)
    # Keep existing read flags. Native tabs put unread rows ahead of weight order.
    rows = [(201910+tab,tab,1000,'V2.9离线版说明','announcement',GUIDE) for tab in (0,1)]
    rows += [(201940+tab,tab,102,'更新公告V0.3.0','update',UPDATE_V030) for tab in (0,1)]
    rows += [(201930+tab,tab,101,'更新公告V0.2.0','update',UPDATE_V020) for tab in (0,1)]
    rows += [(201920+tab,tab,100,'更新公告V0.1.0','update',UPDATE) for tab in (0,1)]
    rows += [(1,2,100,'2019','bridge1','崩坏3 · 2019'),
             (2,2,90,'GitHub','bridge2','GitHub.com/ClearwSea')]
    now = int(time.time())
    out = bytearray(c.field(1,0))
    for ident,tab,weight,label,key,text in rows:
        if whole or ident in ids:
            values = (ident,tab,weight,label,'','Event/Immediately/B29/'+key,
                      '',text,0,1767225600,2145916800,now)
            out += c.field(2,b''.join(c.field(i,v) for i,v in enumerate(values,1)))
    return 138, bytes(out)+c.field(3,int(whole)), 0

"""B29 native version PV and first normal 1-1 opening, shared by both ABIs."""
import hashlib
from pathlib import Path

LEVEL = 'assets/resources/lua/levels/mainline_stage01_2.4/fixed level 1-1.lua.txt'
ORIGINAL = '6ec2f54351ebbd7c06074d17a60e4b99dc35eca9253b34f2ab45814b9f7fa68c'
EXCEL = 'assets/bin/Data/r2a3-v2-excel.assets'
SETTING = 'assets/bin/Data/r2a3-v2-setting.assets'


def gameplay_scripts(raw):
    """Apply only the two owned Lua overlays to the verified 2.9 settings."""
    import UnityPy
    if hashlib.sha256(raw).hexdigest() != 'e11fbf218f3e1d36860dc6f0ef807c3a0de3c121f1999a5eae0700a9fba5a479':
        raise ValueError('Unexpected B29 settings before script update')
    sf, = UnityPy.load(raw).files.values()
    patches = {
        'NewOpenWorld_OWEndless_Config.lua': 'tower_jump03.lua',
        'battle-lab.lua': 'battle-lab.lua',
    }
    for name, file in patches.items():
        obj, = (o for o in sf.objects.values() if o.type.name == 'TextAsset' and o.peek_name() == name)
        row = obj.read_typetree()
        original = row['m_Script']
        source = Path(__file__).with_name(file).read_text(encoding='utf8')
        if file == 'tower_jump03.lua':
            # Only replace the previous Jump03 overlay. Leave the rest of the map intact.
            start = original.index('-- Local compatibility patch, not an official hotfix.')
            marker = '    listen(lower, upper, "Jump03")\nend\n'
            end = original.index(marker, start) + len(marker)
            if hashlib.sha256(original[start:end].encode()).hexdigest() != 'a33d65ffb063fd16815d4ecff85f74f23d2e95db9a6eee918724705bf1652023':
                raise ValueError('Unexpected previous tower overlay')
            source = original[:start] + source + original[end:]
        row['m_Script'] = source
        obj.save_typetree(row)
    sf.mark_changed()
    return sf.save()


def trial_card_labels(rows):
    """Fill only missing JP/CN display strings for the four offline three-day trials."""
    known = {r['ID'] for r in rows}
    for mid, name in ((110081, '雷电女王的鬼铠'), (110082, '次元边界突破'),
                      (110083, '血色玫瑰'), (110084, '神恩颂歌')):
        for prefix, value in (
                ('MaterialTitle', f'{name}试用卡（3天）'),
                ('MaterialDetail', f'使用后可试用「{name}」3天。\n适用于主线和允许试用的活动关卡。')):
            key = f'{prefix}_{mid}'
            if key not in known:
                rows.append(dict(ID=key, Text=value))


def onboarding_assets(raw):
    """Apply the same tutorial edits to the assembled CN table for either ABI."""
    import UnityPy
    sf, = UnityPy.load(raw).files.values()
    tables = {o.peek_name(): o for o in sf.objects.values() if o.type.name == 'MonoBehaviour'}

    def edit(name, changes):
        obj = tables[name]
        tree = obj.read_typetree()
        key = 'ID' if name == 'TextMap' else 'id'
        rows = {r[key]: r for r in tree['itemList'] if r[key] in changes}
        for ident, (expected, updates) in changes.items():
            row = rows.get(ident)
            if not row or any(row[k] != value for k, value in expected.items()):
                raise ValueError(f'Unexpected B29 {name} {ident}')
            row.update(updates)
        if name == 'TextMap':
            trial_card_labels(tree['itemList'])
        obj.save_typetree(tree)

    # The story reaches 1-9 before the supply button (Lv.7) or Bronya (Lv.9).
    # A finished or claimed 1-10 must not strand the card or formation tip.
    gates = {gid: (dict(triggerMissionID=mission, triggerMinLevel=0),
                   dict(triggerMinLevel=level))
             for gid, mission, level in ((1060, 10009, 7), (1062, 10010, 9), (1072, 10010, 9))}
    gates[1061] = (dict(triggerMissionID=10010, triggerMinLevel=0, triggerOnDoing=1,
                        triggerOnFinish=0, triggerOnClose=0, startStepID=10611, Reward=13005),
                   dict(triggerMinLevel=7, triggerOnFinish=1, triggerOnClose=1, startStepID=10613))
    gates[1074] = (dict(triggerMissionID=10010, triggerMinLevel=0, triggerOnDoing=1,
                        triggerOnFinish=0, triggerOnClose=0, startStepID=10741),
                   dict(triggerMinLevel=9, triggerOnFinish=1, triggerOnClose=1))
    edit('TutorialData', gates)
    # On Mei the first entry may be Hannah. On Kiana it is usually the
    # currently equipped piece, and the same action button means "Remove".
    # End on the selection page without forcing a list index or that button.
    edit('TutorialStepData', {
        # Deliver the original ticket on the bridge. Leave the pull optional.
        10614: (dict(targetUIPath='Pages/GachaMainPage(Clone)/HCoinTab/ActBtns/One/Btn', nextStepID=0),
                dict(targetUIPath='', handIconPosType=0, playEffect=0, bubblePosType=2)),
        10714: (dict(nextStepID=10715, targetUIPath=''), dict(nextStepID=0)),
        # 2-3 and other trials lock the roster even after the third recruit.
        10741: (dict(nextStepID=10742, FinishOnStart=[1074],
                     targetUIPath='Pages/LevelPreparePage(Clone)/TeamPanel/SingleTeam/SingleTeam/3'),
                dict(targetUIPath='', handIconPosType=0, playEffect=0,
                     nextStepID=0, FinishOnStart=[], FinishOnEnd=[1074])),
    })
    edit('TextMap', {
        'Tutorial_10614': (dict(Text='首次申请操作已确认，申请开始'),
                           dict(Text='标配补给卡已领取，补给开放后即可使用。')),
        'Tutorial_10714': (dict(Text='高星级的圣痕，潜力和效果通常都更为优秀！'),
                           dict(Text='选中刚获得的「汉娜（上）」，确认属性后点击「装备」吧！')),
        'Tutorial_10741': (dict(Text='舰长不要忘记带上新同学哟'),
                           dict(Text='自由编队可点空位上阵。试用关使用指定角色。')),
    })
    return sf.save()


def patch_login(sf):
    obj, = (o for o in sf.objects.values() if o.peek_name() == 'ConstValuesClient')
    tree = obj.read_typetree()
    rows = tree['itemList']
    flag, = (r for r in rows if r['name'] == 'PlayNewVersionPV')
    pv, = (r for r in rows if r['name'] == 'NewVersionPVCGID')
    if flag['type'] != 'bool' or flag['value'] != 'false' or str(pv['value']) != '41001':
        raise ValueError('Unexpected B29 login movie configuration')
    flag['value'] = 'true'
    obj.save_typetree(tree)
    return obj.path_id


def patch_act_thresholds(sf):
    """Match the offline legacy normal-act limits. Hidden 702 stays untouched."""
    obj, = (o for o in sf.objects.values() if o.peek_name() == 'ActChallengeData')
    tree = obj.read_typetree()
    for act, limits in ((205, (3, 4, 6)), (206, (6, 9, 12))):
        row, = (r for r in tree['itemList'] if r['actId'] == act and r['difficulty'] == 1)
        keys = ('challengeNum1', 'challengeNum2', 'challengeNum3')
        if row['isShow'] != 1 or [row[k] for k in keys] != [9, 13, 18]:
            raise ValueError(f'Unexpected B29 ActChallengeData {act}')
        row.update(zip(keys, limits))
    obj.save_typetree(tree)
    return obj.path_id


def patch_auto_levels(sf):
    """Let the native win flow finish when the next stage is still level locked."""
    changed = []
    for pid, target, level in ((1001643762665968748, 10204, 11),
                               (4354009242270656858, 10210, 15),
                               (6273434844366682611, 10213, 17),
                               (7261878707000176873, 10810, 30)):
        obj = sf.objects[pid]
        tree = obj.read_typetree()
        call = f'LevelDesign:AutoEnterNextLevelWithoutWinAction({target})'
        guard = f'if LevelDesign:GetPlayerTeamLevel() >= {level} then {call} end'
        if tree['m_Script'].count(call) != 1 or guard in tree['m_Script']:
            raise ValueError(f'Unexpected B29 transition to {target}')
        tree['m_Script'] = tree['m_Script'].replace(call, guard)
        obj.save_typetree(tree)
        changed.append(pid)
    return changed


def patch_opening(sf):
    bundle, = (o for o in sf.objects.values() if o.type.name == 'AssetBundle')
    ptr, = (v.asset for path, v in bundle.read().m_Container if path.lower() == LEVEL)
    obj = sf.objects[ptr.path_id]
    tree = obj.read_typetree()
    script = tree['m_Script']
    if hashlib.sha256(script.encode('utf8', 'surrogateescape')).hexdigest() != ORIGINAL:
        raise ValueError('Review changed B29 level 10101 before adding the opening')
    # Reuse the tutorial's own completion check. Leave CG101 at the start of 1-2.
    tree['m_Script'] = script.replace(
        '-- startVideo = {videoId = 40003, mode = "Normal"},',
        'startVideo = is_level_not_done and {videoId = 40001, mode = "Normal"} or nil,')
    if tree['m_Script'] == script:
        raise ValueError('Missing B29 opening slot')
    obj.save_typetree(tree)
    return obj.path_id

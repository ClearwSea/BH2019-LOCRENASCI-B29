"""B29 native version PV and first normal 1-1 opening, shared by both ABIs."""
import hashlib

LEVEL = 'assets/resources/lua/levels/mainline_stage01_2.4/fixed level 1-1.lua.txt'
ORIGINAL = '6ec2f54351ebbd7c06074d17a60e4b99dc35eca9253b34f2ab45814b9f7fa68c'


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

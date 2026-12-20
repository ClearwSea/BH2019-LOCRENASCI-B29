"""JP 2.9 Striker core aliases, progression gates and client settings."""
import json
from pathlib import Path
from copy import deepcopy

ROOT = Path(__file__).resolve().parents[1] / 'fixtures'
TOGGLES = {int(k):v for k,v in json.loads((ROOT/'skill_toggles63.json').read_bytes()).items()}


def artifact_rows():
    from modules29.p9_growth import ROWS
    return ROWS['AvatarSubSkillData']


def core_limit(avatar, row):
    level = avatar.get('artifact', {}).get('level', 0)
    return max((x['SubSkillLevel'] for x in row['UpLevelArtifactNeedList']
                if 0 < x['ArtifactLevel'] <= level), default=0)


def normalize(state):
    from modules29.awake import set_level
    a = next((v for v in state.get('avatars', ()) if v['id']==203 and v.get('star')), None)
    if not a:
        return
    art = a.get('artifact')
    if art:
        settings = state.get('client_settings', {})
        for entry in settings.get('avatar_artifact_switch_list', ()):
            if isinstance(entry,dict) and entry.get('avatar_id') == 203 and 'is_artifact_switch_on' in entry:
                art['switch_on'] = bool(entry['is_artifact_switch_on'])
    groups = a.get('skill_list', [])
    if not any(g['skill_id'] in (401,403,404,406) for g in groups):
        return
    # Only move known aliases. A core-only subskill stays in its own group.
    for group in list(groups):
        rows = group.get('sub_skill_list', [])
        for sub in list(rows):
            ident = sub['sub_skill_id']
            meta = artifact_rows().get(ident)
            if not meta or not meta['skillId'] or group['skill_id'] != meta['ArtifactSkillID']:
                continue
            target = meta['skillId']
            old = next((x for g in groups if g['skill_id']==target
                        for x in g.get('sub_skill_list',()) if x['sub_skill_id']==ident), None)
            if not old or old['level'] < sub['level']:
                set_level(a,target,ident,sub['level'])
            rows.remove(sub)
        if not rows and group['skill_id'] in (401,403,404,406):
            groups.remove(group)


def display_groups(avatar):
    groups = avatar.get('skill_list', ())
    if avatar['id'] != 203 or not avatar.get('artifact', {}).get('level'):
        return groups
    # JP indexes each branch by its own parent skill, even for shared levels.
    result = {g['skill_id']:list(g.get('sub_skill_list', ())) for g in groups}
    for group in groups:
        for sub in group.get('sub_skill_list', ()):
            meta = artifact_rows().get(sub['sub_skill_id'])
            if meta and meta['skillId'] == group['skill_id']:
                result.setdefault(meta['ArtifactSkillID'], []).append(sub)
    return [dict(skill_id=k, sub_skill_list=v) for k,v in result.items()]


def update_setting(save, body, c, catalog):
    req = c.decode(body)
    if req.get(1) == [3]:
        from modules29.social import save_display_access
        return save_display_access(save, req, c)
    if req.get(1) != [4] or len(req.get(4,())) != 1 or not isinstance(req[4][0],bytes):
        return False
    value = c.decode(req[4][0])
    if value.get(1) != [203] or value.get(2,[0]) not in ([0],[1]):
        return False
    enabled = bool(value.get(2,[0])[0])
    with save.lock:
        state = deepcopy(save.reload())
        a = next((v for v in state['avatars'] if v['id']==203 and v.get('star')),None)
        if not a or not a.get('artifact',{}).get('level'):
            return False
        a['artifact']['switch_on'] = enabled
        config = state.setdefault('client_settings',{})
        entries = config.get('avatar_artifact_switch_list',[])
        config['avatar_artifact_switch_list'] = [
            v for v in entries if isinstance(v,dict) and v.get('avatar_id') != 203
        ] + [dict(avatar_id=203,is_artifact_switch_on=enabled)]
        save.data = state
        save.commit()
    return True


def switch_skill(save, body, c, catalog):
    def reply(rc):
        return 254, c.field(1,rc), rc
    req = c.decode(body)
    if set(req)!={1,2,3} or any(len(v)!=1 or type(v[0]) is not int for v in req.values()):
        return reply(1)
    aid,sid,sub = (req[i][0] for i in (1,2,3))
    with save.lock:
        state = deepcopy(save.reload())
        a = next((v for v in state['avatars'] if v['id']==aid and v.get('star')),None)
        if not a:
            return reply(2)
        skill = next((v for v in a.get('skill_list',()) if v['skill_id']==sid),None)
        if not skill:
            return reply(3)
        row = next((r for r in skill['sub_skill_list'] if r['sub_skill_id']==sub and r['level']),None)
        if not row:
            return reply(4)
        if TOGGLES.get(sub)!=sid:
            return reply(5)
        row['is_mask'] = not row.get('is_mask',False)
        save.data = state
        save.commit()
    return reply(0)

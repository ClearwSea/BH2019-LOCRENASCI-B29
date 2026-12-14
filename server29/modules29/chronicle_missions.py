"""Chronicles mission progress from the JP 2.9 ExtraStoryAchieve links."""
import json
from pathlib import Path
from copy import deepcopy

from modules29 import extra_story, presets_gm

ROWS = {r['id']: r for r in json.loads(
    (Path(__file__).resolve().parents[1] / 'fixtures/chronicle_missions.json').read_bytes())}
GROUPS = {g['groupId']: g for g in extra_story.extra_catalog()['achieve_groups']}


def progress(state):
    catalog = extra_story.extra_catalog()
    stars = {}
    completed = set()
    for stage in state.get('stages', ()):
        sid = stage['id']
        cfg = catalog['stages'].get(str(sid))
        if cfg and stage.get('progress', 0) >= cfg['maxProgress']:
            stars[sid] = len({i for i in stage.get('challenge_index_list', ())
                              if type(i) is int and 0 <= i < cfg['challengeCount']})
        if stage.get('progress', 0) >= 1:
            completed.add(sid)
    available = {l['storyChapterId']: l['storyMinLv'] for l in catalog['lines']
                 if not l['unlockStageId'] or l['unlockStageId'] in completed}
    available.update({l['challengeChapterId']: l['challengeMinLv'] for l in catalog['lines']
                      if l['storyChapterId'] in available})
    stored = state.get('extra_story_state', {}).get('mission_progress', {})
    result = {}
    for mid, r in ROWS.items():
        cid = GROUPS[r['group']]['chapterId']
        if cid not in available or state['main']['level'] < available[cid]:
            continue
        value = (sum(stars.get(sid, 0) for sid in r['stages']) if r['way'] == 71
                 else stored.get(str(mid), 0))
        result[mid] = min(r['target'], max(0, value))
    return result


def record_win(state, sid, team, fields):
    # Called only on the first successful settlement, never on receipt replay.
    for mid, r in ROWS.items():
        if sid not in r['stages'] or r['way'] == 71:
            continue
        way = r['way']
        delta = 0
        if way == 51 or (way == 148 and set(team).intersection(r['args'])):
            delta = 1
        elif way in (123, 63):
            values = fields.get(15 if way == 123 else 12, [])
            if len(values) != 1 or type(values[0]) is not int or not 0 <= values[0] <= 0xffffffff:
                continue
            delta = int(values[0] <= r['param']) if way == 123 else values[0]
        if delta:
            counters = state.setdefault('extra_story_state', {}).setdefault('mission_progress', {})
            counters[str(mid)] = min(r['target'], counters.get(str(mid), 0) + delta)


def snapshot(state, c):
    claimed = set(state.get('mission_claims', ()))
    out = bytearray()
    for mid, value in progress(state).items():
        status = 5 if mid in claimed else 3 if value == ROWS[mid]['target'] else 2
        out.extend(c.field(2, c.field(1, mid) + c.field(2, status) + c.field(3, value)))
    return bytes(out)


def claim(save, mid, c, catalog):
    with save.lock:
        state = deepcopy(save.reload())
        claims = state.setdefault('mission_claims', [])
        row = ROWS[mid]
        if mid in claims or progress(state).get(mid) != row['target']:
            return 115, c.field(1, 3) + c.field(3, mid), 3
        try:
            wire = extra_story.grant_spec(state, row['reward'], catalog, c)
        except ValueError:
            return 115, c.field(1, 1) + c.field(3, mid), 1
        claims.append(mid)
        presets_gm.replace_state(save, state)
        return 115, c.field(1, 0) + c.field(2, wire) + c.field(3, mid), 0


def complete(state, gid):
    tasks = [r for r in ROWS.values() if r['group'] == gid]
    values = progress(state)
    return bool(tasks) and all(values.get(r['id']) == r['target'] for r in tasks)


def taken(state, group):
    es = state.get('extra_story_state', {})
    key = f"{group['chapterId']}:{group['difficulty']}"
    return (group['groupId'] in es.get('taken_achieve_ids', ()) or
            key in es.get('taken_challenge_chapter_rewards', ()))

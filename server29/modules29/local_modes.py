"""Explicit offline schedule projection; never mutates player state.

Weekday/Boss rotation: SEA 2.4 local policy, with identities from CN 2.9.
Story: 2.9 historical interval shifted as a whole to the current business day.
Neither projection claims to reproduce the official JP service schedule.
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import time

DATA = json.loads((Path(__file__).resolve().parent.parent / 'fixtures' / 'local_modes_catalog.json').read_text(encoding='utf8'))
_WEEKDAY_EXT_PATH = Path(__file__).resolve().parent.parent / 'fixtures' / 'stage_weekday_catalog.json'
ZONE = timezone(timedelta(hours=8))

def _now():
    return datetime.fromtimestamp(time.time(), ZONE)

def business_day(now):
    return (now - timedelta(hours=4)).date()

def _start(day):
    return datetime(day.year, day.month, day.day, 4, tzinfo=ZONE)

def weekday(state, now=None):
    now = now or _now()
    day = business_day(now)
    start = _start(day)
    runtime = state.get('weekday_training', {})
    if runtime.get('day') != day.isoformat():
        runtime = {}
    all_open = bool(state.get('gm_weekday_all_open'))
    activities = list(DATA['activities'])
    if _WEEKDAY_EXT_PATH.is_file():
        known = {int(a['id']) for a in activities}
        ext = json.loads(_WEEKDAY_EXT_PATH.read_text(encoding='utf8')).get('activities', [])
        for a in ext:
            aid = int(a['activityId'])
            if aid not in known:
                activities.append({'id': aid, 'days': a['days'], 'stages': a['stages'],
                                   'min_level': a['minPlayerLevel']})
    rows = []
    for activity in activities:
        key = str(activity['id'])
        opened = runtime.get('opened', {})
        if state['main']['level'] < activity['min_level'] or (not all_open and day.isoweekday() not in activity['days'] and key not in opened):
            continue
        row = {'activity_id': activity['id'], 'stage_id_list': activity['stages'],
               'enter_times': runtime.get('wins', {}).get(key, 0),
               'begin_time': int(start.timestamp()), 'end_time': int((start + timedelta(days=1)).timestamp()),
               'activity_end_time': int((start + timedelta(days=1)).timestamp()),
               'exchange_times': runtime.get('exchanges', {}).get(key, 0),
               'activity_begin_time': int(start.timestamp())}
        if key in opened: row['force_open_time'] = opened[key]
        rows.append(row)
    return rows

def story(state, now=None):
    now = now or _now()
    # Latest start among the long-lived 101+ story chapters gives a real
    # instant when all such chapters have begun and none has yet ended.
    chapters = DATA['chapters']
    modern = [r for r in chapters if r['chapterId'] >= 101]
    anchor = max(datetime.fromisoformat(r['beginTime']).replace(tzinfo=ZONE) for r in modern)
    if any(not (datetime.fromisoformat(r['beginTime']).replace(tzinfo=ZONE) <= anchor <
                datetime.fromisoformat(r['endTime']).replace(tzinfo=ZONE)) for r in modern):
        raise ValueError('historical chapters have no common interval')
    result = []
    for chapter in chapters:
        if state['main']['level'] < chapter['minPlayerLevel']: continue
        # Legacy events did not coexist. Project each from the earliest real
        # instant when its chapter and all its table areas were jointly open.
        chapter_areas = [r for r in DATA['areas'] if r['chapterId'] == chapter['chapterId']]
        if chapter['chapterId'] >= 101:
            local_anchor = anchor
        else:
            starts = [chapter['beginTime'], *(r['beginTime'] for r in chapter_areas)]
            ends = [chapter['endTime'], *(r['endTime'] for r in chapter_areas)]
            if max(starts) >= min(ends):
                raise ValueError('legacy chapter areas have no common interval')
            local_anchor = datetime.fromisoformat(max(starts)).replace(tzinfo=ZONE)
        delta = _start(business_day(now)) - local_anchor
        row = {'chapter_id': chapter['chapterId'], 'min_player_level': chapter['minPlayerLevel'],
               'begin_time': int((datetime.fromisoformat(chapter['beginTime']).replace(tzinfo=ZONE) + delta).timestamp()),
               'end_time': int((datetime.fromisoformat(chapter['endTime']).replace(tzinfo=ZONE) + delta).timestamp()),
               'area_list': []}
        key_policy = DATA['sea24_chapter_key_policy'].get(str(chapter['chapterId']))
        if key_policy is not None:
            row['is_need_key'] = bool(key_policy)
        for area in DATA['areas']:
            if area['chapterId'] != chapter['chapterId']: continue
            begin = datetime.fromisoformat(area['beginTime']).replace(tzinfo=ZONE)
            end = datetime.fromisoformat(area['endTime']).replace(tzinfo=ZONE)
            if not begin <= local_anchor < end: continue
            projected_begin = int((begin + delta).timestamp())
            projected_end = int((end + delta).timestamp())
            area_row = {'area_id': area['areaId'], 'begin_time': int((begin + delta).timestamp()),
                        'end_time': int((end + delta).timestamp()),
                        'act_list': [{'act_id': act['actId'], 'begin_time': projected_begin,
                                      'end_time': projected_end} for act in DATA['acts'] if act['areaId'] == area['areaId']]}
            row['area_list'].append(area_row)
        result.append(row)
    return result


def story_keys(rows):
    # Archive policy from 2.4 chronology: qualifying existing chapter keys,
    # never player inventory. Only chapters with known cross-version policy.
    return [r['chapter_id'] for r in rows if r.get('is_need_key') is True]


def story_stage_projection(state):
    """Legacy caller, same eligibility as the live Chronicles list and battle entry."""
    from modules29 import extra_story
    return [row for row in extra_story.project_extra_stages(state)
            if not extra_story.extra_stage_config(row['id'])['isChallenge']]


def story_areas(state):
    return {r['chapter_id']: {a['area_id'] for a in r['area_list']} for r in story(state)}


def unbound_challenge(state, chapter_id):
    """JP can present the sole difficulty for both new and released lineups."""
    runtime = state.get('extra_story_challenge_runtime', {})
    key = str(chapter_id)
    if not isinstance(runtime, dict):
        return False
    if key not in runtime:
        return True
    rec = runtime[key]
    return (isinstance(rec, dict) and type(rec.get('choose_difficulty')) is int
            and rec['choose_difficulty'] == 0 and not rec.get('is_can_reset')
            and not rec.get('areas'))


def challenge_initial(state, chapter_id, *, visible=None):
    """Initial unselected state for a chapter present in the projected story."""
    if not unbound_challenge(state, chapter_id):
        return None
    rows = [r for r in DATA['challenge_modes'] if r['chapterId'] == chapter_id]
    if not rows or state['main']['level'] < min(r['unlockTeamLv'] for r in rows):
        return None
    if visible is None:
        visible = story_areas(state)
    areas = visible.get(chapter_id, set())
    if any(r['firstAreaID'] not in areas or not set(r['areaList']) <= areas for r in rows):
        return None
    themes = [r for r in DATA['theme_schedules'] if chapter_id in r['chapterList']]
    if not themes or any(r['themeID'] not in DATA['theme_ids'] for r in themes):
        return None
    # JP consumer branches on choose_difficulty == 0 for not yet chosen.
    return {'choose_difficulty': 0, 'is_can_reset': False}

def exboss(state, now=None):
    now = now or _now()
    day = business_day(now)
    begin_day = day - timedelta(days=(day.weekday() - 1) % 7)
    begin = _start(begin_day)
    end = _start(begin_day + timedelta(days=6)) - timedelta(hours=2)
    level = state['main']['level']
    matching = [r for r in DATA['boss_configs'] if r['levelLimitMin'] <= level <= r['levelLimitMax']]
    if len(matching) != 1: return None
    # Rotation and fixed epoch are the existing SEA 2.4 offline policy.
    roots = DATA['boss_rotation'][((int(begin.timestamp()) - 1794772800) // 604800) % len(DATA['boss_rotation'])]
    from modules29 import gm_config29
    override = gm_config29.for_period(state, int(begin.timestamp()))
    if override is not None: roots = override
    schedule = {'begin_time': int(begin.timestamp()), 'end_time': int(end.timestamp()),
                'min_level': min(r['levelLimitMin'] for r in DATA['boss_configs']), 'image_path': DATA['boss_cover']}
    info = {'boss_info': {'enter_times': 0, 'schedule_id': 0, 'rank_id': matching[0]['ID'],
                          'boss_id_list': [{'boss_id': root, 'score': 0} for root in roots],
                          'now_schedule_id': 0}}
    return schedule, info

def endless(state, now=None):
    now = now or _now()
    day = business_day(now)
    begin_day = day - timedelta(days=min(day.weekday(), (day.weekday() - 3) % 7))
    begin = _start(begin_day)
    end = _start(begin_day + timedelta(days=3 if begin_day.weekday() == 0 else 4))
    level = state['main']['level']
    groups = [r for r in DATA['endless_player_groups'] if r['minPlayerLevel'] <= level <= r['maxPlayerLevel']]
    if len(groups) != 1:
        return None
    choices = [r for r in DATA['endless_groups'] if r['playerGroup'] == groups[0]['playerGroup']]
    if not choices:
        raise ValueError('no endless group for player level')
    group = min(choices, key=lambda row: row['groupLevel'])
    return {'begin': int(begin.timestamp()), 'end': int(end.timestamp()), 'group': group['groupLevel'],
            'hard_level': int(group['baseHardLevel'] * 1000)}

def endless_status(state):
    current = endless(state)
    if current is None:
        return {'status_list': [], 'select_endless_type': 0}
    return {'status_list': [{'endless_type': 1, 'begin_time': current['begin'],
                             'end_time': current['end'], 'close_time': current['end'],
                             # The client copies this into its title data before requesting 140.
                             'sin_type': 1,
                             'group_level': current['group'], 'can_join_in': True}],
            'select_endless_type': 1}

def endless_initial(state):
    current = endless(state)
    if current is None:
        return None
    uid = state['uid']
    main = state['main']
    player = {'uid': uid, 'progress': 0, 'progress_time': current['begin'],
              'hidden_expire_time': 0, 'max_progress': 0, 'hidden_item_id': 0, 'reward_progress': 0}
    brief = {'uid': uid, 'nickname': main['nickname'], 'level': main['level']}
    avatar = next((x for x in state['avatars'] if x['id'] == main.get('assistant_avatar_id') and x.get('star', 0)), None)
    if avatar is not None:
        brief.update(avatar_id=avatar['id'], avatar_star=avatar['star'], avatar_level=avatar['level'])
        if 'dress_id' in avatar: brief['dress_id'] = avatar['dress_id']
    return {'group_id': 1, 'group_level': current['group'], 'begin_time': current['begin'],
            'end_time': current['end'], 'close_time': current['end'], 'endless_data_list': [player],
            'brief_data_list': [brief], 'uid': uid, 'avg_player_level': main['level'],
            'hard_level': current['hard_level']}

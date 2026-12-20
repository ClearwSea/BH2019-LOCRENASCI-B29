"""Read-only chapter and weekday activity snapshots using JP 2.9 wire tags."""
import json
from pathlib import Path

_TABLES = json.loads((Path(__file__).resolve().parent.parent / 'fixtures' /
                      'entry_catalog.json').read_text(encoding='utf8'))['tables']
_ACTIVITIES = {x['weekDayActivityID'] for x in _TABLES['WeekDayActivity']['rows']}
_CHAPTERS = {x['chapterId']: x for x in _TABLES['ExtraStoryChapter']['rows']}
_AREAS = {x['areaId']: x['chapterId'] for x in _TABLES['ExtraStoryArea']['rows']}
_ACTS = {x['actId']: x['areaId'] for x in _TABLES['ExtraStoryAct']['rows']}


def _encode(row, scalars, lists, required, codec):
    if not isinstance(row, dict) or not required <= row.keys():
        raise ValueError('missing required snapshot fields')
    if row.keys() - (scalars.keys() | lists.keys()):
        raise ValueError('unsupported snapshot fields')
    out = bytearray()
    for name, tag in scalars.items():
        if name in row:
            value = row[name]
            if not isinstance(value, int) or not 0 <= value <= 0xffffffff:
                raise ValueError('invalid snapshot scalar')
            out.extend(codec.field(tag, value))
    for name, tag in lists.items():
        values = row.get(name, [])
        if not isinstance(values, list) or any(not isinstance(v, int) or not 0 <= v <= 0xffffffff for v in values):
            raise ValueError('invalid snapshot list')
        for value in values:
            out.extend(codec.field(tag, value))
    return bytes(out)


def weekday(rows, codec):
    scalars = {'activity_id': 1, 'enter_times': 3, 'begin_time': 4, 'end_time': 5,
               'activity_end_time': 6, 'exchange_times': 7, 'mp_raid_next_refresh_time': 8,
               'mp_raid_reset_times': 9, 'mp_member_today_enter_times': 10,
               'activity_begin_time': 12, 'force_open_time': 13, 'mp_raid_score_sum': 14,
               'is_get_mp_raid_special_reward': 15, 'schedule_id': 17}
    lists = {'stage_id_list': 2, 'challenge_reward_granted_list': 11, 'raid_score_reward_list': 16}
    result = bytearray(codec.field(1, 0))
    for row in rows:
        if not isinstance(row, dict) or row.get('activity_id') not in _ACTIVITIES:
            raise ValueError('weekday activity ID not in CN 2.9 table')
        result.extend(codec.field(2, _encode(row, scalars, lists,
                      {'activity_id', 'enter_times', 'begin_time', 'end_time'}, codec)))
    result.extend(codec.field(3, 1))
    return bytes(result)


def extra_story(rows, codec, chapter_keys=()):
    result = bytearray(codec.field(1, 0))
    for chapter in rows:
        if not isinstance(chapter, dict):
            raise ValueError('invalid chapter')
        cid = chapter.get('chapter_id')
        if cid not in _CHAPTERS or chapter.get('min_player_level') != _CHAPTERS[cid]['minPlayerLevel']:
            raise ValueError('unknown chapter or inconsistent minimum level')
        data = {k: v for k, v in chapter.items() if k != 'area_list'}
        payload = bytearray(_encode(data, {'chapter_id': 1, 'min_player_level': 2,
                                         'begin_time': 4, 'end_time': 5, 'is_need_key': 6}, {},
                                    {'chapter_id', 'min_player_level'}, codec))
        areas = chapter.get('area_list', [])
        if not isinstance(areas, list):
            raise ValueError('invalid areas')
        for area in areas:
            if not isinstance(area, dict) or _AREAS.get(area.get('area_id')) != cid:
                raise ValueError('area not in chapter')
            area_payload = bytearray(_encode({k: v for k, v in area.items() if k != 'act_list'},
                {'area_id': 1, 'begin_time': 3, 'end_time': 4}, {}, {'area_id'}, codec))
            acts = area.get('act_list', [])
            if not isinstance(acts, list):
                raise ValueError('invalid acts')
            for act in acts:
                if not isinstance(act, dict) or _ACTS.get(act.get('act_id')) != area['area_id']:
                    raise ValueError('act not in area')
                area_payload.extend(codec.field(2, _encode(act, {'act_id': 1, 'begin_time': 2,
                    'end_time': 3}, {}, {'act_id'}, codec)))
            payload.extend(codec.field(3, bytes(area_payload)))
        result.extend(codec.field(2, bytes(payload)))
    for chapter_id in chapter_keys:
        if not isinstance(chapter_id, int) or chapter_id not in _CHAPTERS:
            raise ValueError('unknown chapter key')
        result.extend(codec.field(4, chapter_id))
    return bytes(result)


def extra_story_activity(rows, chapter_id, codec):
    from modules29.local_modes import DATA
    chapter = next((r for r in rows if r.get('chapter_id') == chapter_id), None)
    if chapter is None:
        raise ValueError('chapter is not present in story snapshot')
    activity_ids = {r['actId'] for r in DATA['acts'] if r['actType'] == 4}
    result = bytearray(codec.field(1, 0))
    for area in chapter.get('area_list', []):
        for act in area.get('act_list', []):
            if act.get('act_id') in activity_ids:
                payload = _encode(act, {'act_id': 1, 'begin_time': 2, 'end_time': 3},
                                  {}, {'act_id'}, codec)
                result.extend(codec.field(2, payload))
    return bytes(result)

# Explicit snapshots take precedence; selected missing states use the documented
# offline projection. Wire descriptions come from the JP 2.9 APK, not 3.0 tags.
_WIRE = json.loads((Path(__file__).resolve().parent.parent / 'fixtures' /
                    'entry_wire_evidence.json').read_text(encoding='utf8'))['messages']
_ENTRY_COMMANDS = {
    139: ('endless_data', 140, 'GetEndlessDataRsp'),
    1251: ('openworld_endless_data', 1252, 'GetOpenworldEndlessDataRsp'),
    1264: ('endless_status', 1265, 'GetEndlessStatusRsp'),
    608: ('ex_boss_schedule', 609, 'GetExBossScheduleRsp'),
    610: ('ex_boss_info', 611, 'GetExBossInfoRsp'),
}


def _wire_message(name, row, codec):
    if not isinstance(row, dict):
        raise ValueError('invalid entry snapshot')
    fields = {f['property_name']: f for f in _WIRE[name]['fields'] if f.get('tag')}
    if row.keys() - fields.keys():
        raise ValueError('unknown entry field')
    if any(f['cardinality'] == 'required' and key not in row for key, f in fields.items()):
        raise ValueError('missing required entry field')
    payload = bytearray()
    for key, value in row.items():
        f = fields[key]
        typ = f['managed_type_evidence']
        many = f['cardinality'] == 'repeated'
        if many and not isinstance(value, list):
            raise ValueError('invalid repeated entry field')
        values = value if many else [value]
        subtype = typ.get('generic_element', {}).get('managed_type') if many else typ.get('managed_type')
        for item in values:
            if subtype in ('uint32', 'bool') or typ.get('enum'):
                if not isinstance(item, int) or not 0 <= item <= 0xffffffff:
                    raise ValueError('invalid entry integer')
            elif subtype and subtype.startswith('proto.'):
                child = subtype.split('.', 1)[1]
                if child not in _WIRE:
                    raise ValueError('entry nested type not extracted: ' + child)
                item = _wire_message(child, item, codec)
            elif subtype == 'string':
                if not isinstance(item, str):
                    raise ValueError('invalid entry string')
            else:
                raise ValueError('unsupported entry field type')
            payload.extend(codec.field(f['tag'], item))
    return bytes(payload)


def _project_endless_status(status, snapshot):
    """Complete missing normal-mode title type in a response copy only."""
    rows = status.get('status_list')
    if not isinstance(rows, list):
        return status
    data = snapshot.get('endless_data')
    normal_types = frozenset((1, 2, 3, 4, 5, 6, 7, 8, 99))
    times = ('begin_time', 'end_time', 'close_time')
    projected = []
    for row in rows:
        if not isinstance(row, dict) or row.get('endless_type') != 1 or 'sin_type' in row:
            projected.append(row)
            continue
        row = dict(row)
        sin_type = 1  # JP get_EndlessType's default, not a persisted season fact.
        if isinstance(data, dict):
            candidate = data.get('sin_type')
            same_period = all(type(row.get(k)) is int and row[k] > 0 and
                              type(data.get(k)) is int and data[k] == row[k] for k in times)
            if same_period and type(candidate) is int and candidate in normal_types:
                sin_type = candidate
        row['sin_type'] = sin_type
        projected.append(row)
    return {**status, 'status_list': projected}


def gameplay_entry(cmd, save, request, codec, note_open):
    key, response, name = _ENTRY_COMMANDS[cmd]
    def unavailable(reason, code=1):
        # Codes are from each JP response enum; this does not create a season.
        note_open(reason)
        return response, codec.field(1, code), code
    saved = save.reload()
    snapshot = saved.get('local_snapshots', {})
    if key not in snapshot and (not isinstance(saved.get('main'), dict)
                                or type(saved['main'].get('level')) is not int
                                or type(saved.get('uid')) is not int):
        return unavailable('missing player data for live entry', 3 if cmd == 1251 else 1)
    if cmd in (139, 1251, 1264) and key not in snapshot:
        from modules29 import endless, ow_endless
        if cmd == 1264:
            return endless.status(save, b'', codec, None)
        if cmd == 1251:
            return ow_endless.data(save, b'', codec, None)
        return endless.data(save, b'', codec, None)
    if cmd in (608, 610) and (key not in snapshot or 'exboss_runtime' in saved):
        from modules29 import exboss
        if request:
            return unavailable('entry request does not match saved snapshot')
        if cmd == 608:
            return exboss.schedule(save, b'', codec, None)
        return exboss.info(save, b'', codec, None)
    if cmd in (608, 610) and 'exboss_runtime' not in saved:
        from modules29 import gm_config29, local_modes
        has_boss_snapshot = 'ex_boss_schedule' in snapshot or 'ex_boss_info' in snapshot
        try:
            projection = None
            if not has_boss_snapshot or saved.get('gm_exboss_overrides'):
                projection = local_modes.exboss(saved)
            if projection is not None:
                begin = projection[0]['begin_time']
                past = snapshot.get('ex_boss_schedule')
                expired = (isinstance(past, dict) and type(past.get('end_time')) is int and
                           past['end_time'] < begin)
                if not has_boss_snapshot or (expired and gm_config29.for_period(saved, begin) is not None):
                    snapshot = {**snapshot, 'ex_boss_schedule': projection[0], 'ex_boss_info': projection[1]}
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            return unavailable('offline exboss projection unavailable: ' + str(exc))
    if key not in snapshot:
        # The local backend has no event/season for an absent snapshot.  The
        # JP's NOT_OPEN handler dereferences boss_info, so it is unsafe when
        # the snapshot is absent.  FAIL avoids inventing its contents.
        code = {139: 3, 1251: 3, 1264: 1, 608: 1, 610: 1}[cmd]
        return unavailable('no local entry snapshot', code)
    state = snapshot.get(key)
    if not isinstance(state, dict):
        return unavailable('entry snapshot missing or invalid')
    state = dict(state)
    if cmd == 1264:
        state = _project_endless_status(state, snapshot)
    requested_level = state.pop('_request_level', None)
    if request and (cmd not in (139, 1251) or set(request) != {1} or
                    len(request[1]) != 1 or requested_level != request[1][0]):
        return unavailable('entry request does not match saved snapshot')
    if 'retcode' in state:
        return unavailable('entry retcode is not snapshot state')
    # JP consumers require these optional proto fields before accepting success.
    if cmd == 608 and not {'begin_time', 'end_time', 'min_level', 'image_path'} <= state.keys():
        return unavailable('schedule missing client-required fields')
    if cmd == 610:
        info = state.get('boss_info')
        if not isinstance(info, dict) or not {'enter_times', 'schedule_id', 'rank_id'} <= info.keys():
            return unavailable('boss info missing client-required fields')
    try:
        payload = _wire_message(name, {'retcode': 0, **state}, codec)
    except (KeyError, TypeError, ValueError) as exc:
        return unavailable(str(exc))
    return response, payload, 0

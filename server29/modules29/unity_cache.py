"""Keep Unity's per-UID display hints in sync with the selected offline save."""
import json
import re
import uuid
from urllib.parse import quote, unquote


def paid_ids(state):
    claims = set(state.get('mission_claims', ()))
    return {row['id'] for row in state.get('mail_list', ()) if row.get('type') == 1
            and (row.get('claimed') or row.get('story_mid') in claims)}


def park_stale_receipts(active, parked, state):
    """Restoring an earlier checkpoint keeps the same key, but can undo a claim."""
    if not active.is_dir():
        return
    paid = paid_ids(state)
    stale = None
    for path in active.iterdir():
        match = re.fullmatch(r'MAIL_INNER_([0-9]+)_[0-9]{8}_[0-9]{6}', path.name)
        if not match or int(match[1]) in paid or not path.is_file():
            continue
        if stale is None:
            stale = parked / ('stale-' + uuid.uuid4().hex)
            stale.mkdir(parents=True)
        path.rename(stale / path.name)


CAMERA = '_lastMainStoryCameraPosDict'
# First normal map on the 20:9 client can open around 1-8 or 2-10 when
# no camera position is saved. This is the client's observed left position
# on PDRM00. Chapter selection consumes it, then normal scrolling takes over.
LEFT_EDGE = -4.066502


def first_maps(state, positions):
    cleared = {s['id'] for s in state.get('stages', ()) if s.get('progress') == 1}
    result = list(positions)
    for chapter, first in ((1, 10101), (2, 10201)):
        key = {'Key': chapter, 'Value': 'Normal'}
        hint = {'Key': key, 'Value': LEFT_EDGE}
        if first in cleared:
            if hint in result:
                result.remove(hint)
        elif not any(isinstance(r, dict) and r.get('Key') == key for r in result):
            result.append(hint)
    return result


def early_story_location(player, state):
    """Drop the previous save's chapter shortcut when switching starter accounts."""
    if player.get('_lastWorldMapFeatureType') != 'GENERAL_ACTIVITY_MAIN_STORY':
        return {}
    keys = ('_lastChapterID', '_lastActID', '_lastWorldMapFeatureSelectedContentID')
    if not all(type(player.get(k)) is int for k in keys) or 'level' not in state.get('main', {}):
        return {}
    from modules29 import battle_stage
    progress = battle_stage.MainProgress(state)
    stages = battle_stage.main_catalog()['stages']
    if 10218 in progress.cleared or any(stages[str(i)]['chapterId'] > 2 for i in progress.cleared):
        return {}
    # Avoid selecting a locked chapter on a fresh save, or reopening 1-15
    # after restoring a chapter-two save. No chapter/quest state is changed.
    chapter = 2 if progress.allows(stages['10201']) else 1
    playable = [r for r in stages.values() if r['chapterId'] == chapter
                and r['difficulty'] == 1 and progress.allows(r)]
    if not playable:
        return {}
    return dict(zip(keys, (chapter, max(r['actId'] for r in playable), chapter)))


def reconcile(encoded, state, switched, wide=False):
    """Edit only known hints in USD_<uid>. Preserve every other serialized value."""
    if not encoded and not wide:
        return encoded
    if not encoded:
        # Match the initial value supplied by OfflineDisplay.prepare.
        encoded = quote('{"_isShowedBirthdayDialog":true}', safe='')
    raw = unquote(encoded, errors='strict')
    player = json.loads(raw)
    if not isinstance(player, dict):
        return encoded
    # The client treats a local read receipt as an attachment claim. Standalone
    # saves can reuse both uid and mail id, even with identical timestamps.
    paid = paid_ids(state)
    changes = {}
    for name in ('_allMailSet', '_readMailIdList'):
        entries = player.get(name)
        if isinstance(entries, list):
            changes[name] = [r for r in entries if not isinstance(r, dict)
                             or r.get('type') != 'MAIL_INNER' or r.get('id') in paid]
    if switched:
        changes.update(early_story_location(player, state))
        # Do not reuse a previous playthrough's scroll positions or pending
        # stage animations. Keep the current player's camera on ordinary restarts.
        for name in (CAMERA, '_needPlayLevelAnimationSet'):
            if isinstance(player.get(name), list):
                changes[name] = []
    if wide:
        positions = changes.get(CAMERA, player.get(CAMERA, []))
        # Unity serializes an empty dictionary as {} and populated ones as
        # a sequence of key/value pairs. Leave unfamiliar forms untouched.
        if isinstance(positions, list) or positions == {}:
            hints = first_maps(state, positions)
            if CAMERA in player:
                if hints or positions:
                    changes[CAMERA] = hints
            elif hints and encoded.endswith('%7D'):
                extra = (',' if player else '') + '"' + CAMERA + '":' + json.dumps(hints, separators=(',', ':'))
                encoded = encoded[:-3] + quote(extra + '}', safe='')
    for name, new in changes.items():
        if new == player[name]:
            continue
        prefix = '"' + name + '":'
        if raw.count(prefix) != 1:
            continue
        start = raw.index(prefix) + len(prefix)
        value, end = json.JSONDecoder().raw_decode(raw, start)
        if value != player[name]:
            continue
        old = quote(raw[start:end], safe='')
        replacement = quote(json.dumps(new, separators=(',', ':'), ensure_ascii=False), safe='')
        key = quote(prefix, safe='')
        encoded = encoded.replace(key + old, key + replacement, 1)
    return encoded


def prepare(app, state, switched):
    # Same Android preferences and multi-process mode as OfflineDisplay.java.
    prefs = app.getSharedPreferences(str(app.getPackageName()) + '.v2.playerprefs', 4)
    key = 'USD_' + str(int(state['uid']))
    before = str(prefs.getString(key, ''))
    metrics = app.getResources().getDisplayMetrics()
    short, long = sorted((metrics.widthPixels, metrics.heightPixels))
    after = reconcile(before, state, switched, wide=short > 0 and long >= short * 2)
    if after != before and not prefs.edit().putString(key, after).commit():
        raise OSError('Unity display cache commit failed')

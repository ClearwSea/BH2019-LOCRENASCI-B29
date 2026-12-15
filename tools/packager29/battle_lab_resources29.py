"""Pure-APK Unity asset patcher for the 2.9 GM Virtual Training Ground (stage 10998)."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZipFile

STAGE_ID = 10998
LUA_PATH = 'Lua/Levels/GM/battle-lab.lua'
LUA_KEY = 'lua/levels/gm/battle-lab.lua'
LUA_PATH_ID = 109980001

EXCEL_MEMBER = 'assets/bin/Data/r2a3-v2-excel.assets'
SETTING_MEMBER = 'assets/bin/Data/r2a3-v2-setting.assets'
GGM_MEMBER = 'assets/bin/Data/globalgamemanagers'

STAGE_DATA_PID = -5608157062377178130
TEXT_MAP_PID = -4798327142844528806
SETTING_TEMPLATE_PID = 3403341009610432206

TITLE_KEY = 'GM_BattleLab_Name'
TITLE_TEXT = '虚拟训练场'
DETAIL_KEY = 'GM_BattleLab_Detail'
DETAIL_TEXT = 'GM 本地训练场，无体力消耗与结算奖励。可在 GM 中随时切换木桩并补满 SP。'
CAPABILITIES = ['ai', 'hp', 'life', 'model', 'reset', 'shield', 'sp']


def _load_unitypy(unitypy_path: Path | str | None = None):
    if unitypy_path is not None:
        path_str = str(unitypy_path)
        if path_str not in sys.path:
            sys.path.insert(0, path_str)
    import UnityPy  # type: ignore
    return UnityPy


def _patch_excel(raw: bytes, UnityPy) -> bytes:
    env = UnityPy.load(raw)
    sf = next(iter(env.files.values()))

    stage_obj = sf.objects[STAGE_DATA_PID]
    stage_tt = stage_obj.read_typetree()
    items = stage_tt['itemList']
    by_id = {row['levelId']: row for row in items}
    if STAGE_ID in by_id:
        raise ValueError(f'StageData_Main already contains stage {STAGE_ID}')
    base_row = copy.deepcopy(by_id[901001])
    pic_row = by_id[10202]
    base_row.update({
        'levelId': STAGE_ID,
        'name': TITLE_KEY,
        'chapterId': 0,
        'actId': 0,
        'sectionId': 1,
        'difficulty': 1,
        'type': 13,
        'tag': [0],
        'battleType': 1,
        'enterTimes': 65535,
        'resetType': 0,
        'resetCoinID': 0,
        'resetCostType': 1,
        'resetTimes': 0,
        'staminaCost': 0,
        'playerExpReward': 0,
        'avatarExpReward': 0,
        'avatarExpInside': 0.0,
        'scoinReward': 0,
        'scoinInside': 0.0,
        'maxAvatarExpReward': 0,
        'maxScoinReward': 0,
        'maxProgress': 1,
        'highlightDisplayDropIdList': [0],
        'displayDropList': [0],
        'dropList': '0',
        'firstVRDropList': [],
        'firstDisplayDropList': [],
        'firstDropList': '0',
        'treasureDropList': [0],
        'treasureProbabilityPercent': 0,
        'treasureBaodi': 0,
        'recommendPlayerLevel': 1,
        'unlockPlayerLevel': 1,
        'unlockStarNum': 0,
        'preLevelID': [0],
        'displayTitle': TITLE_KEY,
        'displayDetail': DETAIL_KEY,
        'briefPicPath': pic_row['briefPicPath'],
        'detailPicPath': pic_row['detailPicPath'],
        'luaFile': LUA_PATH,
        'challengeList': [],
        'RecommendAvatarList': [],
        'hardLevel': 13,
        'HardCoeff': 13,
        'reviveTimes': 0,
        'loseDescList': [],
        'teamNum': 1,
        'maxNumList': [3],
        'restrictList': [0],
        'isTrunk': 0,
        'MonsterAttrShow': [2],
        'StageDetailID': 0,
        'IsOpenAutoMode': 0,
    })
    items.append(base_row)
    items.sort(key=lambda r: r['levelId'])
    stage_obj.save_typetree(stage_tt)

    text_obj = sf.objects[TEXT_MAP_PID]
    text_tt = text_obj.read_typetree()
    existing_keys = {row['ID'] for row in text_tt['itemList']}
    if TITLE_KEY in existing_keys or DETAIL_KEY in existing_keys:
        raise ValueError('TextMap already contains GM BattleLab keys')
    text_tt['itemList'].append({'ID': TITLE_KEY, 'Text': TITLE_TEXT})
    text_tt['itemList'].append({'ID': DETAIL_KEY, 'Text': DETAIL_TEXT})
    text_obj.save_typetree(text_tt)
    if __package__:
        from .story_cg29 import patch_login, patch_act_thresholds
    else:
        from story_cg29 import patch_login, patch_act_thresholds
    patch_login(sf)
    patch_act_thresholds(sf)

    return sf.save()


def _patch_setting(raw: bytes, lua_text: str, UnityPy) -> bytes:
    env = UnityPy.load(raw)
    sf = next(iter(env.files.values()))
    if LUA_PATH_ID in sf.objects:
        raise ValueError(f'r2a3-v2-setting.assets already contains path_id {LUA_PATH_ID}')
    tmpl = sf.objects[SETTING_TEMPLATE_PID]
    tt = tmpl.read_typetree()
    clone = copy.copy(tmpl)
    clone.path_id = LUA_PATH_ID
    clone.data = b''
    tt['m_Name'] = 'battle-lab.lua'
    tt['m_Script'] = lua_text
    clone.save_typetree(tt)
    sf.objects[LUA_PATH_ID] = clone
    if __package__:
        from .tower_jump29 import patch_tower
    else:
        from tower_jump29 import patch_tower
    patch_tower(sf)
    if __package__:
        from .story_cg29 import patch_opening, patch_auto_levels
    else:
        from story_cg29 import patch_opening, patch_auto_levels
    patch_opening(sf)
    patch_auto_levels(sf)
    sf.mark_changed()
    return sf.save()


def _patch_globalgamemanagers(raw: bytes, UnityPy) -> tuple[bytes, int]:
    env = UnityPy.load(raw)
    sf = next(iter(env.files.values()))
    setting_file_id = None
    for idx, ext in enumerate(sf.externals, start=1):
        if ext.path.lower().endswith('r2a3-v2-setting.assets'):
            setting_file_id = idx
            break
    if setting_file_id is None:
        raise ValueError('r2a3-v2-setting.assets not found in globalgamemanagers externals')

    rm_obj = next((o for o in sf.objects.values() if o.type.name == 'ResourceManager'), None)
    if rm_obj is None:
        raise ValueError('ResourceManager not found in globalgamemanagers')
    tt = rm_obj.read_typetree()
    container = tt['m_Container']
    if any(k == LUA_KEY for k, _ in container):
        raise ValueError(f'ResourceManager already contains {LUA_KEY}')
    container.append([LUA_KEY, {'m_FileID': setting_file_id, 'm_PathID': LUA_PATH_ID}])
    container.sort(key=lambda pair: pair[0])
    rm_obj.save_typetree(tt)
    return sf.save(), setting_file_id


def verify_patched_assets(excel_bytes: bytes, setting_bytes: bytes, ggm_bytes: bytes,
                          lua_text: str, setting_file_id: int, UnityPy) -> dict:
    ex_env = UnityPy.load(excel_bytes)
    ex_sf = next(iter(ex_env.files.values()))
    stage_items = ex_sf.objects[STAGE_DATA_PID].read_typetree()['itemList']
    stage_ids = [r['levelId'] for r in stage_items]
    if stage_ids != sorted(stage_ids):
        raise ValueError('StageData_Main itemList must remain sorted by levelId for BinarySearch')
    stages = {r['levelId']: r for r in stage_items}
    row = stages.get(STAGE_ID)
    if row is None or row['luaFile'] != LUA_PATH or row['staminaCost'] != 0:
        raise ValueError('StageData_Main readback verification failed')
    texts = {r['ID']: r['Text'] for r in ex_sf.objects[TEXT_MAP_PID].read_typetree()['itemList']}
    if texts.get(TITLE_KEY) != TITLE_TEXT or texts.get(DETAIL_KEY) != DETAIL_TEXT:
        raise ValueError('TextMap readback verification failed')

    set_env = UnityPy.load(setting_bytes)
    set_sf = next(iter(set_env.files.values()))
    lua_obj = set_sf.objects[LUA_PATH_ID].read()
    if lua_obj.m_Name != 'battle-lab.lua' or lua_obj.m_Script != lua_text:
        raise ValueError('r2a3-v2-setting.assets Lua TextAsset readback verification failed')

    ggm_env = UnityPy.load(ggm_bytes)
    ggm_sf = next(iter(ggm_env.files.values()))
    rm = next(o for o in ggm_sf.objects.values() if o.type.name == 'ResourceManager').read_typetree()
    matches = [v for k, v in rm['m_Container'] if k == LUA_KEY]
    if matches != [{'m_FileID': setting_file_id, 'm_PathID': LUA_PATH_ID}]:
        raise ValueError(f'ResourceManager readback verification failed: {matches}')

    return {
        'stage_id': STAGE_ID,
        'lua_key': LUA_KEY,
        'lua_path_id': LUA_PATH_ID,
        'setting_file_id': setting_file_id,
        'stage_count': len(stages),
        'text_count': len(texts),
        'setting_object_count': len(set_sf.objects),
        'resource_container_count': len(rm['m_Container']),
        'capabilities': CAPABILITIES,
    }


def patch_apk_resources(apk_path: Path, out_dir: Path, unitypy_path: Path | str | None = None,
                        lua_file: Path | None = None) -> tuple[Path, dict]:
    UnityPy = _load_unitypy(unitypy_path)
    if lua_file is None:
        lua_file = Path(__file__).with_name('battle-lab.lua')
    lua_text = lua_file.read_text(encoding='utf-8')

    out_dir.mkdir(parents=True, exist_ok=True)
    with ZipFile(apk_path) as z_in:
        excel_raw = z_in.read(EXCEL_MEMBER)
        setting_raw = z_in.read(SETTING_MEMBER)
        ggm_raw = z_in.read(GGM_MEMBER)

    excel_out = _patch_excel(excel_raw, UnityPy)
    if __package__:
        from .shop_resources29 import patch as shop_patch
    else:
        from shop_resources29 import patch as shop_patch
    excel_out, shop_audit = shop_patch(excel_out, UnityPy, links=True)
    setting_out = _patch_setting(setting_raw, lua_text, UnityPy)
    ggm_out, setting_file_id = _patch_globalgamemanagers(ggm_raw, UnityPy)

    audit = verify_patched_assets(excel_out, setting_out, ggm_out, lua_text, setting_file_id, UnityPy)

    outputs = [
        (EXCEL_MEMBER, 'r2a3-v2-excel.assets', excel_out),
        (SETTING_MEMBER, 'r2a3-v2-setting.assets', setting_out),
        (GGM_MEMBER, 'globalgamemanagers', ggm_out),
    ]
    manifest_rows = []
    for member, filename, payload in outputs:
        (out_dir / filename).write_bytes(payload)
        manifest_rows.append({
            'member': member,
            'path': filename,
            'sha256': hashlib.sha256(payload).hexdigest(),
        })
    manifest_path = out_dir / 'merge-manifest.json'
    manifest_path.write_text(json.dumps(manifest_rows, indent=2) + '\n', encoding='utf-8')
    audit['shop'] = shop_audit
    audit['members'] = manifest_rows
    (out_dir / 'battle-lab-resources-audit.json').write_text(
        json.dumps(audit, indent=2, ensure_ascii=False) + '\n', encoding='utf-8'
    )
    return manifest_path, audit

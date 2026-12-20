import json
import os
from pathlib import Path
import tempfile
import threading
import uuid

from modules29 import resource_recovery, awake, core_skills

BASE = Path(__file__).resolve().parent
EVIDENCE = BASE / 'fixtures' / 'id_validation.json'
# JP 2.9 reports 5002 after recruiting an avatar on both ABIs. This is
# a client-only acknowledgement, absent from the CN tutorial reward tables.
GUIDE_IDS = frozenset(json.loads((BASE / 'fixtures' / 'guide_ids29.json').read_text(encoding='utf8'))['ids']) | {5002}


def fresh_account():
    """Common first login for missing files, the editor and both GM reset routes."""
    state = json.loads((BASE / "fixtures/save_v29.json").read_bytes())
    state["main"].update(level=1, exp=0, friends_point=0, skill_point=0,
                         skill_point_limit=50, auto_equipment_limit=500,
                         equipment_size_limit=500, stamina=resource_recovery.stamina_limit(1))
    state["finished_guides"] = []
    state["client_reports"] = []
    return state


def normalize_progress(state):
    from modules29 import extra_story
    from modules29.battle_stage import normalize_main_completion, chapter_one_floor
    if state.get('goodfeel_day') or any(a.get('today_has_add_goodfeel') for a in state.get('avatars', ())):
        from modules29.daily import roll_goodfeel
        roll_goodfeel(state)
    normalize_main_completion(state)
    extra_story.normalize_progress(state)
    chapter_one_floor(state)
    core_skills.normalize(state)
    awake.sync(state)
    # Old sales left detached recycle metadata. Drop it before the next
    # equipment grant can reuse a vacated high UID.
    legacy = state.get('stigmata_affixes')
    if isinstance(legacy, dict) and legacy:
        existing = {str(i['unique_id']) for i in state.get('stigmata', ())}
        for key in legacy.keys() - existing:
            del legacy[key]
    for item in state.get('stigmata', ()):
        # Old same-chain edits cleared the flag but retained the rolled state.
        if not item.get('is_affix_identify') and any(item.get(k) for k in (
                'rune_list', 'wait_select_rune_list', 'slot_num', 'refine_value', 'promote_times')):
            item['is_affix_identify'] = True


class Save:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.interrupted_stage = None
        self._observed_at = resource_recovery.clock()
        if not self.path.exists():
            evidence = json.loads(EVIDENCE.read_text(encoding='utf8'))
            expected = {'AvatarData': ('avatarID',101), 'WeaponData':('ID',20001), 'StigmataData':('ID',30001), 'StageData_Main':('levelId',10101)}
            for table,(key,value) in expected.items():
                if not any(row.get(key)==value for row in evidence['records'][table]['matches']):
                    raise ValueError(f'missing table evidence {table} {value}')
            # The same login contract as the editor and GM reset, with no old guides or reports.
            self.data = fresh_account()
            self.commit()
        else:
            self.reload()
    def reload(self, *, now=None):
        with self.lock:
            raw = self.path.read_text(encoding='utf8')
            self.data = json.loads(raw)
            main_sync = now is not None
            changed = False
            # Legacy snapshots stay byte-identical for read-only entry requests.
            # First main-data sync starts their clocks. Existing clocks always tick.
            if now is not None or 'resource_recovery' in self.data:
                if now is None:
                    now = resource_recovery.clock()
                initialized = False
                if 'resource_recovery' not in self.data:
                    initialized = resource_recovery.synchronize(self.data, min(now, self._observed_at))
                changed = resource_recovery.synchronize(self.data, now) or initialized
            normalize_progress(self.data)
            if changed or (main_sync and self.data != json.loads(raw)):
                self._write()
            return self.data
    def mail_cache_key(self):
        """Persist an Android cache namespace without advancing mission state."""
        with self.lock:
            key = self.data.get('mail_cache_key')
            if not isinstance(key, str) or len(key) != 32 or any(ch not in '0123456789abcdef' for ch in key):
                key = self.data['mail_cache_key'] = uuid.uuid4().hex
                self._write()
            return key

    def commit(self):
        with self.lock:
            normalize_progress(self.data)
            from modules29.story_missions import remember_earned
            remember_earned(self.data)
            if "auto_equipment_limit" in self.data["main"]:
                resource_recovery.sync_capacity(self.data)
            resource_recovery.synchronize(self.data, resource_recovery.clock(), recover=False)
            self._write()
    def _write(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        staged = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf8', dir=self.path.parent,
                                             prefix='.' + self.path.name + '.', suffix='.tmp',
                                             delete=False) as stream:
                staged = Path(stream.name)
                stream.write(json.dumps(self.data, ensure_ascii=False, indent=2) + '\n')
                stream.flush()
                os.fsync(stream.fileno())
            staged.replace(self.path)
        finally:
            if staged is not None:
                staged.unlink(missing_ok=True)
    def finish_local_cg(self, ids, force):
        # The same table-backed IDs are accepted for normal and forced reports.
        if not ids or any(type(i) is not int or i not in GUIDE_IDS for i in ids):
            return None
        with self.lock:
            self.reload()
            done=self.data['finished_guides']
            changed = False
            for guide in ids:
                if guide not in done:
                    done.append(guide)
                    changed = True
            if changed:
                self.commit()
            return list(dict.fromkeys(ids))
    def append_report(self, report):
        with self.lock:
            self.reload()
            self.data.setdefault('client_reports', []).append(report)
            self.commit()
    def select(self, collection, ids, key='id'):
        rows=self.reload()[collection]
        return rows if 0 in ids else [row for row in rows if row[key] in ids]

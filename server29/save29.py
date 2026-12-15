import json
from pathlib import Path
import threading

from modules29 import resource_recovery, awake, core_skills

BASE = Path(__file__).resolve().parent
EVIDENCE = BASE / 'fixtures' / 'id_validation.json'
GUIDE_IDS = frozenset(json.loads((BASE / 'fixtures' / 'guide_ids29.json').read_text(encoding='utf8'))['ids'])

def normalize_progress(state):
    from modules29.battle_stage import normalize_main_completion, chapter_one_floor
    normalize_main_completion(state)
    chapter_one_floor(state)
    core_skills.normalize(state)
    awake.sync(state)
    for item in state.get('stigmata', ()):
        # Old same-chain edits cleared the flag but retained the rolled state.
        if not item.get('is_affix_identify') and any(item.get(k) for k in (
                'rune_list', 'wait_select_rune_list', 'slot_num', 'refine_value', 'promote_times')):
            item['is_affix_identify'] = True


class Save:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        self._observed_at = resource_recovery.clock()
        if not self.path.exists():
            evidence = json.loads(EVIDENCE.read_text(encoding='utf8'))
            expected = {'AvatarData': ('avatarID',101), 'WeaponData':('ID',20001), 'StigmataData':('ID',30001), 'StageData_Main':('levelId',10101)}
            for table,(key,value) in expected.items():
                if not any(row.get(key)==value for row in evidence['records'][table]['matches']):
                    raise ValueError(f'missing table evidence {table} {value}')
            # The same login contract as the editor and GM reset, with no old guides or reports.
            self.data = json.loads((BASE / "fixtures/save_v29.json").read_text(encoding="utf8"))
            self.data["main"].update(level=1, exp=0, auto_equipment_limit=500, stamina=resource_recovery.stamina_limit(1))
            self.data["finished_guides"] = []
            self.data["client_reports"] = []
            self.commit()
        else:
            self.reload()
    def reload(self, *, now=None):
        with self.lock:
            self.data=json.loads(self.path.read_text(encoding='utf8'))
            # Legacy snapshots stay byte-identical for read-only entry requests.
            # First main-data sync starts their clocks. Existing clocks always tick.
            if now is not None or 'resource_recovery' in self.data:
                if now is None:
                    now = resource_recovery.clock()
                initialized = False
                if 'resource_recovery' not in self.data:
                    initialized = resource_recovery.synchronize(self.data, min(now, self._observed_at))
                if resource_recovery.synchronize(self.data, now) or initialized:
                    self._write()
            normalize_progress(self.data)
            return self.data
    def commit(self):
        with self.lock:
            normalize_progress(self.data)
            if "auto_equipment_limit" in self.data["main"]:
                resource_recovery.sync_capacity(self.data)
            resource_recovery.synchronize(self.data, resource_recovery.clock(), recover=False)
            self._write()
    def _write(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        tmp=self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.data,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        tmp.replace(self.path)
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

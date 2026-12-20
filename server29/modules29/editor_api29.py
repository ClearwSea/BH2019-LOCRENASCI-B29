"""2.9 editor proposal. Invoke only with the running Context's shared Save.

The public wire format adapts 2.9 native keys to the existing Java AccountView.
"""
from modules29.resource_recovery import equipment_limit
from modules29 import core_skills
from copy import deepcopy
import hashlib
import json
import os
import tempfile
from pathlib import Path
import uuid

BASE = Path(__file__).resolve().parents[1]
SLOTS = {1:'weapon_unique_id', 2:'stigmata_unique_id_1', 3:'stigmata_unique_id_2', 4:'stigmata_unique_id_3'}
ALIASES = {'weapon_list':'weapons', 'stigmata_list':'stigmata', 'material_list':'materials', 'stage_list':'stages', 'avatar_list':'avatars'}
UINT = 0xffffffff


def number(value, minimum=0, maximum=UINT):
    if type(value) is not int or not minimum <= value <= maximum: raise ValueError('invalid integer')
    return value


def revision(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf8')).hexdigest()


def wire(state):
    result = deepcopy(state)
    for alias, native in ALIASES.items(): result[alias] = deepcopy(state[native])
    for row in result['avatar_list']: row['avatar_id'] = row['id']
    levels = state.get('island', {}).get('cabin_levels', {})
    result['cabin_list'] = [{'type':int(k), 'level':v, 'extend_grade':1} for k,v in levels.items()]
    return result


def native(account):
    if not isinstance(account, dict): raise ValueError('invalid account')
    result = deepcopy(account)
    for alias, key in ALIASES.items():
        if alias not in result or not isinstance(result[alias], list): raise ValueError('missing wire list ' + alias)
        result[key] = result.pop(alias)
    for row in result['avatars']:
        if row.pop('avatar_id', None) != row.get('id'): raise ValueError('avatar id mismatch')
    result.pop('cabin_list', None)
    return result


class EditorAPI:
    def __init__(self, save, catalog, prototype, story):
        self.save, self.catalog = save, catalog
        self.prototype, self.story = prototype, story
        self.base = None
        growth = catalog['growth']['records']
        self.growth = growth
        self.rows = {}
        for table, key in [('WeaponData','ID'),('StigmataData','ID'),('MaterialData','ID'),('AvatarData','avatarID'),('AvatarSubSkillData','avatarSubSkillId'),('DressData','dressID'),('PlayerLevelData','level'),('AvatarLevelData','level')]:
            self.rows[table] = {r[key]:r for r in growth[table]}
        self.p1 = catalog['records']
        editor_path=BASE/'fixtures'/'editor_catalog29.json'
        self.editor_catalog=catalog.get('editor29')
        if self.editor_catalog is None and editor_path.is_file():
            self.editor_catalog=json.loads(editor_path.read_text(encoding='utf8'))
        self.costs = {name:{r['ID']:r for r in self.p1[name]} for name in ('WeaponData','StigmataData')}
        if self.editor_catalog:
            for table,key in (('WeaponData','weapon_costs'),('StigmataData','stigmata_costs')):
                for entry in self.editor_catalog[key]:
                    meta=self.rows[table].get(entry['ID'])
                    if not meta or meta['baseType']!=entry['baseType'] or meta['maxLv']!=entry['maxLv']:
                        raise ValueError('editor catalog gear mismatch')
                    current=self.costs[table].get(entry['ID'])
                    if current and current['cost']!=entry['cost']: raise ValueError('gear cost mismatch')
                    self.costs[table][entry['ID']]=dict(entry, cost=number(entry['cost']))
        # Validate each supplied form against 2.9 metadata, independently of artwork status.
        if self.editor_catalog:
            for root, forms in prototype.get('gearForms',{}).items():
                for form in forms:
                    identity=form.get('id')
                    matches=[name for name in ('WeaponData','StigmataData') if identity in self.rows[name]]
                    if len(matches)!=1: raise ValueError('unknown or ambiguous gear form')
                    table=matches[0]; native_meta=self.rows[table][identity]; actual=self.costs[table].get(identity)
                    if (not actual or prototype.get('gearRoots',{}).get(str(identity))!=int(root)
                            or form.get('maxLv')!=native_meta['maxLv'] or form.get('baseType')!=native_meta['baseType']
                            or form.get('star')!=actual['rarity'] or form.get('cost')!=actual['cost']
                            or (table=='StigmataData' and form.get('slot')!=actual['baseType'])):
                        raise ValueError('gear form metadata mismatch: '+str(identity))
        self.avmeta = {r['avatarID']:r for r in self.p1['AvatarData']}
        p9_path=BASE/'fixtures'/'p9_growth_catalog.json'
        self.artifact_subs={}
        if p9_path.is_file():
            p9=json.loads(p9_path.read_text(encoding='utf8'))['records']['AvatarSubSkillData']
            self.artifact_subs={r['avatarSubSkillId']:r for r in p9}
        self.levels = {r['level']:r for r in self.p1['AvatarLevelData']}
        # Catalog required by SaveModel and AccountView. Extra fields are not invented.
        self.ui_catalog = {k.lower():deepcopy(v) for k,v in growth.items()}
        cards_path = BASE / 'fixtures' / 'gacha_avatars.json'
        if cards_path.exists():
            cards=json.loads(cards_path.read_text(encoding='utf8'))['avatars']
            fragments={r['avatar']:r['fragment'] for r in cards}
            for row in self.ui_catalog['avatardata']:
                row['avatarFragmentID']=fragments.get(row['avatarID'],0)
        self.stage_rows = {}
        for row in (self.editor_catalog['stages'] if self.editor_catalog else self.p1.get('StageData_Main', [])):
            if 'challengeList' in row and 'preLevelID' in row:
                self.stage_rows[row['levelId']] = row
        main_ids={r['id'] for r in story.get('stages',[]) if isinstance(r,dict) and 'id' in r}
        if not main_ids: main_ids=set(self.stage_rows) if not self.editor_catalog else set()
        self.ui_catalog['stages']=[dict(self.stage_rows[i],id=i,kind='story',editor_chapter_id=self.stage_rows[i]['chapterId'])
            for i in sorted(main_ids) if i in self.stage_rows]
        if self.editor_catalog:
            areas={r['areaId']:r['chapterId'] for r in self.editor_catalog['extra_areas']}
            mappings={}
            for act in self.editor_catalog['extra_acts']:
                chapter=areas.get(act['areaId'])
                if chapter is None: raise ValueError('extra area missing chapter')
                for identity in act['stageIdList']:
                    if identity in mappings and mappings[identity]!=chapter: raise ValueError('ambiguous extra stage')
                    mappings[identity]=chapter
            self.ui_catalog['stages'] += [dict(self.stage_rows[i],id=i,kind='extra',editor_chapter_id=c)
                for i,c in mappings.items() if i in self.stage_rows]

    def _snapshot(self):
        with self.save.lock: return deepcopy(self.save.reload())

    def _validate(self, state):
        if not isinstance(state,dict): raise ValueError('account must be an object')
        number(state.get('uid'),1)
        if not isinstance(state.get('token'),str) or not isinstance(state.get('main'),dict): raise ValueError('invalid identity')
        main=state['main']
        if not {'nickname','level','exp','hcoin','scoin','stamina'} <= main.keys(): raise ValueError('missing captain fields')
        level=number(main.get('level'),1,80)
        if level not in self.rows['PlayerLevelData']: raise ValueError('invalid captain level')
        for k in ('exp','hcoin','scoin','stamina','friends_point','skill_point','skill_point_limit','equipment_size_limit'):
            if k in main: number(main[k])
        if not isinstance(main.get('nickname',''),str): raise ValueError('invalid nickname')
        if main.get('scoin',0)>main.get('scoin_limit',100000000): raise ValueError('scoin limit')
        inv={}
        for key,table in [('weapons','WeaponData'),('stigmata','StigmataData')]:
            if not isinstance(state.get(key),list): raise ValueError('invalid equipment list')
            for item in state[key]:
                if not isinstance(item,dict): raise ValueError('invalid equipment')
                uid=number(item.get('unique_id'),1); meta=self.rows[table].get(item.get('id'))
                if uid in inv or meta is None: raise ValueError('duplicate uid or unknown gear')
                number(item.get('level'),1,meta['maxLv']); number(item.get('exp',0))
                if 'is_protected' in item and type(item['is_protected']) is not bool: raise ValueError('invalid protection')
                if key=='stigmata':
                    for field in ('slot_num','refine_value','promote_times'):
                        if field in item: number(item[field])
                    for field in ('rune_list','wait_select_rune_list'):
                        runes=item.get(field,[])
                        if not isinstance(runes,list): raise ValueError('invalid rune list')
                        for rune in runes:
                            if not isinstance(rune,dict): raise ValueError('invalid rune')
                            number(rune.get('rune_id'),1); number(rune.get('strength_percent'))
                inv[uid]=(key,item,meta)
        if len(inv)>main.get('equipment_size_limit', max(2500,len(inv))): raise ValueError('equipment capacity 装备容量不足')
        if not isinstance(state.get('avatars'),list): raise ValueError('invalid avatars')
        seen=set(); used=set()
        for a in state['avatars']:
            aid=a.get('id'); meta=self.rows['AvatarData'].get(aid)
            if not meta or aid in seen: raise ValueError('unknown or duplicate avatar')
            seen.add(aid); star=number(a.get('star',0),0,5); number(a.get('fragment',0),0,9999)
            for field in ('exp','touch_goodfeel','stage_goodfeel'):
                if field in a: number(a[field])
            if not star:
                if any(a.get(f,0) for f in SLOTS.values()): raise ValueError('locked avatar equipped')
                continue
            al=number(a.get('level',1),1,self.rows['PlayerLevelData'][level]['avatarLevelLimit'])
            if star<meta['unlockStar']: raise ValueError('invalid avatar rank')
            dresses=a.get('dress_list',[])
            if not isinstance(dresses,list) or len(set(dresses))!=len(dresses): raise ValueError('invalid dress list')
            for dress in dresses:
                dmeta=self.rows['DressData'].get(dress)
                if not dmeta or aid not in dmeta['avatarIDList']: raise ValueError('invalid dress ownership')
            worn=a.get('dress_id',0)
            if worn not in (0,aid) and worn not in dresses: raise ValueError('unowned dress')
            skill_rows=a.get('skill_list',[])
            if not isinstance(skill_rows,list): raise ValueError('invalid skills')
            skill_ids=set(); sub_ids=set()
            for skill in skill_rows:
                if not isinstance(skill,dict): raise ValueError('invalid skill')
                sid=number(skill.get('skill_id'),1)
                if sid in skill_ids or sid not in meta['skillList']: raise ValueError('invalid skill ownership')
                skill_ids.add(sid)
                subs=skill.get('sub_skill_list',[])
                if not isinstance(subs,list): raise ValueError('invalid subskills')
                for sub in subs:
                    if not isinstance(sub,dict): raise ValueError('invalid subskill')
                    ident=number(sub.get('sub_skill_id'),1); smeta=self.rows['AvatarSubSkillData'].get(ident)
                    artifact=self.artifact_subs.get(ident,{})
                    if ident in sub_ids or not smeta or not (smeta['skillId']==sid or artifact.get('ArtifactSkillID')==sid):
                        raise ValueError('invalid subskill ownership')
                    sub_ids.add(ident); number(sub.get('level'),0,smeta['maxLv'])
                    if 'is_mask' in sub and type(sub['is_mask']) is not bool: raise ValueError('invalid skill mask')
            cost=0
            for slot,field in SLOTS.items():
                uid=number(a.get(field,0))
                if not uid: continue
                if uid in used or uid not in inv: raise ValueError('duplicate or missing equipped item')
                used.add(uid); kind,item,gear=inv[uid]
                if slot==1:
                    if kind!='weapons' or gear['baseType'] not in self.avmeta[aid]['weaponBaseTypeList']: raise ValueError('weapon type')
                elif kind!='stigmata' or gear['baseType']!=slot-1: raise ValueError('stigmata slot')
                meta_cost=self.costs['WeaponData' if slot==1 else 'StigmataData'].get(item['id'])
                if meta_cost is None: raise ValueError('missing 2.9 gear cost: '+str(item['id']))
                cost+=meta_cost['cost']
            if cost>self.levels[al]['cost']: raise ValueError('equipment load')
        avatar_ids=seen
        if not isinstance(state.get('materials'),list): raise ValueError('invalid materials')
        seen=set()
        for row in state['materials']:
            mid=row.get('id'); meta=self.rows['MaterialData'].get(mid)
            if mid in seen or meta is None: raise ValueError('unknown or duplicate material')
            seen.add(mid); number(row.get('num'),0,meta['quantityLimit'])
        for key in ('stages','teams','finished_guides'):
            if not isinstance(state.get(key),list): raise ValueError('invalid '+key)
        stage_ids=set()
        for row in state['stages']:
            identity=number(row.get('id'),1)
            if identity in stage_ids: raise ValueError('duplicate stage')
            stage_ids.add(identity)
            number(row.get('progress',0))
            challenges=row.get('challenge_index_list',[])
            if not isinstance(challenges,list) or len(set(challenges))!=len(challenges): raise ValueError('stage challenges')
            for challenge in challenges: number(challenge)
            if self.editor_catalog:
                meta=self.stage_rows.get(identity)
                if meta is None: raise ValueError('unknown stage')
                if row.get('progress',0)>meta['maxProgress']: raise ValueError('stage progress')
                if any(i>=len(meta['challengeList']) for i in challenges): raise ValueError('stage challenge index')
        card=state.get('player_card',{})
        if not isinstance(card,dict): raise ValueError('invalid player card')
        card_avatars=card.get('avatar_ids',[])
        if not isinstance(card_avatars,list) or any(type(aid) is not int or (aid and aid not in avatar_ids) for aid in card_avatars): raise ValueError('invalid player card avatar')
        world=state.get('openworld_data')
        if world is not None and not isinstance(world,dict): raise ValueError('invalid openworld data')
        for team in state['teams']:
            if not isinstance(team,dict) or not isinstance(team.get('avatar_ids'),list): raise ValueError('invalid team')
            number(team.get('stage_type'),1)
            if any(type(aid) is not int or aid not in avatar_ids for aid in team['avatar_ids']): raise ValueError('unknown team avatar')
        custom=state.get('custom_teams',[])
        if not isinstance(custom,list): raise ValueError('invalid custom teams')
        custom_ids=set()
        for team in custom:
            if not isinstance(team,dict): raise ValueError('invalid custom team')
            tid=number(team.get('team_id'),1)
            if tid in custom_ids: raise ValueError('duplicate custom team')
            custom_ids.add(tid)
            if not isinstance(team.get('avatar_ids'),list) or any(type(aid) is not int or aid not in avatar_ids for aid in team['avatar_ids']): raise ValueError('invalid custom team avatars')
            if 'name' in team and not isinstance(team['name'],str): raise ValueError('invalid team name')
        if self.editor_catalog:
            chapter_ids={r['chapterId'] for r in self.editor_catalog['chapters']}
            chapters=state.get('finished_chapter_list',[])
            if not isinstance(chapters,list) or any(type(x) is not int or x not in chapter_ids for x in chapters) or len(set(chapters))!=len(chapters): raise ValueError('invalid finished chapters')
            from save29 import GUIDE_IDS
            guide_ids=GUIDE_IDS
            for guide in state['finished_guides']:
                if number(guide,1) not in guide_ids: raise ValueError('unknown guide')
            island=state.get('island',{})
            if not isinstance(island,dict) or not isinstance(island.get('cabin_levels',{}),dict): raise ValueError('invalid island')
            cabins={(r['cabinType'],r['level']) for r in self.editor_catalog['cabins']}
            for key,value in island.get('cabin_levels',{}).items():
                if not isinstance(key,str) or not key.isdecimal() or (int(key),number(value,1)) not in cabins: raise ValueError('invalid cabin')
            upgrades=island.get('cabin_upgrades',{})
            if not isinstance(upgrades,dict): raise ValueError('invalid cabin upgrades')
            cabin_types={r['cabinType'] for r in self.editor_catalog['cabins']}
            for key,value in upgrades.items():
                if not isinstance(key,str) or not key.isdecimal() or int(key) not in cabin_types: raise ValueError('invalid cabin upgrade')
                number(value)
        runtime=state.get('stage_runtime',{})
        if not isinstance(runtime,dict) or not isinstance(runtime.get('settlements',[]),list): raise ValueError('invalid stage runtime')
        active=runtime.get('active')
        if active is not None:
            if not isinstance(active,dict) or not {'stage_id','avatar_ids','sign_key','fingerprint','begin_response'} <= active.keys(): raise ValueError('invalid active stage')
            if active.get('kind') == 'battle_lab29':
                from modules29 import battle_lab29
                if (active['stage_id'] != battle_lab29.STAGE_ID or not isinstance(active.get('token'), str)
                        or not active['token'] or not isinstance(active['avatar_ids'], list)
                        or not 1 <= len(active['avatar_ids']) <= 3
                        or any(type(aid) is not int for aid in active['avatar_ids'])
                        or len(set(active['avatar_ids'])) != len(active['avatar_ids'])):
                    raise ValueError('invalid training session')
                number(active.get('revision'), 1)
            elif self.editor_catalog and active['stage_id'] not in self.stage_rows:
                raise ValueError('unknown active stage')
            if not isinstance(active['avatar_ids'],list) or any(aid not in avatar_ids for aid in active['avatar_ids']): raise ValueError('invalid active avatars')
            if any(not isinstance(active[k],str) for k in ('sign_key','fingerprint','begin_response')): raise ValueError('invalid active state')
        dorm=state.get('dormitory',{})
        if not isinstance(dorm,dict): raise ValueError('invalid dormitory')
        rooms=dorm.get('room_avatars',{})
        if not isinstance(rooms,dict): raise ValueError('invalid dorm rooms')
        home_path=BASE/'fixtures'/'home_catalog.json'
        if rooms and home_path.is_file():
            home=json.loads(home_path.read_text(encoding='utf8'))
            allowed=({a['id'] for a in state['avatars'] if a.get('star')} | set(home['initial_avatars'])) & set(home['avatars'])
            residents=[]
            for key,rows in rooms.items():
                if key not in home['room_limits'] or not isinstance(rows,list) or len(rows)>home['room_limits'][key]: raise ValueError('invalid dorm room')
                residents.extend(rows)
            if len(set(residents))!=len(residents) or not set(residents)<=allowed: raise ValueError('invalid dorm avatars')

    def _sync_progress(self, state):
        """Project table-backed chapter completion and the observed opening CG."""
        if not self.editor_catalog: raise ValueError('missing chapter metadata')
        stages={row['id']:row for row in state['stages']}
        chapters=state.setdefault('finished_chapter_list',[])
        if not isinstance(chapters,list) or any(type(x) is not int for x in chapters):
            raise ValueError('invalid finished chapters')
        done=set(chapters)
        for chapter in self.editor_catalog['chapters']:
            final=chapter['chapterMaxLevelID']; meta=self.stage_rows.get(final); saved=stages.get(final)
            if meta and saved and saved.get('progress',0)>=meta['maxProgress'] and meta['maxProgress']>0:
                if chapter['chapterId'] not in done:
                    chapters.append(chapter['chapterId']); done.add(chapter['chapterId'])
        # Stage unlocks do not report movie playback. 41001 is the version PV.

    def _publish(self, state, expected=None):
        with self.save.lock:
            previous=deepcopy(self.save.reload())
            if expected is not None and revision(previous)!=expected: raise ValueError('save changed since load')
            core_skills.normalize(state)
            self._validate(state)
            path=self.save.path; directory=path.parent/'backups'; directory.mkdir(parents=True,exist_ok=True)
            backup=directory/(path.name+'.'+uuid.uuid4().hex+'.bak')
            fd, staged = tempfile.mkstemp(prefix='.account-backup-', dir=directory)
            staged = Path(staged)
            try:
                with os.fdopen(fd, 'wb') as target, path.open('rb') as source:
                    target.write(source.read())
                    target.flush()
                    os.fsync(target.fileno())
                staged.replace(backup)
            finally:
                staged.unlink(missing_ok=True)
            if state == previous and state == json.loads(backup.read_bytes()):
                return str(backup), previous
            self.save.data=deepcopy(state)
            try: self.save.commit()
            except BaseException:
                self.save.data=previous
                raise
            return str(backup), deepcopy(self.save.data)

    def _apply(self, state, op):
        from modules29 import awake
        self._apply_one(state, op)
        if op.get('op') in ('avatar','skill','skills_max'):
            awake.sync(state)

    def _apply_one(self, state, op):
        if not isinstance(op,dict): raise ValueError('invalid operation')
        name=op.get('op'); main=state['main']
        if name=='captain':
            # Template nickname and self_desc are locked in the save editor (editable in-game only).
            allowed={'level','exp','hcoin','scoin','stamina','friends_point','skill_point','skill_point_limit','equipment_size_limit'}
            values={k:v for k,v in op.items() if k!='op'}
            if not values or set(values)-allowed: raise ValueError('captain fields')
            for k,v in values.items():
                number(v)
            if 'equipment_size_limit' in values:
                main.pop('auto_equipment_limit', None)
            main.update(values)
            if 'level' in values and 'equipment_size_limit' not in values:
                from modules29.resource_recovery import sync_capacity
                sync_capacity(state)
        elif name in ('material','materials','materials_fill'):
            values={str(op['id']):op['num']} if name=='material' else op.get('values')
            if not isinstance(values,dict) or not values: raise ValueError('invalid materials')
            owned={r['id']:r for r in state['materials']}
            for raw,value in values.items():
                try: mid=int(raw)
                except (ValueError,TypeError): raise ValueError('material id')
                meta=self.rows['MaterialData'].get(mid)
                if not meta: raise ValueError('unknown material')
                number(value,0,meta['quantityLimit'])
                if name=='materials_fill': value=max(value,owned.get(mid,{}).get('num',0))
                previous = owned.get(mid, {}).get('num', 0)
                if value > previous:
                    from modules29.story_missions import record_acquisition
                    record_acquisition(state, mid, value - previous)
                if mid not in owned: owned[mid]={'id':mid,'num':0}; state['materials'].append(owned[mid])
                owned[mid]['num']=value
        elif name in ('equipment_add','equipment_edit','equipment_delete'):
            inventory={r['unique_id']:(key,r) for key in ('weapons','stigmata') for r in state[key]}
            if name=='equipment_add':
                kind=op.get('kind'); key={'weapon':'weapons','stigmata':'stigmata'}.get(kind)
                if not key: raise ValueError('equipment kind')
                uid=number(max(inventory,default=0)+1,1)
                item={'unique_id':uid}; state[key].append(item)
            else:
                uid=number(op.get('unique_id',op.get('uid')),1)
                if uid not in inventory: raise ValueError('unknown equipment')
                key,item=inventory[uid]
                from modules29 import avatar_equip
                item_kind = 3 if key == 'weapons' else 4
                if name=='equipment_delete':
                    if avatar_equip.removal_error(state, item_kind, item, avatar_equip.equipped_ids(state)):
                        raise ValueError('equipped or protected')
                    state[key].remove(item); state.get('stigmata_affixes',{}).pop(str(uid),None); return
                avatar_equip._check_training(state, item_kind, uid)
            table='WeaponData' if key=='weapons' else 'StigmataData'
            identity=op.get('id',item.get('id'))
            if name=='equipment_add' and op.get('maxed',False):
                if type(op['maxed']) is not bool: raise ValueError('invalid maxed flag')
                roots=self.prototype.get('gearRoots',{}); root=roots.get(str(identity))
                forms=self.prototype.get('gearForms',{}).get(str(root),[])
                if root is None or not forms: raise ValueError('missing gear forms')
                identity=forms[-1]['id']
                if roots.get(str(identity))!=root: raise ValueError('invalid gear form')
            meta=self.rows[table].get(identity)
            if not meta: raise ValueError('unknown gear')
            old=item.get('id'); level=op.get('level',item.get('level',1))
            number(level,1,meta['maxLv']); exp=number(op.get('exp',item.get('exp',0)))
            protected=op.get('is_protected',item.get('is_protected',False))
            if type(protected) is not bool: raise ValueError('invalid protection')
            if old is not None and old!=identity:
                roots=self.prototype.get('gearRoots',{})
                if roots.get(str(old))!=roots.get(str(identity)) or roots.get(str(old)) is None: raise ValueError('different evolution chain')
                # Affixes, pending rolls and legacy recycle data belong to the UID.
            item.update(id=identity,level=level,exp=exp,is_protected=protected)
            if old is not None and old != identity:
                avatar_equip._check_saved_slots(state, uid, avatar_equip._slot_records())
        elif name in ('equipment_equip','equipment_exchange'):
            def avatar(aid):
                return next((a for a in state['avatars'] if a['id']==aid and a.get('star')),None)
            if name=='equipment_exchange':
                a=avatar(op.get('avatar_id_1')); b=avatar(op.get('avatar_id_2'))
                if not a or not b or a is b: raise ValueError('invalid exchange')
                f=SLOTS[1]; a[f],b[f]=b.get(f,0),a.get(f,0)
            else:
                a=avatar(op.get('avatar_id')); slot=op.get('slot'); uid=number(op.get('unique_id',op.get('uid')))
                if not a or slot not in SLOTS or slot==1 and uid==0: raise ValueError('invalid equip')
                a[SLOTS[slot]]=uid
        elif name=='avatar':
            aid=number(op.get('avatar_id'),1); meta=self.rows['AvatarData'].get(aid)
            if not meta: raise ValueError('unknown avatar')
            a=next((x for x in state['avatars'] if x['id']==aid),None)
            if a is None: a={'id':aid,'star':0,'fragment':0}; state['avatars'].append(a)
            old=a.get('star',0); star=number(op.get('star',old),0,5)
            if star and star < meta['unlockStar']: raise ValueError('star below unlock rank')
            if not old and star:
                if len(state['weapons'])+len(state['stigmata'])>=equipment_limit(state): raise ValueError('equipment capacity 装备容量不足')
                uid=max((r['unique_id'] for k in ('weapons','stigmata') for r in state[k]),default=0)+1
                number(uid,1); state['weapons'].append({'id':meta['initialWeapon'],'unique_id':uid,'level':1,'exp':0})
                a.update(level=1,exp=0,weapon_unique_id=uid)
            if old and not star:
                for field in SLOTS.values(): a.pop(field,None)
            a['star']=star
            for field in ('fragment','level','touch_goodfeel'):
                if field in op: a[field]=number(op[field])
        elif name=='skill':
            a=next((x for x in state['avatars'] if x['id']==op.get('avatar_id') and x.get('star')),None)
            sub=self.rows['AvatarSubSkillData'].get(op.get('sub_skill_id')); skill=op.get('skill_id')
            artifact=self.artifact_subs.get(op.get('sub_skill_id'),{})
            if not a or not sub or skill not in self.rows['AvatarData'][a['id']]['skillList'] or not (sub['skillId']==skill or artifact.get('ArtifactSkillID')==skill): raise ValueError('invalid skill')
            level=number(op.get('level'),0,sub['maxLv'])
            if artifact:
                if level and skill == artifact['ArtifactSkillID'] and not a.get('artifact',{}).get('level'):
                    raise ValueError('请先解锁增幅核心')
                if not sub['skillId'] and level > core_skills.core_limit(a,artifact):
                    raise ValueError('增幅核心等级不足')
                skill=sub['skillId'] or skill
            rank=max([sub['unlockStar']] + [r['starNeed'] for r in sub.get('upLevelStarNeedList',[]) if r['level'] and r['level']<=level])
            if level and (a['level'] < sub['unlockLv']+sub['unlockLvAdd']*(level-1) or a['star'] < rank): raise ValueError('角色等级或星级不足，请先提升角色等级与星级')
            skills=a.setdefault('skill_list',[]); entry=next((x for x in skills if x['skill_id']==skill),None)
            if entry is None: entry={'skill_id':skill,'sub_skill_list':[]}; skills.append(entry)
            row=next((x for x in entry['sub_skill_list'] if x['sub_skill_id']==sub['avatarSubSkillId']),None)
            if row is None: row={'sub_skill_id':sub['avatarSubSkillId'],'is_mask':False}; entry['sub_skill_list'].append(row)
            row['level']=level
        elif name=='skills_max':
            a=next((x for x in state['avatars'] if x['id']==op.get('avatar_id') and x.get('star')),None)
            if not a: raise ValueError('invalid avatar')
            meta=self.rows['AvatarData'][a['id']]
            cap=self.rows['PlayerLevelData'][main['level']]['avatarLevelLimit']
            if op.get('auto_promote') and cap>=80:
                a['star']=5
                a['level']=max(a.get('level',1),80)
            alv=a.get('level',1); astar=a.get('star',1)
            skills=a.setdefault('skill_list',[])
            for sid in meta['skillList']:
                matching=[s for s in self.rows['AvatarSubSkillData'].values()
                          if s['skillId']==sid or (not s['skillId'] and
                             self.artifact_subs.get(s['avatarSubSkillId'],{}).get('ArtifactSkillID')==sid)]
                if not matching: continue
                entry=next((x for x in skills if x['skill_id']==sid),None)
                for sub in matching:
                    best=0
                    ceiling=sub['maxLv']
                    if not sub['skillId']:
                        ceiling=min(ceiling,core_skills.core_limit(a,self.artifact_subs[sub['avatarSubSkillId']]))
                    for lv in range(ceiling,0,-1):
                        req_lv=sub['unlockLv']+sub['unlockLvAdd']*(lv-1)
                        req_star=max([sub['unlockStar']]+[r['starNeed'] for r in sub.get('upLevelStarNeedList',[]) if r['level'] and r['level']<=lv])
                        if alv>=req_lv and astar>=req_star:
                            best=lv; break
                    if best<=0: continue
                    if entry is None: entry={'skill_id':sid,'sub_skill_list':[]}; skills.append(entry)
                    row=next((x for x in entry['sub_skill_list'] if x['sub_skill_id']==sub['avatarSubSkillId']),None)
                    if row is None: entry['sub_skill_list'].append({'sub_skill_id':sub['avatarSubSkillId'],'level':best,'is_mask':False})
                    elif row['level']<best: row['level']=best
        elif name=='recommended_loadout':
            aid=number(op.get('avatar_id'),1); plan=op.get('plan'); quality=op.get('quality')
            if plan not in ('newbie','superior') or quality not in ('initial','max'): raise ValueError('invalid recommendation')
            avatar=next((a for a in state['avatars'] if a['id']==aid and a.get('star')),None)
            meta=next((v for v in self.prototype.get('valkyries',[]) if v.get('id')==aid),None)
            if not avatar or not meta: raise ValueError('missing avatar recommendation')
            ids=meta.get('advIds',{}).get(plan,{})
            if set(ids)!={'weapon','st1','st2','st3'}: raise ValueError('missing recommendation ids')
            forms=self.prototype.get('gearForms',{}); roots=self.prototype.get('gearRoots',{})
            if len(state['weapons'])+len(state['stigmata'])+4>equipment_limit(state): raise ValueError('equipment capacity 装备容量不足')
            uid=max((r['unique_id'] for k in ('weapons','stigmata') for r in state[k]),default=0)
            number(uid+4,1)
            for index,key in enumerate(('weapon','st1','st2','st3'),1):
                root=number(ids[key],1); variants=forms.get(str(root))
                if not isinstance(variants,list) or not variants: raise ValueError('missing gear forms')
                form=variants[0 if quality=='initial' else -1]; identity=number(form.get('id'),1)
                table='WeaponData' if index==1 else 'StigmataData'; itemmeta=self.rows[table].get(identity)
                if roots.get(str(identity))!=root or not itemmeta or form.get('maxLv')!=itemmeta['maxLv']:
                    raise ValueError('invalid gear form')
                uid+=1; target='weapons' if index==1 else 'stigmata'
                state[target].append({'id':identity,'unique_id':uid,'level':1 if quality=='initial' else itemmeta['maxLv'],'exp':0})
                avatar[SLOTS[index]]=uid
        elif name=='cabin':
            from modules29 import home
            import time
            kind=number(op.get('cabin_type'),1); level=number(op.get('level'),1)
            if number(op.get('extend_grade',1),1)!=1: raise ValueError('2.9 cabin extension not supported')
            if not self.editor_catalog: raise ValueError('missing cabin metadata')
            meta=next((r for r in self.editor_catalog['cabins'] if r['cabinType']==kind and r['level']==level),None)
            if not meta or (level>1 and main['level']<meta['playerLevelNeed']): raise ValueError('invalid cabin level')
            island=state.setdefault('island',{})
            if str(kind) in island.get('cabin_upgrades',{}): raise ValueError('cabin upgrade in progress')
            if level > home.CABIN_CAPS.get(str(kind), 0):
                raise ValueError('cabin extension limit')
            if str(kind) == home.COLLECT_CABIN:
                home.settle_collect_progress(state, int(time.time()))
            # Keep the existing grade on a downgrade. When setting a higher
            # level, supply the minimum matching grade to the actual game.
            grades = island.setdefault('cabin_extends', {})
            grade = grades.get(str(kind), 1)
            while level > home.HOME_RULES['extend_grades'][f'{kind}:{grade}']['max_level']:
                grade += 1
            grades[str(kind)] = grade
            island.setdefault('cabin_levels',{})[str(kind)]=level
        elif name=='story_unlock':
            identity=number(op.get('stage_id'),1)
            if state.get('stage_runtime',{}).get('active') is not None: raise ValueError('stage in progress')
            if identity not in self.stage_rows: raise ValueError('missing 2.9 stage metadata')
            staged={r['id']:r for r in state['stages']}
            visiting=set(); prepared=set()
            candidates=[r for r in self.ui_catalog['stages'] if r['kind']=='story']
            def unlock(sid):
                if sid in visiting: raise ValueError('stage prerequisite cycle')
                if sid in prepared: return
                row=self.stage_rows.get(sid)
                if not row: raise ValueError('missing prerequisite metadata')
                if main['level']<row['unlockPlayerLevel']: raise ValueError('stage player level')
                visiting.add(sid)
                prerequisites = list(row['preLevelID'])
                if row.get('type') == 1:
                    from modules29.battle_stage import MODE_GATES
                    prerequisites.extend(MODE_GATES.get(row['difficulty'], ()))
                for previous in dict.fromkeys(prerequisites):
                    if previous:
                        unlock(previous)
                        staged[previous]['progress']=self.stage_rows[previous]['maxProgress']
                        staged[previous]['is_done']=True
                required=row['unlockStarNum']
                def earned():
                    return sum(len(staged.get(r['id'],{}).get('challenge_index_list',[])) for r in candidates
                        if r['chapterId']==row['chapterId'] and r['difficulty']==row['difficulty'])
                for candidate in candidates:
                    if earned()>=required: break
                    other=candidate['id']
                    if (other>=sid or other in visiting or candidate['chapterId']!=row['chapterId']
                            or candidate['difficulty']!=row['difficulty'] or not candidate['challengeList']): continue
                    unlock(other)
                    saved=staged[other]; saved['progress']=candidate['maxProgress']; saved['is_done']=True
                    stars=saved.setdefault('challenge_index_list',[])
                    for index in range(len(candidate['challengeList'])):
                        if earned()>=required: break
                        if index not in stars: stars.append(index)
                if earned()<required: raise ValueError('stage star prerequisites unavailable')
                visiting.remove(sid)
                if sid not in staged:
                    staged[sid]={'id':sid,'progress':0,'challenge_index_list':[]}
                    state['stages'].append(staged[sid])
                prepared.add(sid)
            unlock(identity)
            if self.editor_catalog: self._sync_progress(state)
        elif name=='story_max_stars':
            selected=[r for r in self.ui_catalog['stages'] if r['kind']==op.get('kind') and
                      r['editor_chapter_id']==op.get('chapter_id') and r['difficulty']==op.get('difficulty')]
            # A partial fixture cannot establish every stage in a chapter.
            if not selected or not self.editor_catalog:
                raise ValueError('complete chapter metadata unavailable')
            for meta in selected:
                self._apply(state,{'op':'story_unlock','stage_id':meta['id']})
            staged={r['id']:r for r in state['stages']}
            for meta in selected:
                sid=meta['id']; row=staged.get(sid)
                if row is None: row={'id':sid}; state['stages'].append(row)
                if main['level']<meta['unlockPlayerLevel']: raise ValueError('stage player level')
                row['progress']=meta['maxProgress']; row['is_done']=True
                row['challenge_index_list']=list(range(len(meta['challengeList'])))
            self._sync_progress(state)
        elif name=='costume':
            did=op.get('dress_id',op.get('equip')); meta=self.rows['DressData'].get(did)
            if type(did) is not int: raise ValueError('invalid costume')
            if did==0 and 'equip' in op and 'avatar_id' in op: meta=None
            elif not meta or meta['dressType']!=1: raise ValueError('invalid costume')
            if 'avatar_id' in op:
                a=next((x for x in state['avatars'] if x['id']==op['avatar_id'] and x.get('star')),None)
                if not a or did and (a['id'] not in meta['avatarIDList'] or did not in a.get('dress_list',[])): raise ValueError('costume ownership')
                a['dress_id']=did
            else:
                owned=op.get('owned')
                if type(owned) is not bool: raise ValueError('invalid costume ownership')
                targets=[x for x in state['avatars'] if x['id'] in meta['avatarIDList']]
                if not targets: raise ValueError('costume avatar absent')
                for a in targets:
                    dresses=a.setdefault('dress_list',[])
                    if owned and did not in dresses: dresses.append(did)
                    if not owned and did in dresses:
                        if a.get('dress_id')==did: raise ValueError('costume equipped')
                        dresses.remove(did)
        else:
            raise ValueError('unsupported editor operation: '+str(name))

    def dispatch(self, action, payload):
        if not isinstance(payload,dict): raise ValueError('payload must be an object')
        if action=='sources': return [{'id':'current','title':'当前存档'}]
        if action=='load':
            if payload.get('id')!='current': raise ValueError('unknown source')
            state=self._snapshot(); self.base=revision(state)
            return {'account':wire(state),'catalog':deepcopy(self.ui_catalog)}
        if action=='create':
            from save29 import fresh_account
            kind=payload.get('kind'); uid=number(payload.get('uid'),1)
            if kind not in ('starter','starter_first_login','full_level'): raise ValueError('unknown template')
            current=self._snapshot()
            state=fresh_account()
            state['uid']=uid; state['token']=current['token']
            if kind=='full_level':
                from modules29.presets_gm import apply_full_preset
                import threading
                class MemorySave:
                    def __init__(self,data): self.data=deepcopy(data); self.lock=threading.RLock()
                    def reload(self): return self.data
                    def commit(self): pass
                state=apply_full_preset(MemorySave(state))
            self._validate(state); self.base=revision(current)
            return {'account':wire(state),'catalog':deepcopy(self.ui_catalog)}
        if action=='apply':
            if self.base is None: raise ValueError('session not open')
            state=native(payload.get('account')); self._apply(state,payload.get('operation')); self._validate(state)
            return wire(state)
        if action=='save':
            if self.base is None: raise ValueError('session not open')
            state=native(payload.get('account'))
            backup, state=self._publish(state,self.base)
            self.base=revision(state)
            return {'account':wire(state),'backup':backup}
        if action=='runtime_apply':
            with self.save.lock:
                state=deepcopy(self.save.reload())
                self._apply(state,payload.get('operation')); self._validate(state)
                backup, state=self._publish(state)
                return {'account':state,'backup':backup}
        if action=='export': return {'account':self._snapshot()}
        if action=='import':
            state=deepcopy(payload.get('account'))
            backup, state=self._publish(state)
            self.base=None
            return {'account':state,'backup':backup}
        if action=='close': self.base=None; return {}
        raise ValueError('unsupported action')

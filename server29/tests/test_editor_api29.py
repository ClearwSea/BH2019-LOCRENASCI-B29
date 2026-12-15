"""Portable integration tests for the *installed* modules29.editor_api29.

Run after merging the proposal and fixture into server29. External inputs are
optional; see CONTRACT.md. No proposal-directory path is embedded here.
"""
import json
import os
from pathlib import Path
import tempfile
import unittest
from copy import deepcopy
import threading

from modules29.editor_api29 import EditorAPI, native
from save29 import Save

SERVER = Path(os.environ.get('BH3_SERVER29_ROOT', Path(__file__).resolve().parents[1]))
FIXTURES = SERVER / 'fixtures'

def read(path):
    return json.loads(Path(path).read_text(encoding='utf8'))

class PortableEditorTests(unittest.TestCase):
    def setUp(self):
        temp_dir=os.environ.get('BH3_EDITOR_TEST_TMP')
        self.temp=tempfile.TemporaryDirectory(dir=temp_dir)
        self.path=Path(self.temp.name)/'account.json'
        self.path.write_text(json.dumps(read(FIXTURES/'save_v29.json'),ensure_ascii=False),encoding='utf8')
        editor_file=Path(os.environ.get('BH3_EDITOR29_CATALOG',str(FIXTURES/'editor_catalog29.json')))
        catalog={'records':read(FIXTURES/'p1_catalog.json')['records'],
                 'growth':read(FIXTURES/'growth_catalog.json'), 'editor29':read(editor_file)}
        proto=read(os.environ['BH3_EDITOR_PROTOTYPE']) if os.environ.get('BH3_EDITOR_PROTOTYPE') else {}
        story=read(os.environ['BH3_EDITOR_STORY']) if os.environ.get('BH3_EDITOR_STORY') else {}
        self.api=EditorAPI(Save(self.path),catalog,proto,story)
    def tearDown(self): self.temp.cleanup()
    def test_draft_validation_backup_and_import(self):
        before=self.path.read_bytes()
        a=self.api.dispatch('load',{'id':'current'})['account']
        b=self.api.dispatch('apply',{'account':a,'operation':{'op':'material','id':1101,'num':7}})
        self.assertEqual(self.path.read_bytes(),before)
        with self.assertRaises(ValueError):
            self.api.dispatch('apply',{'account':a,'operation':{'op':'material','id':1101,'num':2**32}})
        saved=self.api.dispatch('save',{'account':b})
        self.assertEqual(Path(saved['backup']).read_bytes(),before)
        exported=self.api.dispatch('export',{})['account']
        imported=self.api.dispatch('import',{'account':exported})
        self.assertEqual(self.api.dispatch('export',{})['account'],imported['account'])
        with self.assertRaises(ValueError): self.api.dispatch('apply',{'account':a,'operation':{'op':'abyss_set'}})
    def test_templates_and_undo(self):
        for kind in ('starter','starter_first_login','full_level'):
            account=self.api.dispatch('create',{'uid':2,'kind':kind})['account']
            self.assertEqual(account['uid'],2)
            self.assertEqual(account['main']['level'],80 if kind=='full_level' else 1)
            from save29 import GUIDE_IDS
            if kind!='full_level': self.assertEqual(account['finished_guides'], [])
            if kind=='full_level':
                self.assertEqual(len(account['avatar_list']),39)
                self.assertEqual(set(account['finished_guides']), GUIDE_IDS)
        a=self.api.dispatch('load',{'id':'current'})['account']
        b=self.api.dispatch('apply',{'account':a,'operation':{'op':'captain','hcoin':8}})
        c=self.api.dispatch('apply',{'account':a,'operation':{'op':'captain','scoin':4}})
        self.assertEqual((b['main']['hcoin'],c['main']['hcoin'],c['main']['scoin']),(8,0,4))

    def test_equipment_skill_and_costume_validation(self):
        a=self.api.dispatch('load',{'id':'current'})['account']
        b=self.api.dispatch('apply',{'account':a,'operation':{'op':'equipment_add','kind':'stigmata','id':30062,'level':1}})
        uid=max(r['unique_id'] for r in b['stigmata_list'])
        with self.assertRaisesRegex(ValueError,'stigmata slot'):
            self.api.dispatch('apply',{'account':b,'operation':{'op':'equipment_equip','avatar_id':101,'slot':2,'unique_id':uid}})
        b=self.api.dispatch('apply',{'account':a,'operation':{'op':'avatar','avatar_id':101,'level':7}})
        c=self.api.dispatch('apply',{'account':b,'operation':{'op':'skill','avatar_id':101,'skill_id':11,'sub_skill_id':101,'level':1}})
        self.assertEqual(c['avatar_list'][0]['skill_list'][0]['sub_skill_list'][0]['level'],1)
        with self.assertRaises(ValueError): self.api.dispatch('apply',{'account':c,'operation':{'op':'costume','dress_id':999999,'owned':True}})

    def test_cabin_and_material_limits(self):
        a=self.api.dispatch('load',{'id':'current'})['account']
        with self.assertRaises(ValueError): self.api.dispatch('apply',{'account':a,'operation':{'op':'cabin','cabin_type':3,'level':2,'extend_grade':1}})
        a=self.api.dispatch('apply',{'account':a,'operation':{'op':'captain','level':80}})
        b=self.api.dispatch('apply',{'account':a,'operation':{'op':'cabin','cabin_type':3,'level':2,'extend_grade':1}})
        self.assertEqual(b['island']['cabin_levels']['3'],2)
        limit=self.api.rows['MaterialData'][1101]['quantityLimit']
        b=self.api.dispatch('apply',{'account':b,'operation':{'op':'material','id':1101,'num':limit}})
        self.assertEqual(b['material_list'][0]['num'],limit)
        with self.assertRaises(ValueError): self.api.dispatch('apply',{'account':b,'operation':{'op':'material','id':1101,'num':limit+1}})

    def test_asset_gear_mismatch_is_rejected(self):
        if not self.api.prototype.get('gearForms'): self.skipTest('set BH3_EDITOR_PROTOTYPE for form verification')
        proto=deepcopy(self.api.prototype); next(iter(proto['gearForms'].values()))[0]['cost']+=1
        with self.assertRaisesRegex(ValueError,'metadata mismatch'):
            EditorAPI(self.api.save,self.api.catalog,proto,self.api.story)

    def test_equipment_evolution_protection_and_delete(self):
        self.api.prototype['gearRoots']={'20001':20001,'20002':20001}
        a=self.api.dispatch('load',{'id':'current'})['account']
        b=self.api.dispatch('apply',{'account':a,'operation':{'op':'equipment_add','kind':'weapon','id':20001,'level':1}})
        uid=max(row['unique_id'] for row in b['weapon_list'])
        c=self.api.dispatch('apply',{'account':b,'operation':{'op':'equipment_edit','unique_id':uid,'id':20002,'level':1,'is_protected':True}})
        with self.assertRaisesRegex(ValueError,'protected'):
            self.api.dispatch('apply',{'account':c,'operation':{'op':'equipment_delete','unique_id':uid}})
        self.assertTrue(next(row for row in c['weapon_list'] if row['unique_id']==uid)['is_protected'])

    def test_refuse_unknown_stage_and_abyss(self):
        a=self.api.dispatch('load',{'id':'current'})['account']
        for operation in ({'op':'story_unlock','stage_id':999999},{'op':'abyss_set','floor':1}):
            with self.assertRaises(ValueError): self.api.dispatch('apply',{'account':a,'operation':operation})

    def test_recommendation_forms_and_capacity(self):
        account=self.api.dispatch('load',{'id':'current'})['account']
        ids=[20001,30001,30062,30115]; keys=['weapon','st1','st2','st3']
        self.api.prototype={'valkyries':[{'id':101,'advIds':{'newbie':dict(zip(keys,ids))}}],
            'gearRoots':{str(i):i for i in ids},
            'gearForms':{str(i):[{'id':i,'maxLv':self.api.rows['WeaponData' if n==0 else 'StigmataData'][i]['maxLv']}] for n,i in enumerate(ids)}}
        result=self.api.dispatch('apply',{'account':account,'operation':{'op':'recommended_loadout','avatar_id':101,'plan':'newbie','quality':'initial'}})
        bag={r['unique_id']:r for k in ('weapon_list','stigmata_list') for r in result[k]}
        avatar=result['avatar_list'][0]
        self.assertEqual([bag[avatar[k]]['id'] for k in ('weapon_unique_id','stigmata_unique_id_1','stigmata_unique_id_2','stigmata_unique_id_3')],ids)
        small=self.api.dispatch('apply',{'account':account,'operation':{'op':'captain','equipment_size_limit':2}})
        with self.assertRaisesRegex(ValueError,'capacity'):
            self.api.dispatch('apply',{'account':small,'operation':{'op':'recommended_loadout','avatar_id':101,'plan':'newbie','quality':'initial'}})

    def test_commit_failure_and_runtime_transaction(self):
        a=self.api.dispatch('load',{'id':'current'})['account']
        b=self.api.dispatch('apply',{'account':a,'operation':{'op':'captain','hcoin':8}})
        before=self.path.read_bytes(); commit=self.api.save.commit
        def fail(): raise OSError('injected')
        self.api.save.commit=fail
        with self.assertRaises(OSError): self.api.dispatch('save',{'account':b})
        self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual(self.api.save.data['main']['hcoin'],a['main']['hcoin'])
        self.api.save.commit=commit
        result=self.api.dispatch('runtime_apply',{'operation':{'op':'material','id':1101,'num':4}})
        self.assertEqual(result['account']['materials'][0]['num'],4)
        self.assertEqual(self.api.save.reload()['materials'][0]['num'],4)

    def test_cross_chapter_guides_and_stage_response(self):
        from modules29.core_login import stage_data
        from game29 import CODEC
        state=self.api.save.reload(); state['main']['level']=80; state['finished_guides']=[]
        self.api.save.commit()
        editor=self.api.catalog['editor29']
        self.api.story={'stages':[{'id':r['levelId']} for r in editor['stages'] if r['type']==1]}
        self.api=EditorAPI(self.api.save,self.api.catalog,{},self.api.story)
        account=self.api.dispatch('load',{'id':'current'})['account']
        result=self.api.dispatch('apply',{'account':account,'operation':{'op':'story_unlock','stage_id':10201}})
        self.assertIn(1,result['finished_chapter_list'])
        self.assertEqual(result['finished_guides'], [])
        result['finished_guides'] = [40001, 41001]
        stages={r['id']:r for r in result['stage_list']}
        self.assertEqual(stages[10115]['progress'],self.api.stage_rows[10115]['maxProgress'])
        self.api.dispatch('save',{'account':result})
        _,body,_=stage_data(self.api.save,CODEC.field(1,0),CODEC)
        self.assertIn(1,CODEC.decode(body).get(3,[]))
        result2=self.api.dispatch('apply',{'account':result,'operation':{'op':'story_unlock','stage_id':10201}})
        self.assertEqual(result2['finished_chapter_list'].count(1),1)
        self.assertEqual(result2['finished_guides'], [40001, 41001])

    def test_story_stars_and_level_guard(self):
        state=self.api.save.reload(); state['main']['level']=80;self.api.save.commit()
        editor=self.api.catalog['editor29']
        story={'stages':[{'id':r['levelId']} for r in editor['stages'] if r['type']==1]}
        self.api=EditorAPI(self.api.save,self.api.catalog,{},story)
        account=self.api.dispatch('load',{'id':'current'})['account']
        gated=self.api.dispatch('apply',{'account':account,'operation':{'op':'story_unlock','stage_id':10132}})
        rows={r['id']:r for r in gated['stage_list']}
        earned=sum(len(r.get('challenge_index_list',[])) for sid,r in rows.items() if sid in self.api.stage_rows and self.api.stage_rows[sid]['chapterId']==1 and self.api.stage_rows[sid]['difficulty']==1)
        self.assertGreaterEqual(earned,self.api.stage_rows[10132]['unlockStarNum'])
        all_stars=self.api.dispatch('apply',{'account':account,'operation':{'op':'story_max_stars','kind':'story','chapter_id':1,'difficulty':1}})
        first=next(r for r in all_stars['stage_list'] if r['id']==10101)
        self.assertEqual(first['challenge_index_list'],list(range(len(self.api.stage_rows[10101]['challengeList']))))
        self.assertIn(1,all_stars['finished_chapter_list'])

    def test_import_rejects_invalid_references_without_backup(self):
        good=self.api.dispatch('export',{})['account']; before=self.path.read_bytes()
        variants=[]
        value=deepcopy(good); value['teams'][0]['avatar_ids']=[999999]; variants.append(value)
        value=deepcopy(good); value['avatars'][0]['dress_list']=[999999]; variants.append(value)
        value=deepcopy(good); value['avatars'][0]['skill_list']=[{'skill_id':11,'sub_skill_list':[{'sub_skill_id':999999,'level':1}]}]; variants.append(value)
        value=deepcopy(good); value['finished_chapter_list']=[99999]; variants.append(value)
        value=deepcopy(good); value['openworld_data']=[]; variants.append(value)
        value=deepcopy(good); value['stages'][0]['id']=999999; variants.append(value)
        value=deepcopy(good); value['main'].pop('stamina'); variants.append(value)
        value=deepcopy(good); value['stage_runtime']={'active':{'stage_id':10101}}; variants.append(value)
        value=deepcopy(good); value['dormitory']={'room_avatars':{'1011':[999999]}}; variants.append(value)
        for value in variants:
            with self.subTest(value=list(value)):
                with self.assertRaises(ValueError): self.api.dispatch('import',{'account':value})
                self.assertEqual(before,self.path.read_bytes())
        self.assertFalse((self.path.parent/'backups').exists())

    def test_shared_save_lock_and_stale_draft(self):
        account=self.api.dispatch('load',{'id':'current'})['account']
        changed=self.api.dispatch('apply',{'account':account,'operation':{'op':'captain','hcoin':7}})
        started=threading.Event(); done=threading.Event(); errors=[]
        def publish():
            started.set()
            try: self.api.dispatch('save',{'account':changed})
            except Exception as exc: errors.append(exc)
            finally: done.set()
        with self.api.save.lock:
            worker=threading.Thread(target=publish);worker.start();self.assertTrue(started.wait(2));self.assertFalse(done.wait(.1))
            self.api.save.reload()['main']['hcoin']=9;self.api.save.commit()
        worker.join(2);self.assertTrue(done.is_set());self.assertEqual(len(errors),1)
        self.assertEqual(self.api.save.reload()['main']['hcoin'],9)

    def test_sakura_fields_survive_edits_and_import(self):
        a=self.api.dispatch('load',{'id':'current'})['account']
        a['openworld_data']={'cur_story_list':[{'story_id':101,'unknown':5}],'unknown':{'keep':[1,2]}}
        b=self.api.dispatch('apply',{'account':a,'operation':{'op':'captain','hcoin':4}})
        self.assertEqual(b['openworld_data'],a['openworld_data'])
        with self.assertRaises(ValueError): self.api.dispatch('apply',{'account':b,'operation':{'op':'sakura_set_part','story_id':101,'cycle':1}})
        self.api.dispatch('save',{'account':b})
        exported=self.api.dispatch('export',{})['account']
        self.api.dispatch('import',{'account':exported})
        self.assertEqual(self.api.dispatch('export',{})['account']['openworld_data'],a['openworld_data'])

    def test_optional_user_supplied_account_without_touching_source(self):
        path=os.environ.get('BH3_EDITOR_TEST_ACCOUNT')
        if not path: self.skipTest('set BH3_EDITOR_TEST_ACCOUNT to a read-only isolated account')
        source=Path(path); original=source.read_bytes(); self.path.write_bytes(original)
        self.api=EditorAPI(Save(self.path),self.api.catalog,self.api.prototype,self.api.story)
        loaded=self.api.dispatch('load',{'id':'current'})['account']
        from modules29 import awake
        expected=json.loads(original)
        awake.sync(expected)
        self.assertEqual(native(loaded),expected)
        self.assertEqual(self.path.read_bytes(),original)
        self.api.dispatch('save',{'account':loaded})
        self.assertEqual(self.api.dispatch('export',{})['account'],expected)
        self.assertEqual(self.path.read_bytes(),original)
        self.assertEqual(source.read_bytes(),original)

if __name__=='__main__': unittest.main()

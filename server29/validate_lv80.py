"""Validate Lv80 local save identifiers and chapter predecessor closure against CN 2.9."""
import argparse, hashlib, json, sys
import dev_paths29
from pathlib import Path
REF=dev_paths29.REFERENCE

def validate(path,output,reference=REF):
 reference=Path(reference); sys.path.insert(0,str(reference/'packages'))
 import UnityPy
 d=json.loads(path.read_text(encoding='utf8'))
 guide_fields={'TutorialData': ('id',), 'StageTutorialData': ('tutorialId',),
               'CgData': ('CgID','initialUnlock','CgPath','CgPlayMode')}
 names={'AvatarData','WeaponData','StigmataData','DressData','StageData_Main','ChapterData','PlayerLevelData','MaterialData'} | guide_fields.keys()
 tables={}
 source=reference/'v29-excel.cab'
 for obj in UnityPy.load(str(source)).objects:
  if obj.type.name=='MonoBehaviour' and obj.peek_name() in names:
   t=obj.read_typetree(); tables[t['m_Name']]={'path_id':obj.path_id,'rows':t['itemList']}
 assert set(tables)==names, 'missing table'
 def find(table,key,val):
  rows=[r for r in tables[table]['rows'] if r[key]==val]
  assert len(rows)==1, f'{table} {val}: {len(rows)} matches'
  return rows[0]
 used={name:[] for name in names}
 def record(table,key,val,cols):
  r=find(table,key,val)
  used[table].append({c:r[c] for c in cols}); return r
 m=d['main']; level=record('PlayerLevelData','level',m['level'],['level','exp','stamina','avatarLevelLimit'])
 assert m['level']==80 and 0<=m['stamina']<=level['stamina'] and 0<=m['scoin']<=100000000 and m['hcoin']>=0
 avatars={a['id']:a for a in d['avatars']}; assert len(avatars)==len(d['avatars']) and m['assistant_avatar_id'] in avatars
 weapons={x['unique_id']:x for x in d['weapons']}; stigmas={x['unique_id']:x for x in d['stigmata']}
 unique=list(weapons)+list(stigmas); assert len(unique)==len(set(unique)) and all(x>0 for x in unique)
 for w in weapons.values(): record('WeaponData','ID',w['id'],['ID','weaponType','baseType'])
 for s in stigmas.values(): record('StigmataData','ID',s['id'],['ID','baseType'])
 for a in avatars.values():
  ar=record('AvatarData','avatarID',a['id'],['avatarID','classID','roleID','initialWeapon'])
  if not a['star']:
   assert a['fragment']>=0 and not a.get('weapon_unique_id'), 'invalid locked avatar'
   continue
  assert 1<=a['level']<=level['avatarLevelLimit'] and a['weapon_unique_id'] in weapons
  equipped=find('WeaponData','ID',weapons[a['weapon_unique_id']]['id'])
  assert equipped['baseType'] in ar['weaponBaseTypeList'], 'incompatible weapon class'
  for k in ('stigmata_unique_id_1','stigmata_unique_id_2','stigmata_unique_id_3'):
   # Characters unlocked through the ordinary synthesis route omit empty slots.
   slot = a.get(k, 0)
   assert not slot or slot in stigmas
  dress_list=a.get('dress_list',[])
  dress_id=a.get('dress_id',0)
  for dress in set(dress_list):
   dr=record('DressData','dressID',dress,['dressID','avatarIDList','dressResource']); assert a['id'] in dr['avatarIDList']
  assert dress_id==0 or dress_id in dress_list
 assert all(x in avatars for team in d['teams'] for x in team['avatar_ids'])
 assert all(x==0 or x in avatars for x in d['player_card']['avatar_ids'])
 materials=set()
 for material in d['materials']:
  material_id=material['id']
  assert material_id not in materials, f'duplicate material {material_id}'
  row=record('MaterialData','ID',material_id,['ID','ItemType','quantityLimit'])
  assert 0<=material['num']<=row['quantityLimit'], f'invalid quantity for material {material_id}'
  materials.add(material_id)
 guide_ids={name: {row[fields[0]] for row in tables[name]['rows']} for name,fields in guide_fields.items()}
 finished_guides=d['finished_guides']
 assert len(set(finished_guides))==len(finished_guides), 'duplicate guide ID'
 for guide in finished_guides:
  matches=[name for name,ids in guide_ids.items() if guide in ids]
  assert type(guide) is int and guide>0 and matches, f'unknown guide ID {guide}'
  for name in matches:
   fields=guide_fields[name]; record(name,fields[0],guide,fields)
 done={x['id']:x for x in d['stages']}; assert len(done)==len(d['stages'])
 chapter=record('ChapterData','chapterId',1,['chapterId','chapterMaxLevelID']); assert set(done)==set(range(10101,chapter['chapterMaxLevelID']+1))
 for sid,s in done.items():
  row=record('StageData_Main','levelId',sid,['levelId','chapterId','difficulty','maxProgress','preLevelID','unlockPlayerLevel','unlockStarNum'])
  assert row['chapterId']==1 and row['difficulty']==1 and row['unlockPlayerLevel']<=m['level'] and row['unlockStarNum']==0
  assert s['progress']==row['maxProgress'] and all(p==0 or p in done for p in row['preLevelID'])
 result={'status':'CN catalog and local references verified; JP equivalence and runtime acceptance OPEN','source':{'file':str(source),'sha256':hashlib.sha256(source.read_bytes()).hexdigest()},'save':{'file':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()},'records':{n:{'path_id':tables[n]['path_id'],'row_count':len(tables[n]['rows']),'matches':v} for n,v in used.items()},'limits':['Ownership is curated, not recovered from retail.','Stage progress semantics and entrance availability in JP remain unverified.','Team stage_type 1 and currencies are local policy.']}
 output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
 print('Validated CN tables, owned IDs and chapter predecessor closure:',len(done),'stages')
if __name__=='__main__':
 p=argparse.ArgumentParser(); p.add_argument('--save',type=Path,required=True); p.add_argument('--output',type=Path,required=True); p.add_argument('--reference',type=Path,default=REF); a=p.parse_args(); validate(a.save,a.output,a.reference)

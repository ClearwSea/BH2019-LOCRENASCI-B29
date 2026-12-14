"""Extract economy evidence from a decrypted CN 2.9 CAB (JP equivalence OPEN)."""
import argparse, hashlib, json, sys
import dev_paths29
from pathlib import Path

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--reference', type=Path, default=dev_paths29.REFERENCE)
p.add_argument('--output', type=Path, default=Path(__file__).resolve().parent/'fixtures'/'economy_catalog.json')
a=p.parse_args(); sys.path.insert(0,str(a.reference/'packages'))
import UnityPy
source=a.reference/'v29-excel.cab'; data={}
names={'GachaEntranceManage','ShopGoodsData','MaterialData','TextMap','AvatarData','WeaponData'}
for obj in UnityPy.load(str(source)).objects:
    if obj.type.name!='MonoBehaviour' or obj.peek_name() not in names: continue
    n=obj.peek_name(); rows=obj.read_typetree()['itemList']
    if n=='AvatarData': rows=[{k:r[k] for k in ('avatarID','avatarCardID','avatarFragmentID','initialWeapon','unlockStar','weaponBaseTypeList')} for r in rows if r['avatarID']==102]
    if n=='WeaponData': rows=[{k:r[k] for k in ('ID','baseType','maxLv')} for r in rows if r['ID']==20001]
    if n=='ShopGoodsData': rows=[r for r in rows if 1<=r['ID']<=24 or r['ID'] in (35311,35312)]
    if n=='GachaEntranceManage': rows=[r for r in rows if r['GachaTypeID'] in (1,2,5)]
    if n=='TextMap': rows=[r for r in rows if r['ID'] in ('Title_Newbie_Faq1005','Textmap_Gacha1Desc_1','Textmap_Gacha1Desc_2','Textmap_Gacha1Desc_5')]
    data[n]=rows
if set(data)!=names: raise ValueError('missing table')
ids={1101,1102,1001,1002,3001}; ids.update(r['ItemID'] for r in data['ShopGoodsData'])
data['MaterialData']=[{'ID':r['ID'],'quantityLimit':r['quantityLimit']} for r in data['MaterialData'] if r['ID'] in ids]
if ids!={r['ID'] for r in data['MaterialData']}: raise ValueError('missing material')
if len(data['ShopGoodsData'])!=26 or len(data['AvatarData'])!=1 or len(data['WeaponData'])!=1: raise ValueError('missing rows')
avatar=data['AvatarData'][0]; weapon=data['WeaponData'][0]
if avatar['avatarCardID']!=60102 or avatar['initialWeapon']!=weapon['ID'] or weapon['baseType'] not in avatar['weaponBaseTypeList']: raise ValueError('avatar equipment mismatch')
result={'source':{'file':str(source),'sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'scope':'CN 2.9 tables; local assortment and pool probabilities, JP equivalence OPEN'},'records':data,'local_pool':[{'kind':'material','id':1001},{'kind':'material','id':1002},{'kind':'material','id':3001},{'kind':'weapon','id':20001},{'kind':'avatar_card','id':60102}],'local_friend_cost':200}
a.output.parent.mkdir(parents=True,exist_ok=True)
a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')

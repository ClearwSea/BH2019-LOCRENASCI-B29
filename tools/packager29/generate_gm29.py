"""Generate GM fixture from the CN 2.9 CAB; run with packager29 on PYTHONPATH."""
import argparse,hashlib,json,sys
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--cab',type=Path,required=True);p.add_argument('--unitypy-path',type=Path,required=True);p.add_argument('--packager-path',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
sys.path[:0]=[str(a.unitypy_path),str(a.packager_path)]
from table29 import read_tables
from artwork29 import asset_key
rows=read_tables(a.cab,{'ExBossMonsterData','TextMap','ShopGoodsData','WeaponData','StigmataData'})
indexed={r['BossId']:r for r in rows['ExBossMonsterData']}
if len(indexed)!=len(rows['ExBossMonsterData']):raise ValueError('duplicate boss id')
roots=(201,501,601,701,1001,3001,4001,8001,9001,10001,11001,12001,13001,14001,15001,16001)
bosses=[]
for root in roots:
 item=indexed[root];chains=[]
 for start in (root,root+5,root+10):
  chain=[]; cur=start
  while cur:
   if cur in chain or cur not in indexed:raise ValueError('invalid boss chain')
   chain.append(cur);nxt=indexed[cur]['BossNextId'];cur=0 if nxt==cur else nxt
  chains.append(chain)
 path=item['ImagePath']; bosses.append({'id':root,'name':rows['TextMap'][item['BossName']],'image_path':path,'art':'prototype-assets/'+asset_key(path)+'.png','chains':chains})
gear={r['ID'] for t in ('WeaponData','StigmataData') for r in rows[t]}
goods=[r for r in rows['ShopGoodsData'] if r['ItemID'] in gear]
a.output.mkdir(parents=True,exist_ok=True)
boss_catalog = {'source': 'CN 2.9 ExBossMonsterData, TextMap; 2.4 rotation root policy', 'bosses': bosses}
shop_catalog = {'source': 'CN 2.9 ExBoss CAB ShopGoodsData; only WeaponData/StigmataData item references', 'goods': goods}
(a.output/'gm_boss29.json').write_text(json.dumps(boss_catalog, ensure_ascii=False, indent=2)+'\n', encoding='utf8')
(a.output/'gm_shop_goods29.json').write_text(json.dumps(shop_catalog, ensure_ascii=False, separators=(',', ':'))+'\n', encoding='utf8')
print('CAB SHA256',hashlib.sha256(a.cab.read_bytes()).hexdigest(),'bosses',len(bosses),'gear goods',len(goods))

import json,os,shutil,socket,sys,tempfile,threading,unittest
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import game29,frame29
from modules29 import gm_shop29, local_modes, presets_gm, shop29
WORK=Path(__file__).resolve().parents[2] / 'build/bh3-2019-build/p10b3'
WORK.mkdir(parents=True, exist_ok=True)
ASSETS=Path(os.environ.get('BH29_GM_ASSETS', WORK/'ui-assets'))
TMP=Path(os.environ.get('BH29_GM_TMP', WORK/'verification/test-scratch'));TMP.mkdir(parents=True,exist_ok=True)
CAPTURE=Path(os.environ.get('BH3_P1_LOGIN_CAPTURE', str(Path(__file__).resolve().parents[2] / 'build/bh3-2019-dyn-check/r2a3/route2/login/sample.bin')))

def recv(sock):
 b=b''
 while len(b)<40:
  chunk=sock.recv(40-len(b))
  if not chunk: raise EOFError()
  b+=chunk
 h=dict(zip(frame29.FIELDS,frame29.HEADER.unpack(b))); n=h['body_length']+4
 while n:
  x=sock.recv(n)
  if not x: raise EOFError()
  b+=x;n-=len(x)
 return next(frame29.parse(b))

def read_shelves(sock):
 sock.sendall(frame29.pack(201,b'')); response=recv(sock)
 if response['header']['cmd']!=202: raise AssertionError(response)
 shelves=[game29.decode(x) for x in game29.decode(bytes.fromhex(response['body_hex']))[2]]
 return {row[1][0]:[game29.decode(x)[1][0] for x in row[5]] for row in shelves}

class GMTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory(dir=TMP); self.root=Path(self.temp.name); self.path=self.root/'save.json';shutil.copyfile(ROOT/'fixtures/save_v29.json',self.path)
  with patch.dict(os.environ,{'BH3_GM_TOKEN':'test-token'}): self.http,self.tcp,self.gm=game29.start(self.root/'logs',self.path,0,0,0)
  self.gm.context.gm_assets=tuple(json.loads((ASSETS/n).read_text(encoding='utf8')) for n in ('prototype-data.json','story-data.json'))
  self.gm.context.catalog['gm_prototype']=self.gm.context.gm_assets[0]
  self.threads=[threading.Thread(target=s.serve_forever,kwargs={'poll_interval':.02}) for s in (self.http,self.tcp,self.gm)]
  for t in self.threads:t.start()
 def tearDown(self):
  for s in (self.http,self.tcp,self.gm):s.shutdown();s.server_close()
  for t in self.threads:t.join()
  self.temp.cleanup()
 def req(self,obj,token='test-token'):
  headers={'Content-Type':'application/json'}
  if token is not None:headers['Authorization']='Bearer '+token
  q=Request('http://127.0.0.1:%d/gm/command'%self.gm.server_port,data=json.dumps(obj).encode(),headers=headers)
  with urlopen(q,timeout=10) as r:return json.load(r)
 def test_auth_transaction_and_tcp(self):
  before=self.path.read_bytes()
  for token in (None,'wrong'):
   with self.assertRaises(HTTPError) as e:self.req({'action':'resources','field':'hcoin','value':12},token)
   self.assertEqual(e.exception.code,404)
  self.assertEqual(before,self.path.read_bytes())
  result=self.req({'action':'resources','field':'hcoin','value':12345})
  self.assertEqual(Path(result['backup']).read_bytes(),before)
  self.assertEqual(result['resources']['hcoin'],12345)
  with socket.create_connection(self.tcp.server_address,timeout=5) as c:
   c.settimeout(5);c.sendall(CAPTURE.read_bytes()[:388]);self.assertEqual(recv(c)['header']['cmd'],5)
   c.sendall(frame29.pack(6,b''));self.assertEqual(recv(c)['header']['cmd'],7)
   c.sendall(frame29.pack(10,b''));r=recv(c);self.assertEqual(r['header']['cmd'],11)
   d=game29.decode(bytes.fromhex(r['body_hex']));self.assertEqual(d[5],[12345])
 def test_abyss_interaction_modes(self):
  self.req({'action':'captain','values':{'level':80}})
  info=self.req({'action':'state'})['gameplay']
  self.assertEqual(info['endless']['interaction_mode'],'standard')
  def change(mode):
   return self.req({'action':'gameplay','option':'endless_interaction','value':mode,
                    'effective_begin':info['effective_begin']})
  for mode in ('light','peace','standard'):
   self.assertEqual(change(mode)['gameplay']['endless']['interaction_mode'],mode)
   self.assertEqual(json.loads(self.path.read_bytes())['endless_runtime']['interaction_mode'],mode)
  before=self.path.read_bytes()
  with self.assertRaises(HTTPError):change('invalid')
  self.assertEqual(before,self.path.read_bytes())

 def test_boss_placeholder_and_invalid(self):
  self.req({'action':'captain','values':{'level':80}})
  before=self.path.read_bytes(); state=self.req({'action':'state'}); self.assertEqual(len(state['gameplay']['bosses']),16)
  with self.assertRaises(HTTPError):self.req({'action':'gameplay','option':'temperature','value':0,'effective_begin':state['gameplay']['effective_begin']})
  self.assertEqual(before,self.path.read_bytes())
  ids=[16001,15001,11001]
  r=self.req({'action':'gameplay','option':'bosses','value':ids,'effective_begin':state['gameplay']['effective_begin']})
  self.assertEqual(r['gameplay']['next_bosses'],ids)
  self.assertEqual(Path(r['backup']).read_bytes(),before)
  from datetime import datetime
  now=datetime.fromtimestamp(state['gameplay']['effective_begin']+60,local_modes.ZONE)
  rows=local_modes.exboss(json.loads(self.path.read_text(encoding='utf8')),now)[1]['boss_info']['boss_id_list']
  self.assertEqual([x['boss_id'] for x in rows],ids)
  save=self.gm.context.save
  with save.lock:
   saved=save.reload(); prior_schedule,prior_info=local_modes.exboss(saved)
   saved['local_snapshots']={'ex_boss_schedule':prior_schedule,'ex_boss_info':prior_info}
   save.commit()
  saved_snapshot=self.path.read_bytes()
  with patch.object(local_modes,'_now',return_value=now):
   with socket.create_connection(self.tcp.server_address,timeout=5) as c:
    c.settimeout(5);c.sendall(CAPTURE.read_bytes()[:388]);self.assertEqual(recv(c)['header']['cmd'],5)
    c.sendall(frame29.pack(6,b''));self.assertEqual(recv(c)['header']['cmd'],7)
    c.sendall(frame29.pack(610,b''));response=recv(c);self.assertEqual(response['header']['cmd'],611)
    outer=game29.decode(bytes.fromhex(response['body_hex']));self.assertEqual(outer[1],[0])
    info=game29.decode(outer[2][0]);self.assertEqual([game29.decode(row)[1][0] for row in info[4]],ids)
  self.assertEqual(self.path.read_bytes(),saved_snapshot)

 def test_legacy_grant_transaction(self):
  before=self.path.read_bytes();q=Request('http://127.0.0.1:%d/gm/grant'%self.gm.server_port,data=json.dumps({'resources':{'hcoin':7}}).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer test-token'})
  with urlopen(q,timeout=10) as r: self.assertEqual(json.load(r)['main']['hcoin'],7)
  backups=list((self.path.parent/'backups').glob('*.bak'));self.assertEqual(len(backups),1);self.assertEqual(backups[0].read_bytes(),before)
 def test_supply_read_only_counters(self):
  before=self.path.read_bytes();result=self.req({'action':'supply_state'})
  self.assertEqual(result['supply']['5']['key'],'E29');self.assertEqual(result['supply']['3']['key'],'P29')
  self.assertEqual(self.path.read_bytes(),before)
  with self.assertRaises(HTTPError):self.req({'action':'supply_switch','channel':5,'target':'E01','expected':'E29'})
  self.assertEqual(self.path.read_bytes(),before)
 def test_switch_and_reenter(self):
  from modules29 import shop_supply
  d=json.loads(self.path.read_text('utf8'))
  d['main'].update(level=80,hcoin=1200)
  d.update(gacha_random=18,gacha_pity={'5':99,'7':41},gacha_ten_pity={'3':2,'12':7})
  self.path.write_text(json.dumps(d),'utf8')
  def switch(ch,target,revision,mode='single'):
   return self.req(dict(action='supply_switch',channel=ch,target=target,revision=revision,mode=mode))
  def keys(r):return {k:v['key'] for k,v in r['supply'].items()}
  r=switch(5,'E27',0,'version')
  self.assertEqual(keys(r),{'3':'P27','7':'P27','5':'E27','12':'P27b'})
  self.assertEqual(r['supply']['7']['pity']['up'],41)
  before=self.path.read_bytes()
  with self.assertRaises(HTTPError):switch(3,'P10',0)
  with self.assertRaises(HTTPError):switch(3,'E10',1)
  with self.assertRaises(HTTPError):switch(7,'P29',1,'version')
  save=self.gm.context.save
  def draw(nonce):
   return shop_supply.draw(save,game29.field(1,5)+game29.field(2,1)+game29.field(3,1)+game29.field(4,nonce),game29.CODEC,None)
  self.assertNotEqual(draw(18)[2],0)
  self.assertEqual(self.path.read_bytes(),before)
  view=game29.decode(shop_supply.gacha(save,game29.field(1,1)+game29.field(2,100),game29.CODEC,None)[1])
  self.assertEqual(game29.decode(view[6][0])[16],[412])
  response=draw(view[8][0])
  self.assertEqual(response[2],0)
  self.assertEqual(game29.decode(game29.decode(response[1])[2][0])[1],[60412])
  self.assertEqual(keys(switch(5,'E26s',1,'linked')),{'3':'P27','7':'P26s','5':'E26s','12':'P27b'})
  switch(12,'P27',2)
  switch(5,'E10',3)
  r=switch(7,'P25',4)
  self.assertEqual(keys(r),{'3':'P27','7':'P25','5':'E10','12':'P27'})
  self.assertEqual([r['supply'][ch]['pity']['ten'] for ch in ['3','12']],[2,7])
  h=self.req(dict(action='supply_history',channel=5,page=0))['supply_history']
  self.assertIn('真红骑士',h['rows'][0]['theme_name'])
  self.assertIn('真红骑士',h['rows'][0]['name'])
  self.assertEqual(save.reload()['main']['hcoin'],920)

 def test_shared_lock_and_commit_failure(self):
  from modules29.gm_api29 import command
  started=threading.Event();done=threading.Event();errors=[]
  def worker():
   started.set()
   try:command(self.gm.context,{'action':'resources','field':'hcoin','value':17})
   except Exception as error:errors.append(error)
   finally:done.set()
  with self.gm.context.save.lock:
   t=threading.Thread(target=worker);t.start();self.assertTrue(started.wait(2));self.assertFalse(done.wait(.1))
  t.join(3);self.assertTrue(done.is_set());self.assertFalse(errors)
  before=self.path.read_bytes()
  with patch.object(self.gm.context.save,'commit',side_effect=OSError('injected commit failure')):
   with self.assertRaises(OSError):command(self.gm.context,{'action':'resources','field':'hcoin','value':18})
  self.assertEqual(self.path.read_bytes(),before);self.assertEqual(self.gm.context.save.data['main']['hcoin'],17)
  self.assertTrue(any(p.read_bytes()==before for p in (self.path.parent/'backups').glob('*.bak')))
 def test_captain_op_injection_rejected(self):
  before=self.path.read_bytes()
  with self.assertRaises(HTTPError):self.req({'action':'captain','values':{'op':'material','id':1101,'num':5}})
  self.assertEqual(self.path.read_bytes(),before)
 def test_shop_roundtrip_tcp(self):
  save=self.gm.context.save
  with save.lock:
   state=save.reload()
   state.setdefault('shop_runtime',{})['offsets']={'3':32,'4':32}
   save.commit()
  initial=self.req({'action':'state'}); slot=next(s for s in initial['shop']['slots'] if s['group']=='拳套')
  self.assertEqual([s['group'] for s in initial['shop']['slots'] if s['shop']==3],list(gm_shop29.WEAPON_GROUPS))
  choices=initial['shop']['choices']['拳套']; key=slot['key']; expected=initial['slots'][key]
  target=next(g for g in choices if g!=expected)
  before=self.path.read_bytes(); result=self.req({'action':'replace','slot':key,'target':target,'expected':expected})
  self.assertEqual(Path(result['backup']).read_bytes(),before);self.assertEqual(result['slots'][key],target)
  self.assertEqual(json.loads(self.path.read_bytes())['shop_runtime']['offsets'],{'4':32})
  with socket.create_connection(self.tcp.server_address,timeout=5) as c:
   c.settimeout(5);c.sendall(CAPTURE.read_bytes()[:388]);self.assertEqual(recv(c)['header']['cmd'],5)
   c.sendall(frame29.pack(6,b''));self.assertEqual(recv(c)['header']['cmd'],7)
   shelves=read_shelves(c)
   self.assertIn(int(target),shelves[3][:7])
   self.assertNotIn(int(target),shelves[1])
 def test_avatar_preset_and_mail(self):
  rank=next(a['unlockStar'] for a in self.gm.context.catalog['growth']['records']['AvatarData'] if a['avatarID']==102)
  before=self.path.read_bytes();r=self.req({'action':'avatar','avatar_id':102,'star':rank})
  self.assertEqual(Path(r['backup']).read_bytes(),before)
  saved=json.loads(self.path.read_text(encoding='utf8'));self.assertTrue(next(a for a in saved['avatars'] if a['id']==102)['star'])
  with socket.create_connection(self.tcp.server_address,timeout=5) as c:
   c.settimeout(5);c.sendall(CAPTURE.read_bytes()[:388]);self.assertEqual(recv(c)['header']['cmd'],5)
   c.sendall(frame29.pack(6,b''));self.assertEqual(recv(c)['header']['cmd'],7)
   c.sendall(frame29.pack(24,game29.field(1,102)));response=recv(c);self.assertEqual(response['header']['cmd'],25)
   avatar=game29.decode(game29.decode(bytes.fromhex(response['body_hex']))[2][0]);self.assertEqual(avatar[1],[102]);self.assertEqual(avatar[2],[rank])

  before=self.path.read_bytes();r=self.req({'action':'mail','mail':{'title':'Test','content':'Hello','sender':'GM','reward':{}}})
  self.assertEqual(Path(r['backup']).read_bytes(),before);self.assertEqual(json.loads(self.path.read_text(encoding='utf8'))['mail_list'][-1]['title'],'Test')
  with socket.create_connection(self.tcp.server_address,timeout=5) as c:
   c.settimeout(5);c.sendall(CAPTURE.read_bytes()[:388]);self.assertEqual(recv(c)['header']['cmd'],5)
   c.sendall(frame29.pack(6,b''));self.assertEqual(recv(c)['header']['cmd'],7)
   c.sendall(frame29.pack(84,b''));response=recv(c);self.assertEqual(response['header']['cmd'],85)
   mail=[game29.decode(x) for x in game29.decode(bytes.fromhex(response['body_hex']))[2]]
   self.assertTrue(any(x.get(3)==[b'Test'] and x.get(4)==[b'Hello'] for x in mail))

  before=self.path.read_bytes();r=self.req({'action':'preset','kind':'full'})
  self.assertEqual(Path(r['backup']).read_bytes(),before);full=json.loads(self.path.read_text(encoding='utf8'));self.assertEqual(full['main']['level'],80)
  from save29 import GUIDE_IDS
  self.assertEqual(set(full['finished_guides']),set(GUIDE_IDS))
  before=self.path.read_bytes();old=json.loads(before);r=self.req({'action':'preset','kind':'reset'})
  self.assertEqual(Path(r['backup']).read_bytes(),before)
  starter=json.loads(self.path.read_text(encoding='utf8')); self.assertEqual(starter['main']['level'],1)
  self.assertEqual(starter['finished_guides'],[]); self.assertEqual((starter['uid'],starter['token']),(old['uid'],old['token']))
 def test_legacy_reset_matches_first_login(self):
  before=self.path.read_bytes();q=Request('http://127.0.0.1:%d/gm/preset/reset'%self.gm.server_port,data=b'{}',headers={'Content-Type':'application/json','Authorization':'Bearer test-token'})
  with urlopen(q,timeout=10) as r: reset=json.load(r)
  template=json.loads((ROOT/'fixtures/save_v29.json').read_text(encoding='utf8'));template['uid']=reset['uid'];template['token']=reset['token']
  template['main'].update(auto_equipment_limit=500,equipment_size_limit=500,level=1,stamina=80,friends_point=0)
  template.update(finished_guides=[],client_reports=[])
  self.assertEqual(reset,template);self.assertEqual(reset['main']['level'],1)
  self.assertEqual(next((self.path.parent/'backups').glob('*.bak')).read_bytes(),before)

 def test_shop_all_weapon_classes_and_purchase(self):
  selected=[]
  for group in gm_shop29.WEAPON_GROUPS:
   initial=self.req({'action':'state'});opts=initial['shop']['choices'][group];old=initial['slots'][group]
   target=next(x for x in opts if x!=old)
   initial=self.req({'action':'replace','slot':group,'target':target,'expected':old});selected.append(int(target))
  initial=self.req({'action':'state'})
  target=next(gid for gid,choice in initial['shop']['choices']['双枪'].items() if choice['items']==[20016])
  old=initial['slots']['双枪'];self.req({'action':'replace','slot':'双枪','target':target,'expected':old});selected[0]=int(target)
  self.req({'action':'resources','field':'hcoin','value':10000})
  self.req({'action':'resources','field':'scoin','value':1000000})
  with socket.create_connection(self.tcp.server_address,timeout=5) as c:
   c.settimeout(5);c.sendall(CAPTURE.read_bytes()[:388]);self.assertEqual(recv(c)['header']['cmd'],5)
   c.sendall(frame29.pack(6,b''));self.assertEqual(recv(c)['header']['cmd'],7)
   shelves=read_shelves(c)
   self.assertEqual(shelves[3][:7],selected)
   self.assertTrue(set(selected).isdisjoint(shelves[1]))
   c.sendall(frame29.pack(203,game29.field(1,3)+game29.field(2,int(target))))
   packets=[recv(c) for _ in range(4)];self.assertEqual([p['header']['cmd'] for p in packets],[11,25,27,204])
   self.assertEqual(game29.decode(bytes.fromhex(packets[-1]['body_hex']))[1],[0])
  self.assertTrue(any(w['id']==20016 for w in json.loads(self.path.read_text(encoding='utf8'))['weapons']))

 def test_stigmata_set_and_exchange_are_independent(self):
  initial=self.req({'action':'state'})
  exchange=[s for s in initial['shop']['slots'] if s['group']==gm_shop29.EXCHANGE]
  self.assertEqual(len(exchange),2)
  set_group=gm_shop29.STIGMATA_SET
  set_target,pieces=next((gid,choice['items']) for gid,choice in initial['shop']['choices'][set_group].items()
                         if gid!=initial['slots'][set_group])
  expected=initial['slots'][set_group]
  result=self.req({'action':'replace','slot':set_group,'target':set_target,'expected':expected})
  rows=[presets_gm.ROWS['StigmataData'][item] for item in pieces]
  self.assertEqual([row['baseType'] for row in rows],[1,2,3])
  self.assertEqual(len({row['setID'] for row in rows}),1)
  with self.assertRaises(HTTPError):
   self.req({'action':'replace','slot':set_group,'target':set_target,'expected':expected})
  key,other=[slot['key'] for slot in exchange]
  old,occupied=result['slots'][key],result['slots'][other]
  with self.assertRaises(HTTPError):
   self.req({'action':'replace','slot':key,'target':occupied,'expected':old})
  target=next(gid for gid in result['shop']['choices'][gm_shop29.EXCHANGE] if gid not in (old,occupied))
  result=self.req({'action':'replace','slot':key,'target':target,'expected':old})
  saved=json.loads(self.path.read_text(encoding='utf8'))
  self.assertEqual(saved['gm_shop_selection'],{set_group:set_target,key:target})
  self.assertEqual(self.req({'action':'state'})['slots'],result['slots'])
  with socket.create_connection(self.tcp.server_address,timeout=5) as c:
   c.settimeout(5);c.sendall(CAPTURE.read_bytes()[:388]);self.assertEqual(recv(c)['header']['cmd'],5)
   c.sendall(frame29.pack(6,b''));self.assertEqual(recv(c)['header']['cmd'],7)
   shelves=read_shelves(c)
  self.assertEqual([shop29.GOODS[gid]['item_id'] for gid in shelves[4][:3]],pieces)
  self.assertEqual(shelves[6],[int(target),int(occupied)])
  self.assertEqual(len(shelves[4]),len(set(shelves[4])))

 def test_all_sold_equipment_is_selectable_and_legacy_choices_load(self):
  initial=self.req({'action':'state'})
  for sid,kind in ((3,'weapon'),(4,'stigmata'),(6,None)):
   item_ids={row['item_id'] for row in shop29.GOODS.values()
             if row['kind']==kind or kind is None and row['kind'] in ('weapon','stigmata')}
   groups=[slot['group'] for slot in initial['shop']['slots'] if slot['shop']==sid]
   selection={item for group in groups for option in initial['shop']['choices'][group].values()
              for item in option['items']}
   self.assertEqual(item_ids,selection)
  selected=gm_shop29.selected({'gm_shop_selection':{'双枪':'70','散件圣痕':'87'}},None)
  self.assertEqual(shop29.GOODS[int(selected['双枪'])]['item_id'],20016)
  self.assertIn(int(selected['散件圣痕']),shop29.GOODS)
  self.assertEqual(len(gm_shop29.shelf_goods({},None,6)),2)

 def test_grant_material(self):
  before=self.path.read_bytes();r=self.req({'action':'grant','item':1101,'quantity':2,'maxed':False})
  self.assertEqual(Path(r['backup']).read_bytes(),before)
  self.assertEqual(next(x['num'] for x in json.loads(self.path.read_text(encoding='utf8'))['materials'] if x['id']==1101),2)
  with socket.create_connection(self.tcp.server_address,timeout=5) as c:
   c.settimeout(5);c.sendall(CAPTURE.read_bytes()[:388]);self.assertEqual(recv(c)['header']['cmd'],5)
   c.sendall(frame29.pack(6,b''));self.assertEqual(recv(c)['header']['cmd'],7)
   c.sendall(frame29.pack(26,game29.field(3,1101)));response=recv(c);self.assertEqual(response['header']['cmd'],27)
   material=game29.decode(game29.decode(bytes.fromhex(response['body_hex']))[4][0]);self.assertEqual((material[1],material[2]),([1101],[2]))

if __name__=='__main__':unittest.main(verbosity=2)

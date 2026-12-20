"""Local daily services. CN 2.9 tables; JP region and reset schedule remain OPEN."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json, time
from pathlib import Path
from modules29 import presets_gm
from modules29.bulletin import bulletin

DATA=json.loads((Path(__file__).resolve().parents[1]/'fixtures/daily_catalog.json').read_text(encoding='utf8'))
# Verified JP 2.9 action rows. Keep the existing duty and sign-in reward tables.
ACTION_DATA = json.loads((Path(__file__).resolve().parents[1]/'fixtures/daily_actions44.json').read_bytes())
MISSIONS = {r['id']: r for r in ACTION_DATA['missions']}
REWARDS = {r['RewardID']: r for r in DATA['rewards'] + ACTION_DATA['rewards']}
SIGNIN={(r['Month'],r['day']):r['rewardItemID'] for r in DATA['signin']}
DUTY={(kind,r['dutyId']):r for kind,key in ((1,'daily'),(2,'weekly')) for r in DATA[key]}
ACTIONS = {14:84, 18:85, 31:15, 35:12, 50:13, 58:14, 175:53, 181:52, 203:83}

def business_date(now=None):
    return (datetime.fromtimestamp(time.time() if now is None else now, timezone(timedelta(hours=8)))-timedelta(hours=4)).date()

def roll_goodfeel(state, now=None):
    day = business_date(now).isoformat()
    previous = state.get('goodfeel_day') or state.get('daily_runtime', {}).get('day')
    if previous and previous < day:
        for avatar in state.get('avatars', ()):
            if avatar.get('today_has_add_goodfeel'):
                avatar['today_has_add_goodfeel'] = 0
    state['goodfeel_day'] = max(previous or day, day)


def runtime(state, now=None):
    if now is None:
        now = time.time()
    roll_goodfeel(state, now)
    day=business_date(now)
    rt=state.setdefault('daily_runtime',{})
    # Freeze at the last observed business date until wall time catches up.
    # Never reopen prior claim windows or disconnect a client during a read.
    if rt.get('day', '') > day.isoformat():
        day = datetime.fromisoformat(rt['day']).date()
    week=day-timedelta(days=day.weekday())
    if rt.get('week') != week.isoformat(): rt.update(week=week.isoformat(),weekly_points=0,weekly_claims=[])
    if rt.get('day') != day.isoformat(): rt.update(day=day.isoformat(),progress={},claims=[],daily_points=0,daily_claims=[])
    rt.setdefault('progress', {})
    for k in ('claims', 'daily_claims', 'weekly_claims'):
        rt.setdefault(k, [])
    for k in ('daily_points', 'weekly_points'):
        rt.setdefault(k, 0)
    # A snapshot may be read on a copy. Progress and its receipt always
    # travel together, including when the first committed action is a claim.
    for job in state.get('island', {}).get('ventures', ()):
        end = job.get('end_time', 0)
        if (0 < end <= now and not job.get('duty_done')
                and (job.get('avatar_ids') or job.get('avatar_id'))):
            if business_date(end) == day:
                _advance(rt, 17, job.get('charged', 0))
                _advance(rt, ACTIONS[175], 1)
            job['duty_done'] = True
    return rt

def record_action(state, cmd, count=1):
    return record_way(state, ACTIONS.get(cmd), count)


def record_way(state, way, count=1):
    return _advance(runtime(state), way, count)


def _advance(rt, way, count):
    if way is None or type(count) is not int or count <= 0:
        return False
    changed=False
    for mid,row in MISSIONS.items():
        if row['finishWay'] != way: continue
        key=str(mid); old=rt['progress'].get(key,0); new=min(row['totalProgress'],old+count)
        if new!=old: rt['progress'][key]=new; changed=True
    return changed

def record_victory(state, active, row, stamina, main_story):
    # Called only on a new successful settlement, before the save commits.
    record_way(state, 17, stamina)
    if active.get('assistant_uid'):
        record_way(state, 16)
        if main_story:
            from modules29 import story_missions
            story_missions.record_event(state, 331)
    if main_story and row['difficulty'] in (2, 3):
        record_way(state, row['difficulty'] + 1)
    if row.get('isWeekday'):
        from modules29 import story_missions
        record_way(state, 22)
        from modules29 import weekday_activity
        activity = weekday_activity.activity_config(row["activityId"]) or {}
        if row["type"] == 2:
            record_way(state, 20)
            story_missions.record_event(state, 20)
        elif activity.get("seriesId") == 1601:
            record_way(state, 21)
            story_missions.record_event(state, 21)


def snapshot_fields(state,c):
    now = time.time()
    rt=runtime(state, now); result=c.field(3,rt['daily_points'])+c.field(5,rt['weekly_points'])
    day = datetime.fromisoformat(rt['day']).date()
    start = int(datetime(day.year, day.month, day.day, 4,
                         tzinfo=timezone(timedelta(hours=8))).timestamp())
    for i in rt['daily_claims']: result+=c.field(4,i)
    for i in rt['weekly_claims']: result+=c.field(6,i)
    for mid,row in MISSIONS.items():
        progress=rt['progress'].get(str(mid),0); status=5 if mid in rt['claims'] else (3 if progress>=row['totalProgress'] else 2)
        mission = c.field(1,mid)+c.field(2,status)+c.field(3,progress)
        result += c.field(2, mission + c.field(4,start) + c.field(5,start+86400))
    return result

def reward_spec(row):
    spec={k:row[col] for k,col in [('exp','RewardExp'),('scoin','RewardSCoin'),('hcoin','RewardHCoin'),('stamina','RewardStamina'),('friends_point','RewardFriendPoint')] if row[col]}
    if row['RewardSkillPoint']: raise ValueError('unsupported skill reward')
    items=[]
    from modules29.shop_supply import FRAGMENTS, AVATARS
    for i in range(1,6):
        ident=row[f'RewardItem{i}ID']; count=row[f'RewardItem{i}Num']
        if not ident: continue
        kinds=[kind for kind,table in [('material',presets_gm.ROWS['MaterialData']),('weapon',presets_gm.ROWS['WeaponData']),('stigmata',presets_gm.ROWS['StigmataData']),('avatar_fragment',FRAGMENTS),('avatar_card',AVATARS)] if ident in table]
        if len(kinds)!=1: raise ValueError('unsupported reward item')
        items.append({'kind':kinds[0],'id':ident,'count':count})
    if items: spec['items']=items
    return spec

def claim_mission(save,body,c,catalog,mid):
    fail=lambda:(115,c.field(1,3)+c.field(3,mid),3)
    with save.lock:
        state=deepcopy(save.reload()); rt=runtime(state); row=MISSIONS[mid]
        if mid in rt['claims'] or rt['progress'].get(str(mid),0)<row['totalProgress']: return fail()
        reward=REWARDS[row['rewardId']]
        try: wire=apply_timed_reward(state,reward_spec(reward),catalog,c)
        except ValueError: return fail()
        points=reward['RewardDutyPoint'];rt['daily_points']+=points;rt['weekly_points']+=points;rt['claims'].append(mid)
        presets_gm.replace_state(save,state)
        return 115,c.field(1,0)+c.field(2,wire)+c.field(3,mid),0

def duty_claim(save,body,c,catalog):
    req=c.decode(body); kind=req.get(1,[0])[0]; ident=req.get(2,[0])[0]
    fail=lambda:(289,c.field(1,1)+c.field(2,kind)+c.field(3,ident),1)
    if set(req)!={1,2} or any(len(req[t])!=1 or type(req[t][0]) is not int for t in (1,2)) or (kind,ident) not in DUTY:return fail()
    with save.lock:
        state=deepcopy(save.reload());rt=runtime(state);config=DUTY[kind,ident]; prefix='daily' if kind==1 else 'weekly'
        if ident in rt[prefix+'_claims'] or rt[prefix+'_points']<config['needDuty'] or state['main']['level']<config['unlockLv']:return fail()
        try: wire=apply_timed_reward(state,reward_spec(REWARDS[config['rewardId']]),catalog,c)
        except ValueError:return fail()
        rt[prefix+'_claims'].append(ident);presets_gm.replace_state(save,state)
        return 289,c.field(1,0)+c.field(2,kind)+c.field(3,ident)+c.field(4,wire),0

def _signin_month_days(month):
    return max((d for m, d in SIGNIN if m == month), default=31)

def _merge_reward_specs(specs):
    merged = {}
    items = []
    stackable = {}
    for spec in specs:
        for key in ('exp', 'scoin', 'hcoin', 'stamina', 'friends_point', 'skill_point'):
            val = spec.get(key, 0)
            if val:
                merged[key] = merged.get(key, 0) + val
        for item in spec.get('items', ()):
            if item['kind'] == 'avatar_card':
                items.append(dict(item))
                continue
            k = (item['kind'], item['id'], item.get('level', 1))
            if k in stackable:
                stackable[k]['count'] += item['count']
            else:
                stackable[k] = dict(item)
                items.append(stackable[k])
    if items:
        merged['items'] = items
    return merged


def apply_timed_reward(state, reward, catalog, c):
    """Daily and weekly eligibility expires. Keep overflow outside the resettable counters."""
    from modules29.missions_mail import grant_reward_with_capacity
    wire, pending = grant_reward_with_capacity(state, reward, catalog, c)
    if pending:
        state['mission_pending'] = _merge_reward_specs((state.get('mission_pending', {}), pending))
    return wire


def apply_signin_reward(state, reward, catalog, c):
    """Deliver what fits and add the remainder to the candidate save."""
    from modules29.missions_mail import grant_reward_with_capacity
    wire, pending = grant_reward_with_capacity(state, reward, catalog, c)
    if pending:
        state['signin_pending'] = _merge_reward_specs((state.get('signin_pending', {}), pending))
    return wire


def retry_signin_pending(save, c, catalog):
    from modules29.missions_mail import grant_reward_with_capacity
    with save.lock:
        current = save.reload()
        pending = current.get('signin_pending')
        if not pending:
            return False
        state = deepcopy(current)
        wire, remainder = grant_reward_with_capacity(state, pending, catalog, c)
        if not wire:
            return False
        if remainder:
            state['signin_pending'] = remainder
        else:
            del state['signin_pending']
        presets_gm.replace_state(save, state)
        return True


def signin_status_snapshot(state, c):
    day=business_date(); rt=state.get('signin_runtime',{}); month=day.strftime('%Y-%m')
    total_days=_signin_month_days(day.month)
    signed=rt.get('count',0) if rt.get('month')==month else 0
    target_day=min(day.day,total_days)
    can_sign=int(rt.get('month','')<=month and signed<target_day)
    # The client displays this index verbatim. Catch-up ends on today's slot.
    return 122,c.field(1,0)+c.field(2,can_sign)+c.field(3,target_day)+c.field(4,SIGNIN.get((day.month,target_day),0)),0


def signin_status(save,body,c,catalog):
    if c.decode(body):
        return 122,c.field(1,1)+c.field(2,0),1
    with save.lock:
        retry_signin_pending(save, c, catalog)
        return signin_status_snapshot(save.reload(), c)


def vip_reward_data(save,body,c,catalog):
    if c.decode(body): return 198,c.field(1,1),1
    return 198,c.field(1,0)+c.field(2,0),0

def signin_claim(save,body,c,catalog):
    req=c.decode(body); fail=lambda:(124,c.field(1,1),1)
    if req:return fail()
    with save.lock:
        state=deepcopy(save.reload());day=business_date(); month=day.strftime('%Y-%m');rt=state.setdefault('signin_runtime',{})
        total_days=_signin_month_days(day.month)
        signed=rt.get('count',0) if rt.get('month')==month else 0
        end_day=min(day.day,total_days)
        if rt.get('month','')>month or signed>=end_day:return fail()
        specs=[]
        for d in range(signed+1,end_day+1):
            rid=SIGNIN.get((day.month,d))
            if not rid or rid not in REWARDS:return fail()
            try:specs.append(reward_spec(REWARDS[rid]))
            except ValueError:return fail()
        try:wire=apply_signin_reward(state,_merge_reward_specs(specs),catalog,c)
        except ValueError:return fail()
        rt.update(month=month,count=end_day,last_day=day.isoformat());presets_gm.replace_state(save,state)
        return 124,c.field(1,0)+c.field(2,wire),0

# Explicit simulated local packs, not store products. One credit per pack/account.
PACKS={f'local_hcoin_{n}':n for n in (60,300,980,1980,3280,6480)}
def product_list(save,body,c,catalog):
    import os
    if c.decode(body):return 99,c.field(1,1),1
    out=c.field(1,0)
    if os.environ.get('BH3_ENABLE_LOCAL_RECHARGE')=='1':
        claimed=save.reload().get('local_recharge_orders',{})
        for i,(name,amount) in enumerate(PACKS.items(),1):
            product=c.field(1,name)+c.field(2,f'Local mock {amount}')+c.field(3,1)+c.field(4,amount)+c.field(5,0)+c.field(6,0)+c.field(7,int(name not in claimed))+c.field(14,1)+c.field(16,i)+c.field(20,i)
            out+=c.field(2,product)
    return 99,out,0

def buy_product(save,body,c,catalog):
    import os
    req=c.decode(body); fail=lambda:(906,c.field(1,1),1)
    if os.environ.get('BH3_ENABLE_LOCAL_RECHARGE')!='1' or set(req)-{1,2,3,4} or len(req.get(1,[]))!=1 or not isinstance(req[1][0],bytes):return fail()
    try:name=req[1][0].decode('utf8')
    except UnicodeDecodeError:return fail()
    if name not in PACKS:return fail()
    with save.lock:
        state=deepcopy(save.reload());orders=state.setdefault('local_recharge_orders',{})
        if name in orders:return fail()
        amount=PACKS[name]; balance=state['main'].get('hcoin',0)
        if balance+amount>0xffffffff:return fail()
        state['main']['hcoin']=balance+amount;orders[name]={'amount':amount,'local_order':name}
        presets_gm.replace_state(save,state)
        return 906,c.field(1,0),0

def recharge_notify(body,c):
    req=c.decode(body); name=req[1][0].decode('utf8');amount=PACKS[name]
    return 83,c.field(1,0)+c.field(2,name)+c.field(3,amount)+c.field(4,0)+c.field(5,f'Local mock {amount}')+c.field(7,0)+c.field(8,'local')+c.field(9,name)+c.field(10,1),0

def click_recharge(save,body,c,catalog):
    # 761 is an analytics notification sent before the platform purchase.
    # It cannot establish that a purchase took place.
    req=c.decode(body)
    return (set(req) <= {1,2,3} and all(len(v)==1 and isinstance(v[0],bytes) for v in req.values())
            and 1 in req)

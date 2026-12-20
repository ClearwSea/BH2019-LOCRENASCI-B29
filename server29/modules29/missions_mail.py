"""Table-backed story missions and local mailbox (JP 2.9 static protobuf tags)."""
from modules29.resource_recovery import equipment_limit
from copy import deepcopy
import time
from modules29 import presets_gm
from modules29.shop_supply import FRAGMENTS, AVATARS

def grant_reward(state, reward, catalog, c):
    """Apply the entire reward or leave the supplied state unchanged."""
    return _grant_reward_transaction(state, reward, catalog, c, defer_capacity=False)[0]


def grant_earned(state, reward, catalog, c):
    """Gameplay payouts keep only what fits. Mail and paid exchanges stay atomic."""
    return _grant_reward_transaction(state, reward, catalog, c, defer_capacity="discard")[0]


def grant_reward_with_capacity(state, reward, catalog, c):
    """Return the delivery wire and the amounts that exceed current capacity."""
    return _grant_reward_transaction(state, reward, catalog, c, defer_capacity=True)


def _grant_reward_transaction(state, reward, catalog, c, *, defer_capacity):
    before = deepcopy(state)
    try:
        return _grant_reward(state, reward, catalog, c, defer_capacity=defer_capacity)
    except Exception:
        state.clear()
        state.update(before)
        raise


def _fit_reward(amount, space, defer_capacity, error):
    if amount <= space:
        return amount
    if not defer_capacity:
        raise ValueError(error)
    return max(0, space)


def _grant_reward(state, reward, catalog, c, *, defer_capacity):
    from modules29.story_missions import record_event

    if set(reward) - {'exp','scoin','hcoin','stamina','skill_point','friends_point','items'}: raise ValueError('unknown reward')
    if not isinstance(reward.get('items',[]),list): raise ValueError('invalid items')
    wire = b''
    pending = {}
    for key, tag in (('exp',1),('scoin',2),('hcoin',3),('stamina',4),('skill_point',5),('friends_point',6)):
        amount = reward.get(key, 0)
        # A pending ledger can accumulate more than a single uint32 grant.
        # Only the credited portion goes over the wire, never the entire debt.
        if (type(amount) is not int or amount < 0
                or (amount > 0xffffffff and (defer_capacity is not True or key == 'exp'))):
            raise ValueError('invalid reward')
        if not amount: continue
        main = state['main']
        if key == 'exp':
            from modules29.resource_recovery import PLAYER_LEVELS, grant_captain_exp
            before_level = main['level']
            before_coin = main.get('scoin', 0)
            amount = grant_captain_exp(main, amount, earned=bool(defer_capacity))
            if defer_capacity is True and main['level'] > before_level:
                bonus = sum(PLAYER_LEVELS[lv]['scBonus'] for lv in range(before_level + 1, main['level'] + 1))
                overflow = bonus - (main['scoin'] - before_coin)
                if overflow > 0:
                    pending['scoin'] = overflow
            if before_level < 9 <= main['level']:
                from modules29.onboarding import reconcile
                reconcile(state)
            if not amount:
                continue
        else:
            balance = main.get(key, 0)
            cap = min(main.get('scoin_limit', 100_000_000), 0xffffffff) if key == 'scoin' else 0xffffffff
            delivered = _fit_reward(amount, cap - balance, defer_capacity if key=='scoin' else defer_capacity is True, 'resource limit')
            if delivered < amount:
                pending[key] = pending.get(key, 0) + amount - delivered
            if not delivered:
                continue
            main[key] = balance + delivered
            amount = delivered
        wire += c.field(tag, amount)
    for item in reward.get('items', []):
        if set(item) not in ({'kind','id','count'}, {'kind','id','count','level'}): raise ValueError('invalid item')
        kind, ident, count = item['kind'], item['id'], item['count']
        level = item.get('level', 1)
        if type(ident) is not int or type(count) is not int or count < 1: raise ValueError('invalid item')
        if 'level' in item and kind not in ('weapon','stigmata'): raise ValueError('unexpected item level')
        requested = count
        split = 0
        if kind == 'avatar_card':
            if ident not in AVATARS or count != 1: raise ValueError('unknown avatar card')
            meta = AVATARS[ident]
            avatar = next((x for x in state['avatars'] if x['id']==meta['avatar']), None)
            if avatar and avatar.get('star',0):
                split=meta['recount'].get(str(avatar['star']),0)
                if not split: raise ValueError('invalid avatar card conversion')
                if defer_capacity == "discard":
                    split = min(split, max(0, 9999-avatar.get('fragment', 0)))
                    if not split:
                        continue
                count = _fit_reward(1, int(avatar.get('fragment',0)+split <= 9999), defer_capacity, 'fragment limit')
                if count:
                    avatar['fragment']=avatar.get('fragment',0)+split
            else:
                inventory=state['weapons']+state['stigmata']
                count = _fit_reward(1, equipment_limit(state)-len(inventory),
                                    defer_capacity, 'equipment limit')
                if count:
                    from modules29.onboarding import recruit
                    recruit(state, meta)
        elif kind == 'avatar_fragment':
            if ident not in FRAGMENTS: raise ValueError('unknown fragment')
            aid = FRAGMENTS[ident]['avatar']
            avatar = next((x for x in state['avatars'] if x['id']==aid), None)
            balance = avatar.get('fragment',0) if avatar else 0
            count = _fit_reward(count, 9999 - balance, defer_capacity, 'fragment limit')
            if count:
                if avatar is None: avatar = {'id':aid,'star':0,'fragment':0}; state['avatars'].append(avatar)
                avatar['fragment'] = balance+count
        elif kind == 'dress':
            meta = next((r for r in presets_gm.CATALOG['DressData'] if r['dressID'] == ident), None)
            owners = [a for a in state['avatars'] if a.get('star', 0) and meta and a['id'] in meta['avatarIDList']]
            if count != 1 or not meta or len(owners) != 1: raise ValueError('dress ownership')
            dresses = owners[0].setdefault('dress_list', [])
            if ident not in dresses: dresses.append(ident)
        else:
            table = {'material':'MaterialData','weapon':'WeaponData','stigmata':'StigmataData'}.get(kind)
            if table is None or ident not in presets_gm.ROWS[table]: raise ValueError('unknown item')
            if kind == 'material':
                row = next((x for x in state['materials'] if x['id']==ident), None)
                balance = row['num'] if row else 0
                count = _fit_reward(count, presets_gm.ROWS[table][ident]['quantityLimit'] - balance,
                                    defer_capacity, 'material limit')
                if count:
                    if row: row['num'] = balance+count
                    else: state['materials'].append({'id':ident,'num':count})
            else:
                if type(level) is not int or not 1 <= level <= presets_gm.ROWS[table][ident]['maxLv']:
                    raise ValueError('invalid equipment level')
                inventory=state['weapons']+state['stigmata']
                count = _fit_reward(count, equipment_limit(state)-len(inventory),
                                    defer_capacity, 'equipment limit')
                uid=max((x['unique_id'] for x in inventory),default=0)
                if uid+count > 0xffffffff: raise ValueError('uid limit')
                state['weapons' if kind=='weapon' else 'stigmata'].extend({'id':ident,'unique_id':uid+i,'level':level,'exp':0} for i in range(1,count+1))
        if count < requested:
            pending.setdefault('items', []).append({**item, 'count': requested - count})
        if not count:
            continue
        if split:
            record_event(state, 213, AVATARS[ident]['fragment'], split)
        else:
            record_event(state, 213, ident, count)
        entry=c.field(1,ident)+c.field(2,level)+c.field(3,count)
        if split: entry+=c.field(4,split)
        wire += c.field(7,entry)
    return wire, pending

def mission_data(save, body, c, catalog):
    from modules29 import chronicle_missions, daily, story_missions
    c.decode(body); state=presets_gm.snapshot(save); payload=c.field(1,0)+c.field(7,1)+daily.snapshot_fields(state,c)
    payload += chronicle_missions.snapshot(state, c)
    payload += story_missions.snapshot(state, c)
    return 113,payload,0

def mission_claim(save, body, c, catalog):
    from modules29 import daily
    req=c.decode(body); mid=req.get(1,[0])[0]
    fail=lambda:(115,c.field(1,3)+c.field(3,mid),3)
    if set(req)=={1} and len(req[1])==1 and type(mid) is int and mid in daily.MISSIONS:
        return daily.claim_mission(save,body,c,catalog,mid)
    if set(req)!={1} or len(req[1])!=1 or type(mid) is not int: return fail()
    from modules29 import chronicle_missions, story_missions
    if mid in chronicle_missions.ROWS:
        return chronicle_missions.claim(save, mid, c, catalog)
    if mid in story_missions.ROWS:
        return story_missions.claim(save, mid, c, catalog)
    return fail()

def _mail_key(row,c): return c.field(1,row['id'])+c.field(2,row['type'])


def _mail_index(state, now):
    """Keep duplicate legacy keys local to one receipt, never pay a key twice."""
    from modules29 import story_missions
    groups = {}
    for row in state.get('mail_list', ()):
        groups.setdefault((row['id'], row['type']), []).append(row)
    claimed = set(state.get('mission_claims', ()))
    index = {}
    for key, rows in groups.items():
        index[key] = []
        if any(r.get('claimed') or r.get('story_mid') in claimed for r in rows):
            continue
        live = [r for r in rows if (not r.get('expire_time') or r['expire_time'] > now)
                and story_missions.valid_mail(state, r)]
        if live and all((r.get('story_mid'), r['reward']) ==
                        (live[0].get('story_mid'), live[0]['reward']) for r in live):
            index[key] = live
    return index


def mail_data(save, body, c, catalog):
    c.decode(body); result=c.field(1,0)
    state = save.reload()
    for copies in _mail_index(state, time.time()).values():
        if not copies:
            continue
        row = copies[0]
        reward=row['reward']; attachment=b''
        for item in reward.get('items',[]): attachment+=c.field(1,c.field(1,item['id'])+c.field(2,item.get('level',1))+c.field(3,item['count']))
        for tag,key in ((2,'hcoin'),(3,'scoin'),(4,'stamina'),(5,'exp')): attachment+=c.field(tag,reward.get(key,0))
        entry=_mail_key(row,c)+b''.join(c.field(tag,row[key]) for tag,key in ((3,'title'),(4,'content'),(5,'sender'),(6,'time')))
        entry+=c.field(7,attachment)+c.field(8,int(row.get('claimed',False)))+c.field(9,row.get('expire_time',0))
        result+=c.field(2,entry)
    return 85,result+c.field(3,1),0

def mail_claim(save, body, c, catalog):
    req=c.decode(body)
    fail=lambda:(87,c.field(1,1),1)
    if set(req)!={1} or not req[1]: return fail()
    try:
        keys=[]
        for raw in req[1]:
            if not isinstance(raw, bytes): return fail()
            d=c.decode(raw)
            if set(d)!={1,2} or any(len(d[t])!=1 or type(d[t][0]) is not int for t in (1,2)): return fail()
            keys.append((d[1][0],d[2][0]))
        if len(set(keys))!=len(keys): return fail()
        with save.lock:
            state=deepcopy(save.reload())
            from modules29 import story_missions
            index = _mail_index(state, time.time())
            selected = []
            for key in keys:
                copies = index.get(key)
                if copies is None: return fail()
                if not copies: continue
                row = copies[0]
                mid = row.get('story_mid')
                # JP "collect all" includes cached receipts after a single claim.
                # Only acknowledge newly delivered attachments in the response.
                if row.get('claimed') or mid in state.get('mission_claims', ()): continue
                if mid is not None:
                    if mid not in story_missions.STEP_BY_MISSION: return fail()
                    story_missions.record_claim(state, mid)
                grant_reward(state,row['reward'],catalog,c)
                for duplicate in copies:
                    duplicate['claimed']=True
                selected.append(row)
            if not selected: return fail()
            presets_gm.replace_state(save,state)
            return 87,c.field(1,0)+b''.join(c.field(2,_mail_key(r,c)) for r in selected),0
    except (ValueError,TypeError): return fail()

def add_mail(save, request):
    if set(request)-{'title','content','sender','reward','expire_time'} or not isinstance(request.get('reward'),dict): raise ValueError('invalid mail')
    if 'skill_point' in request['reward']: raise ValueError('invalid mail reward')
    for key in ('title','content','sender'):
        if not isinstance(request.get(key),str) or len(request[key])>2048: raise ValueError('invalid text')
    if type(request.get('expire_time',0)) is not int or not 0 <= request.get('expire_time',0) <= 0xffffffff: raise ValueError('invalid expiry')
    with save.lock:
        state=deepcopy(save.reload()); rows=state.setdefault('mail_list',[])
        ident=max((r['id'] for r in rows),default=0)+1
        row={'id':ident,'type':1,'time':int(time.time()),'expire_time':request.get('expire_time',0),'claimed':False,**request}
        # Validate on a copy so invalid rewards cannot enter the mailbox.
        from game29 import CODEC
        grant_reward(deepcopy(state), row['reward'], None, CODEC)
        rows.append(row); presets_gm.replace_state(save,state); return {'id':ident,'type':1}

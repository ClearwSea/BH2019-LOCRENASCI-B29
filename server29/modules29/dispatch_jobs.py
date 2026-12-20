"""Persistent dispatch jobs. Only new jobs use the current GM speed."""
from copy import deepcopy
from pathlib import Path
import json
import time
from modules29 import awake, battle_stage, resource_recovery, daily, missions_mail, presets_gm

SWEEPS = {int(k):v for k,v in json.loads((Path(__file__).resolve().parents[1]/'fixtures/sweep57.json').read_bytes()).items()}
RATES = (1,5,10,20,60)


def duration(state, seconds):
    rate = state.get('dispatch_speed',10)
    if type(rate) is not int or rate not in RATES:
        rate = 10
    return (seconds+rate-1)//rate


def occupied(state):
    island = state.get('island',{})
    busy = set()
    for row in island.get('story_sweeps',()):
        busy.update(row.get('avatar_id_list',()))
    for row in island.get('ventures',()):
        if row.get('end_time'):
            busy.update(row.get('avatar_ids') or [row.get('avatar_id')])
    return busy


def unavailable(state, ids):
    ids = tuple(ids)
    return awake.conflict(ids) or bool(occupied(state).intersection(ids))


def team(state, ids):
    owned = {a['id']:a for a in state['avatars'] if a.get('star',0)}
    active = state.get('stage_runtime', {}).get('active') or {}
    fighting = set(active.get('avatar_ids', ()))
    fighting.update(battle_stage.trial_suit(i) for i in active.get('trial_ids', ()))
    if (not ids or len(ids)!=len(set(ids)) or not set(ids)<=owned.keys()
            or unavailable(state, ids) or fighting.intersection(ids)):
        return []
    return [owned[i] for i in ids]


def encode(row,c,now):
    return (c.field(1,row['sweep_id']) + c.field(2,row['over_time'])
            + c.field(3,int(now>=row['over_time'])) + c.field(4,0)
            + b''.join(c.field(5,i) for i in row['avatar_id_list']))


def start(save,body,c,catalog):
    fail = 1206,c.field(1,1),1
    req = c.decode(body)
    if len(req.get(1,()))!=1 or set(req)!={1,2}:
        return fail
    sid = req[1][0]
    spec = SWEEPS.get(sid)
    ids = c.numeric_list(req,2)
    if not spec or len(ids)!=3:
        return fail
    with save.lock:
        s = deepcopy(save.reload())
        island=s.setdefault('island',{})
        jobs=island.setdefault('story_sweeps',[])
        actors=team(s,ids)
        if not actors or any(x['sweep_id']==sid for x in jobs):
            return fail
        # The original client calculates combat for its own restriction check.
        if all(a.get('avatar_combat') for a in actors) and sum(a['avatar_combat'] for a in actors)<spec['power']:
            return fail
        stage=spec['stage']
        cfg=battle_stage.stage_config(stage,catalog)
        battle_stage.rollover_attempts(s,entering=True)
        cleared={}
        for r in s['stages']:
            if r['id'] in (20104,stage) and r.get('progress',0)>=battle_stage.stage_config(r['id'],catalog)['maxProgress']:
                cleared[r['id']]=r
        if 20104 not in cleared or stage not in cleared or s['main']['level']<max(28,cfg['unlockPlayerLevel']):
            return fail
        record=cleared[stage]
        if not set(range(cfg['challengeCount'])).issubset(record.get('challenge_index_list',())):
            return fail
        cost=cfg['staminaCost']
        # A battle pays on victory. Keep its last attempt available until
        # the battle is settled, even when a different team is dispatched.
        active = s.get('stage_runtime', {}).get('active') or {}
        reserved = int(active.get('stage_id') == stage)
        pending = battle_stage.stage_config(active.get('stage_id', 0)) or {}
        if (record.get('enter_times', 0) + reserved >= cfg['enterTimes']
                or s['main']['stamina'] < cost + pending.get('staminaCost', 0)):
            return fail
        now=int(time.time())
        s['main']['stamina']-=cost
        daily.record_way(s,17,cost)
        record['enter_times']=record.get('enter_times',0)+1
        drops=battle_stage._build_drop_plan(stage,False,catalog,main_story=True)
        row=dict(sweep_id=sid,over_time=now+duration(s,spec['seconds']),avatar_id_list=ids,
                 stage=stage,cost=cost,drops=drops,exp=cfg['playerExpReward'],coin=cfg['scoinReward'])
        jobs.append(row)
        presets_gm.replace_state(save,s)
        return 1206,c.field(1,0)+c.field(2,encode(row,c,now))+c.field(3,0),0


def info(save,body,c,catalog):
    now=int(time.time())
    with save.lock:
        jobs=save.reload().get('island',{}).get('story_sweeps',())
        return 1208,c.field(1,0)+b''.join(c.field(2,encode(r,c,now)) for r in jobs)+c.field(3,0),0


def take(save,body,c,catalog):
    req=c.decode(body)
    sid=req.get(1,[0])[0]
    all_jobs=req.get(2,[0])[0]
    fail=1210,c.field(1,1),1
    if all_jobs not in (0,1) or not all_jobs and not sid:
        return fail
    with save.lock:
        s=deepcopy(save.reload())
        jobs=s.setdefault('island',{}).setdefault('story_sweeps',[])
        now=int(time.time())
        ready=[r for r in jobs if r['over_time']<=now and (all_jobs or r['sweep_id']==sid)]
        if not ready:
            return fail
        # Pre-R57 jobs never reserved stamina. Honour their old payout once.
        exp=sum(r.get('exp',0) for r in ready)
        gold=sum(r.get('coin',2000) for r in ready)
        drops=[d for r in ready for d in r.get('drops',())]
        exp=resource_recovery.grant_captain_exp(s['main'],exp,earned=True)
        wire=missions_mail.grant_earned(s,dict(scoin=gold),catalog,c)
        battle_stage._credit_drops(s,drops,catalog,c,honor_level=True)
        for r in ready:
            jobs.remove(r)
            daily.record_action(s,175)
        reply=(c.field(1,0)+c.field(2,sid)+b''.join(c.field(4,battle_stage._encode_drop_item(d,c)) for d in drops)
               +c.field(5,exp)+c.field(6,0)+c.field(7,c.decode(wire).get(2,[0])[0])+c.field(9,all_jobs))
        presets_gm.replace_state(save,s)
        return 1210,reply,0

VENTURES = json.loads((Path(__file__).resolve().parents[1]/'fixtures/ventures58.json').read_bytes())


def eligible(actors, spec):
    if not 1 <= len(actors) <= 3:
        return False
    meta = [VENTURES['avatars'].get(str(a['id'])) for a in actors]
    if not all(meta):
        return False
    levels = [a['level'] for a in actors]
    stars = [a['star'] for a in actors]
    classes, attrs = zip(*meta)
    for kind, value, count in spec['rules']:
        if not {
            1: value in [a['id'] for a in actors],
            2: min(levels) >= value,
            3: max(levels) >= value,
            4: sum(levels) >= value,
            5: min(stars) >= value,
            6: max(stars) >= value,
            7: len(actors) >= value,
            8: attrs.count(value) >= count,
            9: classes.count(value) >= count,
            10: len(set(attrs)) == len(attrs),
            11: len(set(classes)) == len(classes),
        }.get(kind, False):
            return False
    return True

"""JP dormitory scripts, daily interactions and one-time plot settlements."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import secrets

from modules29 import local_modes, missions_mail, story_missions
from modules29.presets_gm import replace_state

DATA = json.loads((Path(__file__).resolve().parents[1]/'fixtures/dorm_events29.json').read_bytes())
ROLES = {int(k):v for k,v in DATA['roles'].items()}
EVENTS = {int(k):v for k,v in DATA['events'].items()}
# Conservative matches for the JP setting's ByHaveAvailableFurniture predicates.
FURNITURE = {
    101: {'bed'}, 301: {'bed'}, 302: {'fridge'}, 303: {'computerdesk','game','tv','arcade'},
    304: {'bookcase'}, 305: {'bed','chair','sofa','longsofa','deckchair'}, 401: {'computerdesk'},
}


def residents(state):
    from modules29.home import _houses, _allowed_dorm_avatars
    allowed = _allowed_dorm_avatars(state)
    rooms = state.get('dormitory',{}).get('room_avatars',{})
    return {a:str(r) for h in _houses(state).values() for r in h['rooms']
            for a in rooms.get(str(r),[]) if a in allowed and a in ROLES}


def candidates(dorm, rooms, aid):
    room = rooms[aid]
    furniture = set()
    for row in dorm.get('room_furniture',{}).get(room,[]):
        furniture.update(DATA['furn'].get(str(row[0]),'').lower().split('_'))
    for restricted, eid, weight in DATA['weights'].get(str(ROLES[aid]),[]):
        if restricted not in (0,aid):
            continue
        _, action, needs_item = EVENTS[eid]
        if needs_item and not FURNITURE.get(action,set()).intersection(furniture):
            continue
        if action == 501 and not any(b!=aid and r==room and ROLES[b]==2 for b,r in rooms.items()):
            continue
        yield eid, max(1,round(weight*100))


def day():
    return local_modes.business_day(local_modes._now()).isoformat()


def refresh(state):
    dorm = state['dormitory']
    rooms = residents(state)
    today = day()
    if today > dorm.get('interaction_day',''):
        dorm.update(interaction_day=today, interactions={})
    if dorm.get('interaction_day') != today:
        return {}
    ledger = dorm.setdefault('interactions',{})
    pending = {}
    for aid in rooms:
        key = str(aid)
        if ledger.get(key) == 0:
            continue
        pool = dict(candidates(dorm,rooms,aid))
        if not pool:
            continue
        if ledger.get(key) not in pool:
            draw = secrets.randbelow(sum(pool.values()))
            for eid, weight in pool.items():
                draw -= weight
                if draw < 0:
                    ledger[key] = eid
                    break
        pending[aid] = ledger[key]
    return pending


def query(save,c):
    with save.lock:
        original = save.reload()
        state = deepcopy(original)
        pending = refresh(state)
        if original != state:
            replace_state(save,state)
        return state, b''.join(c.field(10,c.field(1,a)+c.field(2,e)) for a,e in pending.items())


def add_exp(state, ids, exp):
    from modules29.daily import roll_goodfeel
    roll_goodfeel(state)
    for avatar in state['avatars']:
        if avatar['id'] in ids and avatar.get('star'):
            for key in ('touch_goodfeel','today_has_add_goodfeel'):
                avatar[key] = min(0xffffffff,avatar.get(key,0)+exp)


def finish_event(save, body, c, catalog):
    def reply(rc):
        return 718,c.field(1,rc),rc
    try:
        req = c.decode(body)
        if set(req)!={1,2} or any(len(v)!=1 or type(v[0]) is not int for v in req.values()):
            return reply(2)
        eid, aid = req[1][0], req[2][0]
        with save.lock:
            state = deepcopy(save.reload())
            dorm = state['dormitory']
            rooms = residents(state)
            if (aid not in rooms or not eid or dorm.get('interaction_day') != day()
                    or dorm.get('interactions',{}).get(str(aid)) != eid
                    or eid not in dict(candidates(dorm,rooms,aid))):
                return reply(2)
            add_exp(state,{aid},EVENTS[eid][0])
            dorm['interactions'][str(aid)] = 0
            replace_state(save,state)
        return reply(0)
    except (ValueError,KeyError,TypeError,IndexError):
        return reply(1)


def finish_talk(save, body, c, catalog):
    def reply(rc, reward=b''):
        return 742,c.field(1,rc)+reward,rc
    try:
        req = c.decode(body)
        if set(req)!={1,2} or len(req[1])!=1 or type(req[1][0]) is not int:
            return reply(2)
        plot = req[1][0]
        rule = DATA['talks'].get(str(plot))
        actors = c.numeric_list(req,2)
        if not rule or not rule.get('roles') or len(set(actors))!=len(actors):
            return reply(2)
        if Counter(ROLES.get(a) for a in actors) != Counter(rule['roles']):
            return reply(2)
        with save.lock:
            state = deepcopy(save.reload())
            dorm = state['dormitory']
            done = dorm.setdefault('finish_talk_plot_id_list',[])
            if plot in done:
                return reply(3)
            if rule['facility']:
                trainees = {v['id'] for k,v in dorm.get('facility_work',{}).items() if k in ('1','2')}
                if not set(actors)<=trainees:
                    return reply(2)
            else:
                rooms = residents(state)
                if not set(actors)<=rooms.keys() or len({rooms[a] for a in actors})!=1:
                    return reply(2)
            spec = story_missions.reward_spec({'items':rule['items']})
            wire = missions_mail.grant_earned(state,spec,catalog,c)
            if not wire:
                return reply(1)
            add_exp(state,actors,rule['exp'])
            done.append(plot)
            result = reply(0,c.field(2,wire))
            replace_state(save,state)
            return result
    except (ValueError,KeyError,TypeError,IndexError,OverflowError):
        return reply(1)

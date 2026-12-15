"""Offline captains share inventory, targeting and time rules with the player."""
from modules29 import abyss_rules as rules, abyss_rivals as rivals


def mode_for(s):
    return s.get('interaction_mode', 'standard')


def actors(a, s):
    return {a["uid"]: s, **{b["uid"]: b for b in s["bots"]}}


def report(s, uid, target, item, kind=1):
    row = dict(uid=uid, target_uid=target, item_id=item, type=kind)
    s["wars"] = (s["wars"] + [row])[-30:]
    s["war_sequence"] = s.get("war_sequence", 0) + 1


def waiting(s, uid, now):
    return [dict(item_id=b["item_id"], burst_time=now + max(0, b["deadline"] - s["interaction_time"]))
            for b in s["bombs"] if b["target_uid"] == uid]


def eligible(s, item):
    """Shared player exposure budget for direct hits, revenge and floor traps."""
    mode = mode_for(s)
    t = s['interaction_time']
    if mode == 'peace' or t < s.get('safe_until', 0):
        return False
    history = s.get('incoming_times', [])
    if sum(t - hit < 3600 for hit in history) >= (1 if mode == 'light' else 2):
        return False
    if item in rules.BOMB_FLOORS:
        if t < s.get('next_bomb_at', 0):
            return False
        if item == 70008 and (mode == 'light' or s.get('heavy_sent')):
            return False
    return True


def record_hit(s, item):
    t = s['interaction_time']
    s['incoming_times'] = (s.get('incoming_times', []) + [t])[-2:]
    s['safe_until'] = t + 900
    if item in rules.BOMB_FLOORS:
        s['next_bomb_at'] = t + 7200
        if item == 70008:
            s['heavy_sent'] = True


def player_trap(s, uid, floor, now):
    pending = s.get('traps', {}).get(str(floor))
    if not pending or not eligible(s, pending['item_id']):
        return None
    item = rules.take_trap(s, uid, floor, now)
    if item:
        record_hit(s, item)
    return item


def strike(a, s, ranks, uid, target, item, now):
    roster = actors(a, s)
    src, dst = roster[uid], roster[target]
    if mode_for(s) == 'peace' or (target == a['uid'] and not eligible(s, item)):
        return False
    if rivals.pinned(s, uid) or uid == target or rivals.pinned(s, target) or dst.get("hidden_until", 0) > now:
        return False
    if dst.get("pending_clear") or dst.get("active"):
        return False
    if item == rules.WEAKNESS:
        if not rules.weaken(dst, now):
            return False
    elif item in rules.BOMB_FLOORS:
        if (not dst["progress"] or s["end"] - now < rules.BOMB_SECONDS
                or abs(src['progress'] - dst['progress']) > rules.BOMB_RANGE[item]
                or waiting(s, target, now)):
            return False
        s["bombs"].append(dict(uid=uid, target_uid=target, item_id=item,
                               deadline=s["interaction_time"] + rules.BOMB_SECONDS,
                               planted=now))
    else:
        return False
    if src.get("hidden_item") == rules.HIDE:
        src.update(hidden_until=0, hidden_item=0)
    if uid == a["uid"]:
        dst["retaliate_at"] = s["interaction_time"] + 60
    if target == a["uid"]:
        record_hit(s, item)
    return True


def settle(a, s, now, victory=False):
    roster = actors(a, s)
    for b in list(s["bombs"]):
        target = b["target_uid"]
        victim = roster[target]
        left = b["deadline"] - s["interaction_time"]
        cleared = victory
        if victim is not s:
            # Use the first victory after placement, even if several floors elapsed.
            cleared = any(b["planted"] < when < now + left for when in victim["floor_times"])
            if cleared:
                left = max(left, 1)
        if left > 0 and not cleared:
            continue
        s["bombs"].remove(b)
        report(s, b["uid"], target, b["item_id"], 2 if left > 0 else 3)
        if left > 0:
            continue
        lost = min(victim["progress"], rules.BOMB_FLOORS[b["item_id"]])
        victim["progress"] -= lost
        victim["progress_time"] = now
        if victim is s:
            s["bombed_num"] = s.get("bombed_num", 0) + 1
            if s["active"]:
                s["active"]["lost"] = lost
        else:
            victim["recover_at"] = now + 180
            victim["status"] = "climbing"
            if b["uid"] == a["uid"]:
                s["burst_bomb_num"] = s.get("burst_bomb_num", 0) + 1


def act(a, s, now, ranks):
    """One decision per online interval. Never replay attacks on login."""
    t = s["interaction_time"]
    if mode_for(s) == "peace" or not s["progress"] or s["active"] or now >= s["end"]:
        return
    me = a["uid"]
    available = [b for b in s["bots"] if b["progress"] and not rivals.pinned(s, b["uid"])
                 and b.get("ready_at", 0) <= t and not b.get("pending_clear")]
    revenge = [b for b in available if b.get("retaliate_at", t+1) <= t]
    if s["hidden_until"] > now or not eligible(s, rules.WEAKNESS):
        revenge = []
    if t < s.setdefault("decision_at", t+180) and not revenge:
        return
    if t < s.get("retry_at", 0):
        return
    s["retry_at"] = t + 60
    if not revenge:
        s["decision_at"] = t + 300
    order = sorted(available, key=lambda b: (abs(ranks[me]-ranks[b["uid"]]), b["uid"]))
    if not order:
        return
    turn = s.get("turn", 0)
    s["turn"] = turn + 1
    bot = revenge[0] if revenge else order[turn % min(5, len(order))]
    uid = bot["uid"]
    near = sorted((i for i in ranks if i != uid and abs(ranks[i]-ranks[uid]) <= 2
                   and not rivals.pinned(s, i)), key=lambda i: (abs(ranks[i]-ranks[uid]),i))
    targets = [me] if revenge else ([me] if me in near else []) + [i for i in near if i != me]
    if not eligible(s, rules.WEAKNESS):
        targets = [i for i in targets if i != me]
    items = [70003, 70002, 70013, 70014, 70008, 70015]
    offset = (turn + (0 if bot["personality"] in ("冲榜","复仇") else 1)) % len(items)
    choices = [70003,70008,70002] if revenge else items[offset:] + items[:offset]
    for item in choices:
        if bot["items"].get(str(item), 0) <= 0:
            continue
        target = uid
        if item in rules.TRAPS:
            if not rules.place_trap(s, uid, bot["progress"], item, now):
                continue
            if bot.get("hidden_item") == rules.HIDE:
                bot.update(hidden_item=0, hidden_until=0)
        elif item == rules.HIDE:
            if bot.get("hidden_until", 0) > now:
                continue
            bot.update(hidden_item=item, hidden_until=now+rules.HIDE_SECONDS)
        else:
            target = next((i for i in targets if strike(a,s,ranks,uid,i,item,now)), None)
            if target is None:
                continue
        bot["items"][str(item)] -= 1
        bot.pop("retaliate_at", None)
        bot["ready_at"] = t + 600
        report(s, uid, target, item)
        return
    if revenge:
        bot.pop("retaliate_at", None)

def use(state, s, ranks, item, target, now):
    uid = state['uid']
    if (s['active'] or item not in rules.USABLE or
            s['items'].get(str(item), 0) < 1):
        return None
    hostile = item in rules.BOMB_FLOORS or item == rules.WEAKNESS
    if mode_for(s) == 'peace' and (hostile or item in rules.TRAPS):
        return None
    if hostile:
        if target not in ranks or s['cooldowns'].get(str(target), 0) > now:
            return None
        if not strike(state, s, ranks, uid, target, item, now):
            return None
        frozen = now + rules.TARGET_COOLDOWN_SECONDS
        s['cooldowns'][str(target)] = frozen
    else:
        if target not in (0, uid):
            return None
        target, frozen = uid, 0
        if item == rules.HIDE:
            if s['hidden_until'] > now:
                return None
            s.update(hidden_item=item, hidden_until=now + rules.HIDE_SECONDS)
        elif item in rules.TRAPS:
            if not rules.place_trap(s, uid, max(1, s['progress']), item, now):
                return None
        else:
            charges = rules.effect_charges(item)
            if not charges or any(e['item_id'] == item for e in s['effects']):
                return None
            s['effects'].append(dict(item_id=item, effect_times=charges, expire_time=0))
    if item != rules.HIDE and s.get('hidden_item') == rules.HIDE:
        s.update(hidden_item=0, hidden_until=0)
    s['items'][str(item)] -= 1
    report(s, uid, target, item)
    return target, frozen


def encode_activity(rt, uid, actor, now, c):
    until = actor.get('hidden_until', 0)
    data = c.field(5, until if until > now else 0)
    data += c.field(9, actor.get('hidden_item', 0) if until > now else 0)
    for e in actor.get('effects', []):
        data += c.field(4, c.field(1, e['item_id']) + c.field(2, e['effect_times'])
                       + c.field(3, e['expire_time']))
    for b in waiting(rt, uid, now):
        data += c.field(7, c.field(1, b['item_id']) + c.field(2, b['burst_time']))
    return data


def encode_report(w, c):
    return (c.field(1, w['uid']) + c.field(2, w['target_uid'])
            + c.field(3, w['item_id']) + c.field(4, w['type']))


def inventory(rt, c, tag):
    return b''.join(c.field(tag, c.field(1, int(k)) + c.field(2, v))
                    for k, v in rt['items'].items() if v > 0 or tag == 1)


def drop(rt, floor, c):
    if floor in rt['claimed_floors']:
        return b''
    item = rules.drop_id({'item_ids': rules.USABLE}, floor)
    return c.field(4, c.field(1, item) + c.field(2, 1) + c.field(3, 1) + c.field(4, 1))

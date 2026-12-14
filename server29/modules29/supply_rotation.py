"""Offline rotations. Only theme keys and counters belong in the player's save."""
import json
from pathlib import Path

FIX = Path(__file__).resolve().parents[1] / 'fixtures'
BASE = json.loads((FIX/'gacha_pools.json').read_text('utf8'))
THEMES = json.loads((FIX/'supply_themes.json').read_text('utf8'))
DEFAULT = {'5':'E29', '7':'P29', '3':'P29', '12':'P29b'}
CARDS = {x['avatar']:x for x in json.loads((FIX/'gacha_avatars.json').read_text('utf8'))['avatars']}

def active(state):
    keys = dict(DEFAULT)
    for channel,key in state.get('supply_keys',{}).items():
        if channel not in DEFAULT or key not in THEMES or key[0]!=DEFAULT[channel][0]:
            raise ValueError('补给主题无效')
        keys[channel]=key
    return keys

def rare(kind, ident, weight):
    return dict(kind=kind,id=ident,rare=True,weight=weight)

def configure(channel, key):
    base = BASE[channel]
    theme = THEMES[key]
    ids = theme['ids']
    pool = dict(base, theme=key, content=theme['name']+' UP')
    pool['image']=pool['image_fallback']='SpriteOutput/B29Supply/'+key
    if channel=='5':
        pool['gacha_id']=64  # Horizontal layout; 65 selects the JP full-height video.
    # Keep the original 570 common weight, with early substitutes for newer weapon classes.
    normal = [x for x in base['rewards'] if not x['rare']]
    normal = [dict(x,id={20435:20009,20503:20049}.get(x['id'],x['id'])) for x in normal]
    if channel=='5':
        if CARDS[ids[0]]['star']!=3:
            raise ValueError('扩充缺少 S 级目标')
        featured = CARDS[ids[0]]['card']
        pool.update(up_avatars=ids, target=featured)
        # Four old copies of 3:5:5 -> 12:20:20. Fill missing A slots with launch suits.
        support = list(dict.fromkeys(ids[1:]+[102,202,302]))[:2]
        high = [rare('avatar_card',featured,12)]+[rare('avatar_card',CARDS[i]['card'],20) for i in support]
        pool['rule']='100抽内必得'+theme['name'].split('＋')[0]+'，获得该角色后重新计数。'
    else:
        pool.update(up_weapons=ids[:1], up_stigmata=ids[1:])
        if channel=='7':
            pool['display_key_items']=ids
            pool['rule']='每50抽内必得本轮未收集的目标装备，集齐四件后开始下一轮。'
        weights = (6,4,4,4) if channel=='12' else (8,8,8,8)
        high = [rare('weapon' if i==0 else 'stigmata',item,weights[i]) for i,item in enumerate(ids)]
        # Keep six off-rate weapons and three stigmata, none overlapping UP.
        weapons = [20015,20055,20095,20135,20450,20456] if key[1:3]>='15' else [20015,20055,20095,20135,20025,20065]
        other = [30034,30087,30140] if not set(ids).intersection((30034,30087,30140)) else [30042,30095,30148]
        high += [rare('weapon',w,2) for w in weapons]+[rare('stigmata',s,2) for s in other]
    pool.update(guarantee=high,rewards=normal+high)
    return pool

def pools(state):
    return {**BASE, **{ch:configure(ch,key) for ch,key in active(state).items()}}

def collection_key(pool):
    # Identical sets shared across versions must share their progress.
    return ','.join(map(str,sorted(pool['display_key_items'])))

def collected(state, pool):
    return set(state.get('supply_sets',{}).get(collection_key(pool), ()))

def choose(state, kind, pool, ten, up, choose_one):
    high=pool['guarantee']
    if kind==5 and up>=pool['pity']:
        return next(x for x in high if x['id']==pool['target'])
    if kind==7 and up>=pool['pity']:
        missing=set(pool['display_key_items'])-collected(state,pool)
        return choose_one([x for x in high if x['id'] in missing])
    rows=high if kind!=1 and ten>=10 else pool['rewards']
    return choose_one([x for x in rows for _ in range(x.get('weight',1))])

def progress(state, kind, pool, item, up):
    if kind==5 and item==pool['target']:
        return 0
    if kind==7 and item in pool['display_key_items']:
        seen=collected(state,pool)
        if item not in seen:
            seen.add(item)
            state.setdefault('supply_sets',{})[collection_key(pool)]=sorted(seen) if len(seen)<4 else []
            return 0
    return up

def record(state, channel, pool, results, timestamp):
    history=state.setdefault('supply_history',{}).setdefault(channel,[])
    for item,split,bonus in results:
        history.append([timestamp,pool.get('theme',''),item['id'],split,bonus['id'] if bonus else 0])
    del history[:-1000]


"""CN 2.9 artifact and local affix policy; JP runtime behavior remains unverified."""
import json
import secrets
from pathlib import Path
from modules29.avatar_equip import _mutate, _scalar
from modules29 import missions_mail

CAT = json.loads((Path(__file__).resolve().parents[1] / 'fixtures/p9_growth_catalog.json').read_text(encoding='utf8'))['records']
ROWS = {k: {r[{'AvatarArtifactData':'ArtifactID','AvatarArtifactLevel':'ID','StigmataData':'ID','AffixTreeNode':'id','AvatarSubSkillData':'avatarSubSkillId','RewardData':'RewardID'}.get(k,'affixID')]: r for r in rows}
        for k, rows in CAT.items() if k in ('AvatarArtifactData','AvatarArtifactLevel','StigmataData','AffixTreeNode','AvatarSubSkillData','RewardData')}
RECYCLE = {row['recycleId']: row['materialList'] for row in CAT['AffixRecycle']}


class _AffixRejected(Exception):
    def __init__(self, retcode):
        self.retcode = retcode


def affix_recycle_materials(item, legacy):
    if not item.get('slot_num', legacy.get('slot_num', 0)):
        return []
    meta = ROWS['StigmataData'].get(item['id'])
    recipe = RECYCLE.get(meta['recycleID']) if meta else None
    if not recipe:
        raise ValueError('missing affix recycle recipe')
    return [(row['item1'], row['item2']) for row in recipe]


def artifact_wire(avatar, c):
    a=avatar.get('artifact')
    return b'' if not a else c.field(1,a['id'])+c.field(2,a['level'])+c.field(3,int(a.get('switch_on',True)))


def artifact(save, body, c, catalog, unlock):
    aid,artifact_id=_scalar(c,body,(1,2))
    def update(state):
        avatar=next(a for a in state['avatars'] if a['id']==aid and a.get('star',0))
        meta=ROWS['AvatarArtifactData'].get(artifact_id)
        if not meta or aid != artifact_id: raise ValueError('artifact ownership')
        old=avatar.get('artifact'); level=0 if not old else old['level']
        if unlock != (level == 0) or level >= len(meta['LevelList']): raise ValueError('artifact stage')
        row=ROWS['AvatarArtifactLevel'][meta['LevelList'][level]]
        if avatar['level'] < row['UnlockAvatarLevel'] or avatar['star'] < row['UnlockAvatarStar']: raise ValueError('requirements')
        stacks={m['id']:m for m in state['materials']}
        for cost in row['UnlockMaterial']:
            if stacks.get(cost['ItemID'],{}).get('num',0) < cost['Amount']: raise ValueError('material')
        reward=b''
        if row['RewardID']:
            rr=ROWS['RewardData'][row['RewardID']]
            dress=rr['RewardItem1ID']
            if dress != 50073 or rr['RewardItem1Num'] != 1: raise ValueError('unsupported reward')
            reward=missions_mail.grant_reward(state, {'items':[{'kind':'dress','id':dress,'count':1}]}, catalog, c)
        for cost in row['UnlockMaterial']: stacks[cost['ItemID']]['num']-=cost['Amount']
        avatar['artifact']={'id':artifact_id,'level':level+1,'switch_on':not old or old.get('switch_on',True)}
        result=c.field(2,aid)+c.field(3,artifact_id)
        if not unlock:
            detail=c.field(1,aid)+c.field(2,avatar['star'])+c.field(3,avatar['level'])+c.field(12,artifact_wire(avatar,c))
            result+=c.field(4,detail)
        if reward: result+=c.field(4 if unlock else 5,reward)
        return result
    return _mutate(save,1950 if unlock else 1952,c,update)


def _safe(fn, response, save, body, c, catalog, *args):
    try:
        return fn(save, body, c, catalog, *args)
    except _AffixRejected as exc:
        return response, c.field(1, exc.retcode), exc.retcode
    except (ValueError, TypeError, IndexError, KeyError, OverflowError):
        return response, c.field(1, 1), 1

def artifact_unlock(save,body,c,catalog): return _safe(artifact,1950,save,body,c,catalog,True)
def artifact_level_up(save,body,c,catalog): return _safe(artifact,1952,save,body,c,catalog,False)


def rune_wire(rune,c): return c.field(1,rune['rune_id'])+c.field(2,rune['strength_percent'])


SPECIAL = json.loads((Path(__file__).resolve().parents[1]/'fixtures/special_affix29.json').read_bytes())
AFFIX = {r['affixID']:r for r in CAT['AffixList']}
# Local pool for missing node 10001. Exclude HP, resistance and utility.
ATTACK = frozenset(range(30023,30184,10))


def score(runes):
    return sum(round(AFFIX[r['rune_id']]['baseValue'] +
                     r['strength_percent'] * AFFIX[r['rune_id']]['addPerPercent'], 5)
               for r in runes)


def draw(tree,count,*,special=False,fallback=False):
    level = (tree['nodeNumSingle']//100)%10
    pool = [r for i,r in AFFIX.items() if i>=30000 and r['level']==level and
            (not special or i in ATTACK)]
    chosen = []
    for _ in range(count):
        valid = [r for r in pool if all(r['affixID']!=x['affixID'] and
                 (not r['uniqueGroup'] or r['uniqueGroup']!=x['uniqueGroup']) for x in chosen)]
        if not valid:
            raise ValueError('no compatible affix')
        chosen.append(secrets.choice(valid))
    # No original fallback-node weights. Draw until the score threshold is met.
    # A single slot cannot reach a two-slot score, so use its maximum instead.
    runes = [dict(rune_id=r['affixID'],strength_percent=100) for r in chosen]
    if fallback and score(runes)<tree['highQualityScore']:
        return runes
    for _ in range(64):
        for r in runes:
            r['strength_percent'] = secrets.randbelow(101)
        if not fallback or score(runes)>=tree['highQualityScore']:
            return runes
    for r in runes:
        r['strength_percent'] = 100
    return runes


def _transaction(save,response,c,update):
    from copy import deepcopy
    from modules29.presets_gm import replace_state
    with save.lock:
        state = deepcopy(save.reload())
        extra = update(state) or b''
        replace_state(save,state)
        return response,c.field(1,0)+extra,0


def _stigmata(state, uid):
    item = next((item for item in state['stigmata'] if item['unique_id'] == uid), None)
    if item is None:
        raise _AffixRejected(2)  # STIGMATA_NOT_EXIST
    return item


def _identify(save,body,c,catalog):
    uid,=_scalar(c,body,(1,))
    def update(state):
        item = _stigmata(state, uid)
        meta=ROWS['StigmataData'][item['id']]
        if item.get('is_affix_identify'):
            raise _AffixRejected(3)  # REPEAT_IDENTIFY
        if meta['canRefine'] != 1:
            raise ValueError('not identifiable')
        weights=meta['affixDefault']; pick=secrets.randbelow(sum(weights))
        for slots,w in enumerate(weights):
            if pick<w: break
            pick-=w
        item.update(is_affix_identify=True,slot_num=slots,rune_list=draw(ROWS['AffixTreeNode'][meta['affixTreeId']],slots),wait_select_rune_list=[],refine_value=0,promote_times=0)
    return _transaction(save,192,c,update)


def _refine(save,body,c,catalog):
    fields=c.decode(body); kind,uid=_scalar(c,body,(1,2))
    special = kind == 3
    if (set(fields)-{1,2,3,4} or kind not in (1,2,3) or
            fields.get(4,[0]) != [SPECIAL['id'] if special else 0]):
        raise ValueError('unsupported refine type or special id')
    if len(fields.get(3,[]))!=1 or not isinstance(fields[3][0],bytes): raise ValueError('consume list')
    supplied={}
    wrapped = c.decode(fields[3][0])
    if set(wrapped)!={1}:
        raise ValueError('consume list')
    for raw in wrapped[1]:
        if not isinstance(raw, bytes):
            raise ValueError('consume material')
        if set(c.decode(raw))!={1,2,3}:
            raise ValueError('invalid cost')
        typ,mid,n=_scalar(c,raw,(1,2,3))
        if typ != 1 or not 0 < mid <= 0xffffffff or not 0 < n <= 0xffffffff:
            raise ValueError('consume material')
        if mid in supplied:
            raise _AffixRejected(8)  # CONSUME_ITEM_REPEAT
        supplied[mid]=n
    def update(state):
        item = _stigmata(state, uid)
        meta = ROWS['StigmataData'][item['id']]
        slots=item.get('slot_num',0)
        if state['main']['level'] < 20:
            raise _AffixRejected(16)
        if special and (slots!=SPECIAL['nodeNumRequire'] or len(item.get('rune_list',[]))!=slots):
            raise _AffixRejected(19)
        if special and meta['affixTreeId']!=SPECIAL['affixTreeNodeID']:
            raise _AffixRejected(4)
        # Observed JP ADD_SLOT request directly opens a previously unmarked, empty item.
        opening = (kind == 2 and slots == 0 and not item.get('rune_list') and not item.get('wait_select_rune_list'))
        if meta['canRefine'] != 1:
            raise _AffixRejected(4)  # STIGMATA_CAN_NOT_REFINE
        if not (item.get('is_affix_identify') or opening):
            raise _AffixRejected(3)  # STIGMATA_NOT_IDENTIFY
        if item.get('wait_select_rune_list'):
            raise _AffixRejected(5)  # STIGMATA_WAIT_RUNE_EXIST
        if slots not in (0, 1, 2) or kind == 2 and slots == 2:
            raise ValueError('invalid refine slots')
        tree=ROWS['AffixTreeNode'][meta['affixTreeId']]
        key='refineCost_0to1' if not slots else 'refineCost_1to2' if kind==2 else 'refineCost_'+str(slots)
        expected={r['materialID']:r['materialNum'] for r in (SPECIAL['refineCost'] if special else tree[key])}
        if not expected or supplied != expected:
            raise ValueError('refine recipe')
        stacks={m['id']:m for m in state['materials']}
        if any(stacks.get(mid, {}).get('num', 0) < n for mid, n in expected.items()):
            raise _AffixRejected(10)  # CONSUME_ITEM_LACK
        count = item.get('refine_value',0) + int(bool(slots))
        fallback = bool(slots) and count >= tree['fallbackTimeCount']
        runes=draw(tree,1 if slots==0 else 2 if kind==2 else slots,
                   special=special,fallback=fallback)
        for mid,n in expected.items(): stacks[mid]['num']-=n
        if not slots: item.update(is_affix_identify=True,slot_num=1,rune_list=runes,wait_select_rune_list=[],refine_value=item.get('refine_value',0),promote_times=item.get('promote_times',0))
        else:
            item['wait_select_rune_list']=runes
            if kind==2: item['slot_num']=2
            item['refine_value']=0 if fallback or score(runes)>=tree['highQualityScore'] else count
        return b''.join(c.field(2,rune_wire(r,c)) for r in runes)
    return _transaction(save,194,c,update)


def _select(save,body,c,catalog):
    uid,accept=_scalar(c,body,(1,2))
    def update(state):
        if accept not in (0, 1): raise ValueError('invalid selection')
        item = _stigmata(state, uid)
        if not item.get('wait_select_rune_list'):
            raise _AffixRejected(3)  # NO_NEW_RUNE
        if accept: item['rune_list']=item['wait_select_rune_list']
        item['slot_num']=len(item['rune_list']);item['wait_select_rune_list']=[]
    return _transaction(save,196,c,update)


def _promote(save,body,c,catalog):
    uid, = _scalar(c,body,(1,))
    if set(c.decode(body))!={1}:
        raise ValueError('invalid promotion')
    def update(state):
        item = _stigmata(state,uid)
        if state['main']['level'] < 20:
            raise _AffixRejected(7)
        if not item.get('is_affix_identify'):
            raise _AffixRejected(4)
        used = item.get('promote_times',0)
        if not 0<=used<10:
            raise _AffixRejected(6)
        meta = ROWS['StigmataData'][item['id']]
        runes = item.get('rune_list',[])
        if (not meta['canRefine'] or item.get('wait_select_rune_list') or
                not 1<=len(runes)==item.get('slot_num')<=2 or
                any(r['rune_id'] not in AFFIX or not 0<=r['strength_percent']<=100 for r in runes)):
            raise _AffixRejected(5)
        choices = [r for r in runes if r['strength_percent']<100]
        if not choices:
            raise _AffixRejected(5)
        tree = ROWS['AffixTreeNode'][meta['affixTreeId']]
        if not tree['refineCost_core']:
            raise ValueError('missing cost')
        for row in tree['refineCost_core']:
            stacks = [m for m in state['materials'] if m['id']==row['materialID']]
            if len(stacks)!=1 or stacks[0]['num']<row['materialNum']:
                raise _AffixRejected(3)
            stacks[0]['num'] -= row['materialNum']
        # 2.4 offline policy. The JP item text promises a small boost to one rune.
        secrets.choice(choices)['strength_percent'] += 1
        item['promote_times'] = used+1
    return _transaction(save,333,c,update)


def promote(save,body,c,catalog):
    return _safe(_promote,333,save,body,c,catalog)

def identify(save,body,c,catalog): return _safe(_identify,192,save,body,c,catalog)
def refine(save,body,c,catalog): return _safe(_refine,194,save,body,c,catalog)
def select(save,body,c,catalog): return _safe(_select,196,save,body,c,catalog)

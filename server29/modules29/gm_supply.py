"""GM rotation snapshots. All mutations run under the account lock."""
import secrets
from modules29 import supply_rotation as rot

def label(key):
    theme=rot.THEMES[key]
    suffix={'26':' 一期','26s':' 二期'}.get(key[1:],'')
    text=theme['name']
    if key.startswith('E') and key[1:3]<'20':
        text=theme['poster'].split('/')[-2]+' · '+rot.THEMES[theme['a']]['name'].split('＋')[0]
        if key.startswith('E11'):
            text+='（保底月光）'
    return key[1]+'.'+key[2]+suffix+' · '+text

def status(state):
    supply={}
    for ch,key in rot.active(state).items():
        ten=state.get('gacha_ten_pity',{}).get(ch,state.get('gacha_pity',{}).get(ch,0) if ch in ('3','12') else 0)
        supply[ch]=dict(key=key,pity=dict(ten=ten,up=state.get('gacha_pity',{}).get(ch,0)))
    supply['7']['owned']=len(rot.collected(state,rot.configure('7',supply['7']['key'])))
    themes=[dict(key=k,label=label(k),a=t.get('a'),b=t.get('b'),name=t['name'])
            for k,t in sorted(rot.THEMES.items(),reverse=True)]
    return dict(ok=True,supply=supply,themes=themes,revision=state.get('supply_revision',0))

def switch(state,ch,target,revision,mode):
    if revision!=state.get('supply_revision',0):
        raise ValueError('补给已变更，请刷新')
    if ch not in rot.DEFAULT or not isinstance(target,str) or target not in rot.THEMES or target[0]!=rot.DEFAULT[ch][0]:
        raise ValueError('无效的补给主题')
    if mode not in (('single','linked','version') if ch=='5' else ('single',)):
        raise ValueError('无效的补给联动')
    keys=rot.active(state)
    keys[ch]=target
    if mode in ('linked','version'):
        keys['7']=rot.THEMES[target]['a']
    if mode=='version':
        keys['3']=keys['7']
        keys['12']=rot.THEMES[target]['b']
    if keys==rot.active(state):
        raise ValueError('当前已是该组合')
    state['supply_keys']=keys
    state['supply_revision']=revision+1
    # The next list request delivers a new draw token. Never push it into an old dialog.
    old=state.get('gacha_random')
    state['gacha_random']=secrets.randbelow(0x7fffffff)+1
    if state['gacha_random']==old:
        state['gacha_random']=old%0x7fffffff+1

def history(state,prototype,ch,page):
    if ch not in rot.DEFAULT:
        raise ValueError('无效频道')
    names={r['id']:r['name'] for r in prototype['catalog']}
    for avatar in prototype['valkyries']:
        if avatar['id'] in rot.CARDS:
            names[rot.CARDS[avatar['id']]['card']]=avatar['name']+'角色卡'
    log=state.get('supply_history',{}).get(ch,[])
    rows=[]
    for stamp,key,item,split,bonus in log[::-1][page*20:page*20+20]:
        rows.append(dict(time=stamp,theme_name=label(key),name=names.get(item,str(item)),
                         split=split,bonus=names.get(bonus,str(bonus)) if bonus else ''))
    return dict(ok=True,supply_history=dict(rows=rows,more=len(log)>(page+1)*20))


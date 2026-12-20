"""Authenticated GM command adapter for the service's existing Save instance."""
from copy import deepcopy
import json
import threading
from modules29 import gm_supply, presets_gm, missions_mail, local_modes, endless, openworld, ow_endless, exboss, gm_shop29, gm_config29, shop_supply, battle_lab29, battle_stage, extra_story, weekday_activity
from modules29.editor_api29 import EditorAPI, native


class MemorySave:
    def __init__(self, state): self.data=deepcopy(state); self.lock=threading.RLock()
    def reload(self): return self.data
    def commit(self): pass

def fields(req, required, optional=()):
    if not isinstance(req,dict) or not set(required)<=req.keys() or set(req)-set(required)-set(optional): raise ValueError('invalid fields')

def integer(value, low=0, high=0xffffffff):
    if type(value) is not int or not low<=value<=high: raise ValueError('invalid integer')
    return value

def describe(state, prototype):
    projection=local_modes.exboss(state)
    if projection:
        begin=projection[0]['begin_time']; current=[x['boss_id'] for x in projection[1]['boss_info']['boss_id_list']]
        next_begin=begin+604800
    else: begin=next_begin=0; current=[]
    layout=gm_shop29.catalog(prototype)
    slots,choices=layout
    return {'ok':True,'captain':{'nickname':state['main']['nickname'],'level':state['main']['level']},'shop':{'slots':slots,'choices':choices},'resources':{k:state['main'].get(k,0) for k in ('hcoin','scoin','stamina','friends_point')},
            'presets':prototype.get('gmMaterialPacks',[]), 'slots':gm_shop29.selected(state,prototype,layout),
            'gameplay':{'effective_begin':next_begin,'dispatch_speed':state.get('dispatch_speed',10),'bosses':[{'id':b['id'],'name':b['name'],'art':b['art']} for b in gm_config29.BOSSES],
                        'next_bosses':state.get('gm_exboss_overrides',{}).get(str(next_begin)),
                        'current_exboss':exboss.gm_describe(state),
                        'endless':endless.gm_describe(state),
                        'ow_endless':ow_endless.gm_describe(state),
                        'story':battle_stage.gm_describe_story(state),
                        'extra_story':extra_story.gm_describe_extra_story(state),
                        'weekday':weekday_activity.gm_describe_weekday(state),
                        'openworld':openworld.gm_status(state)}}

def command(context, req):
    if not isinstance(req,dict) or not isinstance(req.get('action'),str): raise ValueError('invalid request')
    assets=getattr(context,'gm_assets',None)
    if not assets: raise ValueError('GM catalog unavailable')
    prototype,story=assets
    editor=EditorAPI(context.save,context.catalog,prototype,story)
    save=context.save; action=req['action']
    with save.lock:
        state=deepcopy(save.reload())
        if action=='state':
            fields(req,('action',)); return describe(state,prototype)
        if action=='supply_state':
            fields(req,('action',))
            return gm_supply.status(state)
        if action=='supply_history':
            fields(req,('action','channel','page'))
            return gm_supply.history(state,prototype,str(integer(req['channel'])),integer(req['page'],0,49))
        if action=='supply_switch':
            fields(req,('action','channel','target','revision','mode'))
            gm_supply.switch(state,str(integer(req['channel'])),req['target'],integer(req['revision']),req['mode'])
            reply=gm_supply.status(state)
            editor._publish(state)
            return reply
        if action in ('battle_state','battle_status','battle_open','battle_set','battle_reset','battle_fill_sp'):
            live=save.reload()
            before=deepcopy(live)
            try:
                battle,effect=battle_lab29.gm_command(live,context.catalog,action,req)
                if live!=before: save.commit()
                battle_lab29.apply_mailbox_effect(live,context.catalog,effect)
            except BaseException:
                live.clear(); live.update(before)
                save.commit()
                raise
            return {'ok':True,'battle':battle_lab29.status(live,context.catalog)}
        removed = set()
        if action=='resources':
            fields(req,('action','field','value')); key=req['field']
            if key not in ('hcoin','scoin','stamina','friends_point'): raise ValueError('invalid resource')
            editor._apply(state,{'op':'captain',key:integer(req['value'])})
        elif action=='captain':
            fields(req,('action','values'))
            allowed={'nickname','self_desc','level','exp','hcoin','scoin','stamina','friends_point','skill_point','skill_point_limit','equipment_size_limit'}
            values=req['values']
            if not isinstance(values,dict) or not values or set(values)-allowed: raise ValueError('invalid captain fields')
            editor._apply(state,{**values,'op':'captain'})
        elif action=='avatar':
            fields(req,('action','avatar_id','star'),('level','fragment'))
            op={k:v for k,v in req.items() if k!='action'}; op['op']='avatar'; editor._apply(state,op)
        elif action=='grant':
            fields(req,('action','item','quantity','maxed')); identity=integer(req['item'],1); quantity=integer(req['quantity'],1,9999)
            if type(req['maxed']) is not bool: raise ValueError('invalid maxed')
            row=next((r for r in prototype.get('catalog',[]) if r.get('id')==identity),None)
            if not row: raise ValueError('item absent from catalog')
            cat=row.get('cat')
            if row.get('gear') and identity in editor.rows['WeaponData'] or row.get('gear') and identity in editor.rows['StigmataData']:
                if quantity!=1: raise ValueError('equipment quantity')
                kind='weapon' if identity in editor.rows['WeaponData'] else 'stigmata'
                op={'op':'equipment_add','kind':kind,'id':identity,'maxed':req['maxed']}
                if req['maxed']:
                    root=prototype.get('gearRoots',{}).get(str(identity)); forms=prototype.get('gearForms',{}).get(str(root),[])
                    if not forms: raise ValueError('missing gear forms')
                    op['level']=forms[-1]['maxLv']
                editor._apply(state,op)
            elif identity in presets_gm.CARDS or identity in shop_supply.FRAGMENTS:
                if req['maxed']: raise ValueError('invalid maxed')
                kind='avatar_card' if identity in presets_gm.CARDS else 'avatar_fragment'
                memory=MemorySave(state); presets_gm.grant(memory,{'items':[{'kind':kind,'id':identity,'count':quantity}]}); state=deepcopy(memory.data)
            elif identity in editor.rows['DressData']:
                if req['maxed'] or quantity!=1: raise ValueError('invalid costume grant')
                editor._apply(state,{'op':'costume','dress_id':identity,'owned':True})
            elif identity in editor.rows['MaterialData']:
                if req['maxed']: raise ValueError('invalid maxed')
                previous=next((x['num'] for x in state['materials'] if x['id']==identity),0)
                if previous + quantity > editor.rows['MaterialData'][identity]['quantityLimit']:
                    raise ValueError('材料已达到上限或剩余容量不足')
                editor._apply(state,{'op':'material','id':identity,'num':previous+quantity})
            else:
                raise ValueError('item type not yet available')
        elif action=='grant_template':
            fields(req,('action','items','maxed'))
            if not isinstance(req['items'],list) or len(req['items'])!=4 or type(req['maxed']) is not bool: raise ValueError('invalid template')
            if len(set(req['items']))!=4: raise ValueError('duplicate equipment')
            for index,identity in enumerate(req['items']):
                integer(identity,1)
                row=next((r for r in prototype.get('catalog',[]) if r.get('id')==identity and r.get('gear')),None)
                table='WeaponData' if index==0 else 'StigmataData'
                meta=editor.rows[table].get(identity)
                if not row or not meta or index and meta['baseType']!=index: raise ValueError('invalid template equipment')
                op={'op':'equipment_add','kind':'weapon' if index==0 else 'stigmata','id':identity,'maxed':req['maxed']}
                if req['maxed']:
                    root=prototype.get('gearRoots',{}).get(str(identity)); forms=prototype.get('gearForms',{}).get(str(root),[])
                    if not forms: raise ValueError('missing gear forms')
                    op['level']=forms[-1]['maxLv']
                editor._apply(state,op)
        elif action=='replenish':
            fields(req,('action','group'))
            pack=next((p for p in prototype.get('gmMaterialPacks',[]) if p.get('id')==req['group']),None)
            if not pack: raise ValueError('unknown material pack')
            values={str(x['id']):x['num'] for x in pack['items']}
            editor._apply(state,{'op':'materials_fill','values':values})
        elif action=='preset':
            fields(req,('action','kind'))
            if req['kind'] not in ('full','reset'): raise ValueError('unknown preset')
            if req['kind']=='reset':
                state=native(editor.dispatch('create',{'uid':state['uid'],'kind':'starter_first_login'})['account'])
            else:
                memory=MemorySave(state); presets_gm.apply_full_preset(memory); state=deepcopy(memory.data)
        elif action=='mail':
            fields(req,('action','mail'))
            memory=MemorySave(state); missions_mail.add_mail(memory,req['mail']); state=deepcopy(memory.data)
        elif action=='replace':
            fields(req,('action','slot','target','expected'))
            gm_shop29.replace(state,prototype,req['slot'],req['target'],req['expected'])
        elif action=='gameplay':
            fields(req,('action','option','value','effective_begin'))
            opt=req['option']
            if opt in ('extra_story_reset_challenge', 'extra_story_reset'):
                removed = {row['id'] for row in state.get('stages', ())}
            if opt=='dispatch_speed':
                from modules29.dispatch_jobs import RATES
                if type(req['value']) is not int or req['value'] not in RATES:
                    raise ValueError('invalid dispatch speed')
                state['dispatch_speed']=req['value']
            elif opt in ('temperature','endless_group','endless_heal','endless_reset','endless_reselect','endless_interaction'):
                endless.gm_apply(state,opt,req['value'])
            elif opt in ('endless_select_type','ow_endless_temperature','ow_endless_group','ow_endless_battle_config','ow_endless_reset'):
                ow_endless.gm_apply(state,opt,req['value'])
            elif opt in ('ow_set_cycle','ow_open_map_select','ow_unlock_all','ow_set_quest_level','ow_reset_quests','ow_reset_map'):
                openworld.gm_apply(state,opt,req['value'])
            elif opt=='exboss_reset':
                exboss.gm_reset(state)
            elif opt=='story_unlock_all':
                v=req['value']
                max_ch=None if (v is None or isinstance(v,bool)) else int(v)
                battle_stage.gm_unlock_all_story(state, max_chapter=max_ch)
            elif opt=='story_restore':
                battle_stage.gm_restore_story(state)
            elif opt=='story_reset':
                battle_stage.gm_reset_story(state)
            elif opt=='extra_story_unlock':
                v=req['value']
                line_id=None if (v is None or isinstance(v,bool)) else int(v)
                extra_story.gm_unlock_extra_line(state, line_id=line_id)
            elif opt=='extra_story_reset_challenge':
                line_id=integer(req['value'], 1)
                extra_story.gm_reset_extra_challenge(state, line_id=line_id)
            elif opt=='extra_story_reset':
                v=req['value']
                line_id=None if v is None else integer(v, 1)
                extra_story.gm_reset_extra_line(state, line_id=line_id)
            elif opt=='weekday_all_open':
                weekday_activity.gm_set_all_open(state, bool(req['value']))
            elif opt=='weekday_reset_today':
                weekday_activity.gm_reset_today(state)
            elif opt=='current_bosses':
                value=req['value']
                if value is not None: value=gm_config29.lineup(value)
                exboss.gm_reset(state, new_roots=value)
            elif opt=='bosses':
                projection=local_modes.exboss(state)
                if not projection: raise ValueError('battle unavailable')
                begin=projection[0]['begin_time']+604800
                if req['effective_begin']!=begin: raise ValueError('battle period changed')
                value=req['value']
                if value is not None: value=gm_config29.lineup(value)
                overrides=state.setdefault('gm_exboss_overrides',{})
                if value is None: overrides.pop(str(begin),None)
                else: overrides[str(begin)]=list(value)
            else:
                raise ValueError('unsupported gameplay setting')
        else: raise ValueError('unsupported GM action')
        backup, state=editor._publish(state)
        if removed:
            removed.difference_update(row['id'] for row in state.get('stages', ()))
        pushed=_push_gm_live(context, action, req, removed=removed)
        reply=describe(state,prototype); reply['backup']=backup; reply['live_pushed']=pushed
        return reply


def _push_gm_live(context, action, req, *, removed=()):
    """Push updated protocol snapshots to active TCP clients so GM changes take effect without restart."""
    push = getattr(context, 'push_live', None)
    online = getattr(context, 'has_live_sessions', None)
    # Building login and abyss responses may settle repairs and earned rewards.
    # Leave those transitions to the actual login when there are no recipients.
    if not callable(push) or (callable(online) and not online()):
        return 0
    try:
        import game29 as g
        from modules29 import core_login, daily, init_compat, newbie, router
        c = g.CODEC
        save = context.save
        cat = context.catalog
        pkts = []
        if action == 'gameplay':
            opt = req.get('option', '')
            if opt.startswith('ow_') and not opt.startswith('ow_endless'):
                pkts.append(openworld.get_new_openworld(save, c.field(1, 0), c, cat))
                pkts.append(openworld.get_openworld_story(save, b'', c, cat))
                pkts.append(openworld.get_openworld_map(save, c.field(1, 1), c, cat))
                pkts.append(openworld.get_openworld_map(save, c.field(1, 2), c, cat))
                pkts.append(core_login.equipment_data(save, g.ALL_EQUIPMENT, c))
            elif opt.startswith('story_'):
                pkts.append(core_login.stage_data(save, c.field(1, 0), c))
            elif opt.startswith('extra_story_'):
                pkts.append(core_login.stage_data(save, c.field(1, 0), c, removed=removed))
                r = init_compat.dispatch(231, save, b'', c, lambda _: None, cat)
                if r is not None:
                    pkts.append(r)
                # Invalidate the selected difficulty and per-area locks as well as 42.
                value = req.get('value')
                for line in extra_story.extra_catalog()['lines']:
                    if type(value) is int and line['lineId'] != value:
                        continue
                    cid = line['challengeChapterId']
                    mode = extra_story.encode_challenge_mode_rsp(save.data, cid, c)
                    if mode is None:
                        mode = c.field(1, 0) + c.field(2, 0) + c.field(3, 0) + c.field(5, cid)
                    pkts.append((603, mode, 0))
            elif opt.startswith('weekday_'):
                r = init_compat.dispatch(125, save, b'', c, lambda _: None, cat)
                if r is not None:
                    pkts.append(r)
            elif opt == 'endless_reselect':
                # Refresh the chooser without opening either ranking page.
                pkts.append(endless.status(save, b'', c, cat))
            elif opt in ('temperature', 'endless_group', 'endless_heal', 'endless_reset',
                         'endless_select_type', 'ow_endless_temperature', 'ow_endless_group',
                         'ow_endless_battle_config', 'ow_endless_reset'):
                pkts.append(endless.status(save, b'', c, cat))
                mode = save.reload().get('endless_runtime', {}).get('current_mode')
                if mode == 1:
                    pkts.append(endless.data(save, b'', c, cat))
                elif mode == 2:
                    pkts.append(ow_endless.data(save, b'', c, cat))
            elif opt in ('current_bosses', 'exboss_reset'):
                for cmd_id in (608, 610):
                    r = init_compat.dispatch(cmd_id, save, b'', c, lambda _: None, cat)
                    if r is not None:
                        pkts.append(r)
        elif action in ('resources', 'captain', 'avatar', 'grant', 'grant_template', 'replenish', 'preset'):
            pkts.append(core_login.main_data(save, b'', c))
            pkts.append(core_login.equipment_data(save, g.ALL_EQUIPMENT, c))
            pkts.append(core_login.avatar_data(save, g.ALL_AVATARS, c))
            if action == 'preset' or (action == 'captain' and 'level' in req.get('values', {})):
                # Invalidate the old account's login banner before guide/mission refresh.
                state = save.reload()
                pkts.append(newbie.snapshot(state, c))
                # Refresh both welfare tabs without retrying a sign-in reward.
                pkts.append(daily.signin_status_snapshot(state, c))
                schedule = init_compat.dispatch(125, save, b'', c, lambda _: None, cat)
                if schedule is not None:
                    pkts.append(schedule)
                if action == 'captain':
                    pkts.append(core_login.stage_data(save, c.field(1, 0), c))
                    chapters = init_compat.dispatch(231, save, b'', c, lambda _: None, cat)
                    if chapters is not None:
                        pkts.append(chapters)
                    pkts.extend(extra_story.mode_updates(save.data, c, 0))
            if action == 'preset':
                pkts.extend((core_login.teams(save, b'', c),
                             core_login.stage_data(save, c.field(1, 0), c),
                             core_login.guides(save, b'', c),
                             router.COMMANDS[112](save, b'', c, cat),
                             router.COMMANDS[84](save, b'', c, cat),
                             init_compat.medal_data(save, c),
                             init_compat.player_card(save, {}, c, None)))
        elif action == 'mail':
            if 84 in router.COMMANDS:
                pkts.append(router.COMMANDS[84](save, b'', c, cat))
        if pkts:
            return push(pkts)
        return 0
    except Exception as exc:
        log = getattr(context, 'log', None)
        if callable(log):
            log('tcp.jsonl', event='gm_push_error', action=action, error=repr(exc))
        return 0


def legacy(context, path, payload):
    """Preserve existing GM POST routes while enforcing the shared transaction."""
    # Legacy callers may not host the Android UI catalog. The editor accepts
    # empty UI metadata while still using the full native 2.9 catalog to validate.
    assets=getattr(context,'gm_assets',None) or ({},{})
    editor=EditorAPI(context.save,context.catalog,*assets)
    with context.save.lock:
        memory=MemorySave(context.save.reload())
        if path=='/gm/grant': result=presets_gm.grant(memory,payload)
        elif path=='/gm/mail': result=missions_mail.add_mail(memory,payload)
        elif path=='/gm/preset/full':
            if payload: raise ValueError('unexpected fields')
            result=presets_gm.apply_full_preset(memory)
        elif path=='/gm/preset/reset':
            if payload: raise ValueError('unexpected fields')
            result=presets_gm.reset_account(memory)
        else: raise ValueError('unknown operation')
        editor._publish(memory.data)
        action = 'preset' if path.startswith('/gm/preset/') else path.rsplit('/', 1)[-1]
        _push_gm_live(context, action, {})
        return result

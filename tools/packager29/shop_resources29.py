"""Apply the same catalog to the JP client and verify all edited tables."""
import json
from pathlib import Path

CATALOG = Path(__file__).resolve().parents[2]/'server29/fixtures/shop_catalog.json'
EXCEL = 'assets/bin/Data/r2a3-v2-excel.assets'
FIELDS = dict(ID='id', ItemID='item_id', ItemLevel='item_level', ItemNum='item_num',
              HCoinCost='hcoin', SCoinCost='scoin', MCoinCost='mcoin',
              MaxBuyTimes='max_buy_times', PriceRateID='price_rate_id',
              Discount='discount', CouponType='coupon_type')


def patch(raw, unity, *, links=False):
    catalog = json.loads(CATALOG.read_bytes())
    def load(data):
        env = unity.load(data)
        return next(iter(env.files.values()))

    sf = load(raw)
    names = {'ShopGoodsData', 'TextMap'}
    if links:
        names.update(('PlayerLevelData','MissionData','EquipForgeData', 'ConstValuesClient', 'DormitoryComfort', 'MaterialData', 'AvatarFragmentData', 'WeaponData', 'StigmataData'))
    objects = {o.peek_name(): o for o in sf.objects.values()
               if o.type.name == 'MonoBehaviour' and o.peek_name() in names}
    if set(objects) != names:
        raise ValueError('missing shop tables')
    tables = {name: obj.read_typetree() for name, obj in objects.items()}
    products = tables['ShopGoodsData']['itemList']
    existing = {r['ID']: r for r in products}
    for entry in catalog['goods'].values():
        gid = entry['id']
        if entry['cost_items']:
            raise ValueError('Unexpected indirect price')
        if gid not in existing:
            existing[gid] = dict(products[0])
        row = existing[gid]
        row.update({column: entry[key] for column,key in FIELDS.items()})
        # Zero means sold out in the JP UI. The server keeps no quota.
        row['MaxBuyTimes'] = entry['max_buy_times'] or 9999
        row.update(ProductName='', IsNew=0, IsSuperWorth=0)
        for n in range(1,6):
            row[f'CostItemId{n}'] = row[f'CostItemNum{n}'] = 0
    products[:] = [existing[i] for i in sorted(existing)]
    text = tables['TextMap']['itemList']
    index = {r['ID']:r for r in text}
    def label(key, value):
        if not key.startswith('BH2019_'):
            raise ValueError('Refusing to replace shared text')
        if key not in index:
            index[key] = dict(ID=key, Text=value)
            text.append(index[key])
        index[key]['Text'] = value
    for shelf in catalog['shelves']:
        label(shelf['text_map_name'], shelf['shop_name'])
    report = {'products':len(catalog['goods']), 'client_rows':len(products)}
    if links:
        if __package__:
            from .shop_links29 import link_sources
        else:
            from shop_links29 import link_sources
        report.update(link_sources(tables, catalog, label))
        food = json.loads(CATALOG.with_name('dorm_food29.json').read_bytes())
        tiers = sorted(tables['DormitoryComfort']['itemList'], key=lambda row: row['ComfortLevel'])
        if [r['NeedComfortValues'] for r in tiers] != food['thresholds'] or len(tiers) != len(food['stamina']):
            raise ValueError('Unexpected dorm comfort progression')
        for row, amount in zip(tiers, food['stamina']):
            row.update(EnergyCost=0, StaminaReward=amount)
        flags = [r for r in tables['ConstValuesClient']['itemList'] if r['name'] == 'dormitory_stamina_switch']
        if len(flags) != 1 or flags[0]['type'] != 'bool':
            raise ValueError('Missing dormitory food switch')
        flags[0]['value'] = 'true'
        recipes = tables['EquipForgeData']['itemList']
        expected = json.loads((CATALOG.parent/'forge29.json').read_bytes())['recipes']
        if recipes != expected:
            raise ValueError('forge catalog differs from client')
        # Client counts instead of owned equipment. 1956 always resets usage.
        for recipe in recipes:
            recipe.update(MaxForgeType=1, MaxBuyTimes=9999)
        for key in ('equipforge_DayRefresh_Desc','equipforge_NoRefresh_Desc'):
            index[key]['Text'] = '锻造不限次数'
        for lv in tables['PlayerLevelData']['itemList']:
            lv['sweepStaminaLimit'] = 999999
        index['Label_SweepTabLeftDailyStamina']['Text']='远征额度不限'
        # Native estimate uses the unscaled duration and rounds to zero.
        index['Menu_Desc_CancelVentureHint']['Text']='取消该探险吗？\n将返还派出时实际消耗的体力，取消后无法获得奖励。'
        for key in ('Tutorial_95783','Tutorial_95792'):
            index[key]['Text']='远征消耗体力和关卡次数，默认十倍加速。可在 GM 中调整新派遣的倍率。'
        missions = {r['id']:r for r in tables['MissionData']['itemList']}
        offline = json.loads((CATALOG.parent/'world56.json').read_bytes())['offline']
        for mid, (title, desc, jump, target) in offline.items():
            row = missions[int(mid)]
            for key, content in (('title',title),('description',desc)):
                row[key] = 'BH2019_Mission_'+mid+'_'+key
                label(row[key],content)
            row.update(LinkType=jump,LinkParams=[target],LinkParamStr='')
        report['offline_missions'] = len(offline)
        report['forge_unlimited'] = len(recipes)
        report['dorm_food'] = food['stamina']
        report['dormitory_stamina_switch'] = flags[0]['value']
    for name, obj in objects.items():
        obj.save_typetree(tables[name])
    data = sf.save()
    check = load(data)
    changed = {o.path_id for o in objects.values()}
    for name,obj in objects.items():
        if check.objects[obj.path_id].read_typetree() != tables[name]:
            raise ValueError('shop table roundtrip failed: '+name)
    if set(check.objects) != set(sf.objects) or any(
            o.get_raw_data() != check.objects[k].get_raw_data()
            for k,o in sf.objects.items() if k not in changed):
        raise ValueError('unrelated Excel object changed')
    return data,report

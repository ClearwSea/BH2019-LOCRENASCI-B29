"""Local offline recharge pool and cumulative VIP welfare for Server 29.

Aligned with 1.9 (server19_recharge / server19_recharge_welfare) and 2.4 (recharge24):
- Always enabled offline (no real billing).
- 6 crystal denominations (6-RMB pack carries the 1.9/2.4 easter egg granting 10,000 HCoin).
- Supports both BuyProductReq (905->906) and ReportClickRechargeButtonNotify (761)
  closing the loop with RechargeFinishNotify (83), GetMainDataRsp (11), and
  GetVipRewardDataRsp (198).
- Supports GetVipRewardDataReq (197->198) and GetVipRewardReq (199->200).
"""
from copy import deepcopy
import time
from modules29 import missions_mail, presets_gm

PRODUCT_NORMAL = 1
PRODUCT_MCOIN = 7

HCOIN_PACKS = tuple(
    {
        'name': f'local_hcoin_{n}_tier{tier}',
        'legacy_name': f'local_hcoin_{n}',
        'desc': f'{n}水晶',
        'type': PRODUCT_NORMAL,
        'pay_hcoin': n,
        'credit_hcoin': 10000 if n == 60 else n,
        'free_hcoin': 0,
        'mcoin': 0,
        'credit_mcoin': 0,
        'price': rmb * 100,
        'is_add_hcoin': 1,
        'sort_priority': i + 1,
        'id': i + 1,
    }
    for i, (rmb, n, tier) in enumerate((
        (6, 60, 1),
        (30, 300, 5),
        (98, 980, 10),
        (198, 1980, 20),
        (328, 3280, 50),
        (648, 6480, 60),
    ))
)

MCOIN_PACKS = tuple(
    {
        'name': f'local_mcoin_{n}_tier{tier}',
        'legacy_name': f'local_mcoin_{n}',
        'desc': f'{n}礼包币',
        'type': PRODUCT_MCOIN,
        'pay_hcoin': 0,
        'credit_hcoin': 0,
        'free_hcoin': 0,
        'mcoin': n,
        'credit_mcoin': 10000 if n == 60 else n,
        'price': rmb * 100,
        'is_add_hcoin': 0,
        'sort_priority': 101 + i,
        'id': 301 + i,
    }
    for i, (rmb, n, tier) in enumerate((
        (6, 60, 1),
        (30, 300, 5),
        (68, 680, 10),
        (128, 1280, 20),
        (328, 3280, 50),
        (648, 6480, 60),
    ))
)

PACKS = HCOIN_PACKS + MCOIN_PACKS
BY_NAME = {}
for _p in PACKS:
    BY_NAME[_p['name']] = _p
    BY_NAME[_p['legacy_name']] = _p

# 1.9 / 2.4 aligned cumulative recharge welfare tiers:
# (vip_level, threshold_hcoin, reward_id, ((item_id, kind_code, count), ...))
# kind_code: 0=material, 1=weapon
WELFARE_TIERS = (
    (1, 10, 2001, ((20171, 1, 1),)),
    (2, 300, 2002, ((4001, 0, 10), (4005, 0, 10), (6011, 0, 10))),
    (3, 500, 2003, ((20184, 1, 1),)),
    (4, 1000, 2004, ((4006, 0, 10), (4010, 0, 10), (6012, 0, 10))),
    (5, 2000, 2005, ((20197, 1, 1),)),
    (6, 5000, 2006, ((4003, 0, 10), (4011, 0, 10), (6013, 0, 10))),
)
TIER_BY_LEVEL = {lvl: (thr, rid, items) for lvl, thr, rid, items in WELFARE_TIERS}


def _total_pay_hcoin(state: dict) -> int:
    rt = state.get('recharge_runtime')
    if isinstance(rt, dict) and isinstance(rt.get('total_pay_hcoin'), int):
        return rt['total_pay_hcoin']
    # Fallback for older saves with local_recharge_orders
    orders = state.get('local_recharge_orders', {})
    return sum(int(v.get('amount', 0)) for v in orders.values() if isinstance(v, dict))


def _claimed_vip_levels(state: dict) -> set[int]:
    rt = state.get('recharge_runtime')
    if not isinstance(rt, dict):
        return set()
    return {int(x) for x in rt.get('claimed_vip_levels', ()) if isinstance(x, int)}


def product_list(save, body, codec, catalog):
    """98 GetProductListReq -> 99 GetProductListRsp."""
    if codec.decode(body):
        return 99, codec.field(1, 1), 1
    out = bytearray(codec.field(1, 0))
    for p in PACKS:
        prod = (
            codec.field(1, p['name'])
            + codec.field(2, p['desc'])
            + codec.field(3, p['type'])
            + codec.field(4, p['pay_hcoin'])
            + codec.field(5, p['free_hcoin'])
            + codec.field(6, p['price'])
            + codec.field(7, 99)
            + codec.field(14, p['is_add_hcoin'])
            + codec.field(16, p['sort_priority'])
            + codec.field(20, p['id'])
            + (codec.field(21, p['mcoin']) if p.get('mcoin') else b'')
        )
        out.extend(codec.field(2, prod))
    return 99, bytes(out), 0


def _complete_purchase_state(state: dict, product_name: str):
    pack = BY_NAME.get(product_name)
    if pack is None:
        return None
    main = state['main']
    credit_h = int(pack.get('credit_hcoin', 0))
    credit_m = int(pack.get('credit_mcoin', 0))
    if credit_h > 0:
        balance = int(main.get('hcoin', 0))
        if balance + credit_h > 0xFFFFFFFF:
            return None
        main['hcoin'] = balance + credit_h
    if credit_m > 0:
        m_balance = int(main.get('mcoin', 0))
        if m_balance + credit_m > 0xFFFFFFFF:
            return None
        main['mcoin'] = m_balance + credit_m
    vip_delta = int(pack.get('pay_hcoin', 0)) or int(pack.get('mcoin', 0))
    rt = state.setdefault('recharge_runtime', {'total_pay_hcoin': _total_pay_hcoin(state), 'claimed_vip_levels': [], 'orders': []})
    rt['total_pay_hcoin'] = int(rt.get('total_pay_hcoin', 0)) + vip_delta
    order_no = f"local_{pack['name']}_{int(time.time() * 1000)}"
    orders = rt.setdefault('orders', [])
    orders.append({
        'product': pack['name'],
        'pay_hcoin': pack['pay_hcoin'],
        'credit_hcoin': credit_h,
        'mcoin': pack.get('mcoin', 0),
        'credit_mcoin': credit_m,
        'order_no': order_no,
    })
    if len(orders) > 50:
        del orders[:-50]
    return pack, order_no


def _encode_recharge_notify(pack: dict, order_no: str, codec):
    return (
        codec.field(1, 0)
        + codec.field(2, pack['name'])
        + codec.field(3, pack['credit_hcoin'])
        + codec.field(4, 0)
        + codec.field(5, pack['desc'])
        + codec.field(7, pack['price'])
        + codec.field(8, 'local')
        + codec.field(9, order_no)
        + codec.field(10, pack['is_add_hcoin'])
        + (codec.field(11, pack['credit_mcoin']) if pack.get('credit_mcoin') else b'')
    )


def buy_product(save, body, codec, catalog):
    """905 BuyProductReq -> 906 BuyProductRsp."""
    req = codec.decode(body)
    if set(req) - {1, 2, 3, 4} or len(req.get(1, [])) != 1 or not isinstance(req[1][0], bytes):
        return 906, codec.field(1, 1), 1
    try:
        name = req[1][0].decode('utf8')
    except UnicodeDecodeError:
        return 906, codec.field(1, 1), 1
    with save.lock:
        state = deepcopy(save.reload())
        done = _complete_purchase_state(state, name)
        if done is None:
            return 906, codec.field(1, 1), 1
        pack, order_no = done
        state.setdefault('recharge_runtime', {})['last_order_no'] = order_no
        presets_gm.replace_state(save, state)
    return 906, codec.field(1, 0), 0


def click_recharge(save, body, codec, catalog):
    """761 ReportClickRechargeButtonNotify: completes offline purchase immediately."""
    req = codec.decode(body)
    if not (set(req) <= {1, 2, 3} and len(req.get(1, [])) == 1 and isinstance(req[1][0], bytes)):
        return False
    try:
        name = req[1][0].decode('utf8')
    except UnicodeDecodeError:
        return False
    if name not in BY_NAME:
        return False
    with save.lock:
        state = deepcopy(save.reload())
        done = _complete_purchase_state(state, name)
        if done is None:
            return False
        pack, order_no = done
        state.setdefault('recharge_runtime', {})['last_order_no'] = order_no
        presets_gm.replace_state(save, state)
    return True


def recharge_notify(save, body, codec):
    """83 RechargeFinishNotify after 905 or 761."""
    req = codec.decode(body)
    name = req[1][0].decode('utf8')
    pack = BY_NAME[name]
    rt = save.reload().get('recharge_runtime', {})
    order_no = rt.get('last_order_no') or name
    return 83, _encode_recharge_notify(pack, order_no, codec), 0


def vip_reward_data(save, body, codec, catalog):
    """197 GetVipRewardDataReq -> 198 GetVipRewardDataRsp."""
    codec.decode(body)
    state = save.reload()
    total = _total_pay_hcoin(state)
    claimed = _claimed_vip_levels(state)
    out = bytearray(codec.field(1, 0) + codec.field(2, total))
    for lvl, thr, rid, _items in WELFARE_TIERS:
        taken = 1 if lvl in claimed else 0
        # 2.9/2.4 VipReward schema:
        # 1=vip_level, 2=pay_hcoin, 3=reward_id, 4=reward_batch,
        # 5=special_reward_id, 7=is_taken_reward, 8=is_taken_special_reward
        row = (
            codec.field(1, lvl)
            + codec.field(2, thr)
            + codec.field(3, rid)
            + codec.field(4, 0)
            + codec.field(7, taken)
            + codec.field(8, taken)
        )
        out.extend(codec.field(3, row))
    return 198, bytes(out), 0


def take_vip_reward(save, body, codec, catalog):
    """199 GetVipRewardReq -> 200 GetVipRewardRsp."""
    req = codec.decode(body)
    levels = codec.numeric_list(req, 1)
    if not levels:
        return 200, codec.field(1, 1), 1
    with save.lock:
        state = deepcopy(save.reload())
        total = _total_pay_hcoin(state)
        rt = state.setdefault('recharge_runtime', {'total_pay_hcoin': total, 'claimed_vip_levels': [], 'orders': []})
        claimed = set(int(x) for x in rt.get('claimed_vip_levels', []))
        reward_wires = []
        for lvl in levels:
            tier = TIER_BY_LEVEL.get(lvl)
            if tier is None or lvl in claimed or total < tier[0]:
                return 200, codec.field(1, 1), 1
            _thr, _rid, items = tier
            spec_items = [
                {'kind': 'weapon' if kind_code == 1 else 'material', 'id': item_id, 'count': count}
                for item_id, kind_code, count in items
            ]
            try:
                wire = missions_mail.grant_reward(state, {'items': spec_items}, catalog, codec)
            except ValueError:
                return 200, codec.field(1, 1), 1
            if wire:
                reward_wires.append(wire)
            claimed.add(lvl)
        rt['claimed_vip_levels'] = sorted(claimed)
        presets_gm.replace_state(save, state)
    payload = bytearray(codec.field(1, 0))
    for w in reward_wires:
        payload.extend(codec.field(2, w))
    return 200, bytes(payload), 0

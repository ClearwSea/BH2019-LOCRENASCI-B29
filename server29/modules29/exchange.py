"""Crystal-to-Gold (SCoin), Stamina, and Skill Point exchange handlers for Server 29.

Aligned with 1.9 server19_exchange.py: unlimited daily exchange count while
enforcing system caps (SCoin <= 100,000,000, Stamina <= 999, SkillPoint < limit).
"""
from copy import deepcopy
from modules29 import presets_gm, resource_recovery

SCOIN_COST_HCOIN = 100
SCOIN_GET_AMOUNT = 100_000
SCOIN_SYSTEM_LIMIT = 100_000_000

STAMINA_COST_HCOIN = 100
STAMINA_GET_AMOUNT = 100
STAMINA_SYSTEM_LIMIT = 999

SKILL_POINT_COST_HCOIN = 10
SKILL_POINT_GET_AMOUNT = 50


def scoin_info(save, body, codec, catalog):
    """12 GetScoinExchangeInfoReq -> 13 GetScoinExchangeInfoRsp."""
    codec.decode(body)
    payload = (
        codec.field(1, 0)
        + codec.field(2, 9999)
        + codec.field(3, 9999)
        + codec.field(4, SCOIN_COST_HCOIN)
        + codec.field(5, SCOIN_GET_AMOUNT)
    )
    return 13, payload, 0


def scoin_exchange(save, body, codec, catalog):
    """14 ScoinExchangeReq -> 15 ScoinExchangeRsp."""
    codec.decode(body)
    with save.lock:
        state = deepcopy(save.reload())
        main = state['main']
        hcoin = int(main.get('hcoin', 0))
        scoin = int(main.get('scoin', 0))
        if hcoin < SCOIN_COST_HCOIN:
            return 15, codec.field(1, 2), 2
        if scoin + SCOIN_GET_AMOUNT > SCOIN_SYSTEM_LIMIT:
            return 15, codec.field(1, 1), 1
        main['hcoin'] = hcoin - SCOIN_COST_HCOIN
        main['scoin'] = scoin + SCOIN_GET_AMOUNT
        from modules29 import daily
        daily.record_action(state, 14)
        presets_gm.replace_state(save, state)
    payload = (
        codec.field(1, 0)
        + codec.field(2, SCOIN_COST_HCOIN)
        + codec.field(3, SCOIN_GET_AMOUNT)
        + codec.field(4, 1)
    )
    return 15, payload, 0


def stamina_info(save, body, codec, catalog):
    """16 GetStaminaExchangeInfoReq -> 17 GetStaminaExchangeInfoRsp."""
    codec.decode(body)
    payload = (
        codec.field(1, 0)
        + codec.field(2, 9999)
        + codec.field(3, 9999)
        + codec.field(4, STAMINA_COST_HCOIN)
        + codec.field(5, STAMINA_GET_AMOUNT)
    )
    return 17, payload, 0


def stamina_exchange(save, body, codec, catalog):
    """18 StaminaExchangeReq -> 19 StaminaExchangeRsp."""
    codec.decode(body)
    with save.lock:
        state = deepcopy(save.reload())
        main = state['main']
        hcoin = int(main.get('hcoin', 0))
        stamina = int(main.get('stamina', 0))
        if hcoin < STAMINA_COST_HCOIN:
            return 19, codec.field(1, 2), 2
        if stamina + STAMINA_GET_AMOUNT > STAMINA_SYSTEM_LIMIT:
            return 19, codec.field(1, 4), 4
        main['hcoin'] = hcoin - STAMINA_COST_HCOIN
        main['stamina'] = stamina + STAMINA_GET_AMOUNT
        from modules29 import daily
        daily.record_action(state, 18)
        presets_gm.replace_state(save, state)
    payload = (
        codec.field(1, 0)
        + codec.field(2, STAMINA_COST_HCOIN)
        + codec.field(3, STAMINA_GET_AMOUNT)
    )
    return 19, payload, 0


def skill_point_info(save, body, codec, catalog):
    """52 GetSkillPointExchangeInfoReq -> 53 GetSkillPointExchangeInfoRsp."""
    codec.decode(body)
    payload = (
        codec.field(1, 0)
        + codec.field(2, 9999)
        + codec.field(3, 9999)
        + codec.field(4, SKILL_POINT_COST_HCOIN)
        + codec.field(5, SKILL_POINT_GET_AMOUNT)
    )
    return 53, payload, 0


def skill_point_exchange(save, body, codec, catalog):
    """54 SkillPointExchangeReq -> 55 SkillPointExchangeRsp."""
    codec.decode(body)
    with save.lock:
        state = deepcopy(save.reload())
        main = state['main']
        hcoin = int(main.get('hcoin', 0))
        sp = int(main.get('skill_point', 0))
        sp_limit = resource_recovery.skill_point_limit(state)
        if sp >= sp_limit or sp + SKILL_POINT_GET_AMOUNT > presets_gm.UINT_MAX:
            return 55, codec.field(1, 4), 4
        if hcoin < SKILL_POINT_COST_HCOIN:
            return 55, codec.field(1, 2), 2
        main['hcoin'] = hcoin - SKILL_POINT_COST_HCOIN
        main['skill_point'] = sp + SKILL_POINT_GET_AMOUNT
        presets_gm.replace_state(save, state)
    payload = (
        codec.field(1, 0)
        + codec.field(2, SKILL_POINT_COST_HCOIN)
        + codec.field(3, SKILL_POINT_GET_AMOUNT)
    )
    return 55, payload, 0

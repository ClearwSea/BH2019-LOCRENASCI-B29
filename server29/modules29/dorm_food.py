"""Offline lunch schedule. JP 2.9 has eight comfort tiers but zero rewards."""
from bisect import bisect_right
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path

from modules29 import local_modes
from modules29.presets_gm import replace_state

RULES = json.loads((Path(__file__).resolve().parents[1] / 'fixtures/dorm_food29.json').read_bytes())


def reward(comfort):
    index = bisect_right(RULES['thresholds'], max(0, comfort)) - 1
    return RULES['stamina'][index]


def take(save, body, c, catalog):
    from modules29.home_full import dorm_comfort
    failure = 1632, c.field(1, 1), 1
    if body:
        return failure
    with save.lock:
        now = local_modes._now()
        stamp = int(now.timestamp())
        state = deepcopy(save.reload())
        dorm = state.setdefault('dormitory', {})
        last = dorm.get('last_take_dorm_daily_stamina_time', 0)
        if not 0 <= last <= 0xffffffff:
            return failure
        if last and local_modes.business_day(datetime.fromtimestamp(last, local_modes.ZONE)) >= local_modes.business_day(now):
            return 1632, c.field(1, 2) + c.field(2, last), 2
        total = dorm_comfort(state)
        stamina = state['main'].get('stamina', 0) + reward(total)
        if stamina > 0xffffffff:
            return failure
        state['main']['stamina'] = stamina
        dorm['last_take_dorm_daily_stamina_time'] = stamp
        replace_state(save, state)
    return 1632, c.field(1, 0) + c.field(2, stamp), 0

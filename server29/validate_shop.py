"""Validate shop catalog and persisted counters against extracted CN 2.9 rows."""
import argparse
import json
from pathlib import Path

from modules29.shop_supply import GOODS, MATERIALS, SHELF_TWO


def validate(path):
    state = json.loads(path.read_text(encoding='utf8'))
    rows = {**GOODS, **{row['ID']: row for row in SHELF_TWO}}
    for key, count in state.get('shop_purchases', {}).items():
        if not isinstance(key, str) or not key.isdecimal() or str(int(key)) != key:
            raise ValueError('invalid shop goods key')
        row = rows.get(int(key))
        if row is None or type(count) is not int or not 0 <= count <= row['MaxBuyTimes']:
            raise ValueError('invalid shop purchase count')
    for key, count in state.get('shop_refreshes', {}).items():
        if key != '2' or type(count) is not int or not 0 <= count <= 3:
            raise ValueError('invalid shop refresh count')
    if [row['ItemID'] for row in SHELF_TWO] != [1101, 1102] or not {1101,1102} <= MATERIALS.keys():
        raise ValueError('missing CN supply item evidence')
    print('Shop IDs and counters validated against CN 2.9 fixture; shelf and refresh policy local')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--save', required=True, type=Path)
    validate(parser.parse_args().save)


if __name__ == '__main__':
    main()

"""Read the local CN 2.9 tables without corrupting TextMap UTF-8.

The CAB and UnityPy are inputs, not copied into the repository. This module
does not generate a UI catalog: it exposes source rows for that generator.
"""
import struct
from pathlib import Path


def textmap_from_raw(raw):
    """Decode the TextMap MonoBehaviour's aligned Unity strings strictly."""
    position = 28

    def integer():
        nonlocal position
        if position + 4 > len(raw):
            raise ValueError("truncated TextMap integer")
        value, = struct.unpack_from('<i', raw, position)
        position += 4
        return value

    def string():
        nonlocal position
        length = integer()
        if length < 0 or position + length > len(raw):
            raise ValueError("invalid TextMap string length")
        value = raw[position:position + length].decode('utf-8', errors='strict')
        position = (position + length + 3) & ~3
        if position > len(raw):
            raise ValueError("truncated TextMap alignment")
        return value

    if string() != 'TextMap':
        raise ValueError('unexpected MonoBehaviour name')
    count = integer()
    if count < 0 or count > len(raw) // 8:
        raise ValueError('invalid TextMap entry count')
    result = {}
    for _ in range(count):
        key, value = string(), string()
        if key in result:
            raise ValueError(f'duplicate TextMap key: {key}')
        result[key] = value
    return result


def read_tables(cab, names):
    import UnityPy
    wanted = set(names)
    result = {}
    for obj in UnityPy.load(str(Path(cab))).objects:
        if obj.type.name != 'MonoBehaviour':
            continue
        name = obj.peek_name()
        if name not in wanted:
            continue
        if name in result:
            raise ValueError(f'duplicate table: {name}')
        result[name] = (textmap_from_raw(obj.get_raw_data()) if name == 'TextMap'
                        else obj.read_typetree()['itemList'])
    missing = wanted - result.keys()
    if missing:
        raise ValueError(f'missing tables: {sorted(missing)}')
    return result


def evolution_chains(rows):
    """Return chains in evolution order, rejecting ambiguous or broken links.

    This is the first normalization layer only; callers must still determine
    which chains represent officially obtainable items.
    """
    indexed = {row['ID']: row for row in rows}
    if len(indexed) != len(rows):
        raise ValueError('duplicate equipment ID')
    predecessor = {}
    for identity, row in indexed.items():
        target = row['evoID']
        if not target:
            continue
        if target not in indexed:
            raise ValueError(f'missing evolution target {target}')
        if target in predecessor:
            raise ValueError(f'ambiguous evolution predecessor {target}')
        predecessor[target] = identity
    visited = set()
    chains = []
    for root in sorted(indexed.keys() - predecessor.keys()):
        chain = []
        identity = root
        while identity:
            if identity in visited:
                raise ValueError(f'evolution cycle or merge at {identity}')
            visited.add(identity)
            chain.append(indexed[identity])
            identity = indexed[identity]['evoID']
        chains.append(chain)
    if len(visited) != len(indexed):
        raise ValueError('evolution cycle without root')
    return chains

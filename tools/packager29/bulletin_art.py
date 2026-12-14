"""Package supplied B29 artwork as JP 190 built-in event sprites."""
import copy
import hashlib
import struct
from zipfile import ZipFile

DATA = 'assets/bin/Data/'
TEMPLATE = '0286bec0357d11e994d70c9d92c83c72'
ART = {'bridge1':1000, 'bridge2':1000, 'announcement':774, 'update':774}
EXCEL = DATA+'r2a3-v2-excel.assets'
BOARD = DATA+'b6a4e8d9e68a14fb404ee662486600b5'


def fit_board(raw):
    """JP 190 BulletinBoardDialog. Reserve the full picture height in the scroll layout."""
    import UnityPy
    board, = UnityPy.load(raw).files.values()
    objects = board.objects
    changed = {}
    for key, name, height in ((114, 'Pics', 160), (120, 'Frame', 166)):
        obj = objects[key]
        tree = obj.read_typetree()
        if (objects[tree['m_GameObject']['m_PathID']].peek_name() != name
                or tree['m_SizeDelta']['y'] != height):
            raise ValueError('unexpected bulletin picture layout')
        tree['m_SizeDelta']['y'] = height + 35
        obj.save_typetree(tree)
        changed[key] = tree
    # uGUI components with stripped type trees. Only change the known fields.
    for key, length, offset, fmt, before, after in (
            (202, 60, 48, '<f', (166.,), (201.,)),  # LayoutElement preferredHeight
            (183, 236, 208, '<ii', (1, 0), (0, 1)),  # Simple image, preserveAspect
            (205, 72, 52, '<f', (0.,), (6.,))):  # body layout spacing
        buf = bytearray(objects[key].get_raw_data())
        if len(buf) != length or struct.unpack_from(fmt, buf, offset) != before:
            raise ValueError(f'unexpected bulletin component {key}')
        struct.pack_into(fmt, buf, offset, *after)
        changed[key] = bytes(buf)
        objects[key].set_raw_data(changed[key])
    result = board.save()
    check, = UnityPy.load(result).files.values()
    if check.objects.keys() != objects.keys() or any(
            (o.read_typetree() != changed[k] if k in (114, 120)
             else o.get_raw_data() != changed.get(k, objects[k].get_raw_data()))
            for k, o in check.objects.items()):
        raise ValueError('bulletin layout readback mismatch')
    return result


def startup_interval(raw):
    """Keep JP startup checks and suppress duplicate calls in the same landing."""
    import UnityPy
    table, = UnityPy.load(raw).files.values()
    obj, = (o for o in table.objects.values()
            if o.type.name=='MonoBehaviour' and o.peek_name()=='ConstValuesClient')
    tree = obj.read_typetree()
    row, = (x for x in tree['itemList'] if x['name']=='basicconfig_ShowBulletinIntervalSecond')
    if row['value'] != '10800' or row['type'] != 'int':
        raise ValueError('unexpected JP bulletin interval')
    row['value'] = '5'
    obj.save_typetree(tree)
    data = table.save()
    check, = UnityPy.load(data).files.values()
    if check.objects[obj.path_id].read_typetree()!=tree or any(
            check.objects[k].get_raw_data()!=v.get_raw_data()
            for k,v in table.objects.items() if k!=obj.path_id):
        raise ValueError('unexpected changes in JP client tables')
    return data


def sprites(apk, obb, stage, names, *, sizes=None, prefix='event/immediately/b29/'):
    import UnityPy

    def serialized(raw):
        result, = UnityPy.load(raw).files.values()
        return result

    with ZipFile(apk) as base, ZipFile(obb) as expansion:
        g = serialized(base.read(DATA+'globalgamemanagers'))
        template = (base if DATA+TEMPLATE in base.namelist() else expansion).read(DATA+TEMPLATE)
    resource = g.objects[13]
    table = resource.read_typetree()
    external = next(e for e in g.externals if e.path == 'globalgamemanagers.assets')
    result = {}
    for key in names:
        raw = (stage/(key+'.rgba')).read_bytes()
        width = ART[key] if sizes is None else sizes[key][0]
        height, extra = divmod(len(raw),4*width)
        if (extra or not 0 < height <= 1024 or (key.startswith('bridge') and height != 250)
                or (sizes is not None and sizes[key] != (width,height))):
            raise ValueError(key)
        obj = serialized(template)
        texture = obj.objects[1].read_typetree()
        sprite = obj.objects[2].read_typetree()
        texture.update(m_Name=key, m_Width=width, m_Height=height, m_CompleteImageSize=len(raw),
                       m_TextureFormat=4, m_MipCount=1)
        texture['image data'] = raw
        obj.objects[1].save_typetree(texture)
        sprite['m_Name'] = key
        render = sprite['m_RD']
        vertices = render['m_VertexData']
        if vertices['m_VertexCount'] != 4 or sprite['m_PixelsToUnits'] != 1:
            raise ValueError('expected JP full rectangle')
        for rect in (sprite['m_Rect'],render['textureRect']):
            rect.update(width=float(width),height=float(height))
        render['uvTransform'].update(y=width/2,w=height/2)
        vertices['m_DataSize'] = b''.join(struct.pack('<5f',x*width/498,y*height/98,z,u,v)
            for x,y,z,u,v in struct.iter_unpack('<5f',vertices['m_DataSize']))
        obj.objects[2].save_typetree(sprite)
        data = obj.save()
        test = serialized(data)
        if bytes(test.objects[1].read_typetree()['image data']) != raw:
            raise ValueError('texture roundtrip')
        alias = hashlib.sha256(key.encode()+data).hexdigest()[:32]
        path = prefix+key.lower()
        if any(k==path for k,_ in table['m_Container']) or any(e.path==alias for e in g.externals):
            raise ValueError('duplicate sprite '+key)
        ext = copy.copy(external)
        ext.path = alias
        g.externals.append(ext)
        for pid in (1,2):
            table['m_Container'].append((path,dict(m_FileID=len(g.externals),m_PathID=pid)))
        result[DATA+alias] = data
    resource.save_typetree(table)
    blob = g.save()
    if serialized(blob).objects[13].read_typetree()!=table:
        raise ValueError('resource registration roundtrip')
    result[DATA+'globalgamemanagers'] = blob
    return result

def native_touch(raw):
    """Apply the B24 head gains only to JP 190's existing direct-touch rows."""
    import UnityPy
    table, = UnityPy.load(raw).files.values()
    edited = {}
    for name in ('TouchData', 'TouchLevelData'):
        obj, = (o for o in table.objects.values()
                if o.type.name == 'MonoBehaviour' and o.peek_name() == name)
        tree = obj.read_typetree()
        rows = tree['itemList']
        if name == 'TouchData':
            expected = {group*10000 + level*100 + zone: level
                        for group in range(1, 7) for level in range(1, 6)
                        for zone in range(1, 10)}
            if len(rows) != len(expected) or {r['touchId']: r['level'] for r in rows} != expected:
                raise ValueError('unexpected JP touch regions')
            for row in rows:
                if row['level'] == 5:
                    row['point'] = 0
                elif row['touchId'] % 100 == 2:
                    row['point'] = (0, 300, 500, 1000, 3000)[row['level']]
        else:
            if [(r['level'], r['touchExp']) for r in rows] != list(enumerate(
                    (900, 2730, 6720, 16800, 33600), 1)):
                raise ValueError('unexpected JP touch levels')
            for row in rows:
                row['rate'] = 0.0
        edited[obj.path_id] = tree
        obj.save_typetree(tree)
    data = table.save()
    check, = UnityPy.load(data).files.values()
    if check.objects.keys() != table.objects.keys() or any(
            (o.read_typetree() != edited[k] if k in edited
             else o.get_raw_data() != table.objects[k].get_raw_data())
            for k, o in check.objects.items()):
        raise ValueError('unexpected changes in JP touch overlay')
    return data


def write_overlay(apk, obb, stage, output):
    """Generate a merge_members overlay from a localized, pre-R69 JP base."""
    import json
    assets = sprites(apk, obb, stage, ART)
    with ZipFile(apk) as z:
        assets[EXCEL] = native_touch(startup_interval(z.read(EXCEL)))
        assets[BOARD] = fit_board(z.read(BOARD))
    output.mkdir(parents=True, exist_ok=False)
    rows = []
    for member, raw in assets.items():
        name = member.removeprefix(DATA)
        (output/name).write_bytes(raw)
        rows.append(dict(member=member, path=name, sha256=hashlib.sha256(raw).hexdigest()))
    (output/'merge-manifest.json').write_text(json.dumps(rows, indent=2)+'\n', encoding='utf8')


if __name__ == '__main__':
    import argparse
    import sys
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('apk','obb','stage','output','unitypy-path'):
        parser.add_argument('--'+arg, required=True, type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.unitypy_path))
    write_overlay(args.apk, args.obb, args.stage, args.output)

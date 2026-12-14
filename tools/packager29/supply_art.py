"""Register the supplied banners as native built-in sprites. Keep source files unchanged."""
import json
from pathlib import Path
from bulletin_art import sprites

def overlay(apk,obb,stage):
    themes=json.loads((Path(__file__).resolve().parents[2]/'server29/fixtures/supply_themes.json').read_text('utf8'))
    sizes={}
    for k in themes:
        raw=(stage/(k+'.bgra')).read_bytes()
        if len(raw)!=1680*350*4:
            raise ValueError(k)
        data=bytearray(b''.join(raw[i:i+6720] for i in range(len(raw)-6720,-1,-6720)))
        data[::4],data[2::4]=data[2::4],data[::4]
        (stage/(k+'.rgba')).write_bytes(data)
        sizes[k]=(1680,350)
    from zipfile import ZipFile
    result=sprites(apk,obb,stage,themes,sizes=sizes,prefix='spriteoutput/b29supply/')
    with ZipFile(apk) as z:
        result[PREFAB]=fit_banners(z.read(PREFAB))
    return result

PREFAB='assets/bin/Data/10864fbd7f336d230bfb95164114d130'

def fit_banners(raw):
    """JP 190 uses an overscanned picture inside a mask for the old near-2:1 originals."""
    import UnityPy
    file,=UnityPy.load(raw).files.values()
    updated={}
    for ident,expected in ((3087,'Pic'),(3128,'Pic'),(2972,'SupplyImg'),(2993,'SupplyImg'),
                           (3032,'Outline'),(3249,'Outline')):
        obj=file.objects[ident]
        t=obj.read_typetree()
        if file.objects[t['m_GameObject']['m_PathID']].peek_name()!=expected:
            raise ValueError(ident)
        size=t['m_SizeDelta']
        if expected=='Pic':
            if abs(size['y']-162.08)>.01:raise ValueError(ident)
            size['y']=0.
        else:
            # At the reference wide layout 1092 x 202 becomes 1092 x 228.
            if size['y']!=(-398 if expected=='SupplyImg' else -394):raise ValueError(ident)
            size['y']+=26.
            t['m_AnchoredPosition']['y']+=13.
        obj.save_typetree(t)
        updated[ident]=t
    # The runtime AspectRatioFitter overrides the serialized rectangle at first layout.
    import struct
    for ident in (4594,4724):
        obj=file.objects[ident]
        data=obj.get_raw_data()
        if len(data)!=40 or data[-8:]!=struct.pack('<if',4,980/400):
            raise ValueError('unexpected banner fitter')
        obj.set_raw_data(data[:-8]+struct.pack('<if',3,1680/350))
    result=file.save()
    check,=UnityPy.load(result).files.values()
    for i,obj in check.objects.items():
        if i in (4594,4724):
            assert obj.get_raw_data()==file.objects[i].get_raw_data()[:-8]+struct.pack('<if',3,1680/350)
        elif i in updated:
            assert obj.read_typetree()==updated[i]
        else:
            assert obj.get_raw_data()==file.objects[i].get_raw_data()
    return result


def movie_alias(raw):
    """Keep the JP video key, route its player to an app-owned, verified local copy."""
    import UnityPy
    file,=UnityPy.load(raw).files.values()
    obj,=(o for o in file.objects.values() if o.peek_name()=='CgData')
    tree=obj.read_typetree()
    row,=(r for r in tree['itemList'] if r['CgExtraKey']=='2.9_Gacha')
    if row['CgID']!=43006 or row['CgPath']!='2.9_Gacha':
        raise ValueError('unexpected JP gacha movie')
    row['CgPath']='B29_ActiveGacha'
    obj.save_typetree(tree)
    result=file.save()
    check,=UnityPy.load(result).files.values()
    assert check.objects[obj.path_id].read_typetree()==tree
    for i,o in file.objects.items():
        if i!=obj.path_id:
            assert o.get_raw_data()==check.objects[i].get_raw_data()
    return result

def fit_video_preview(raw):
    """The loading still is horizontal. The native CG surface keeps its own layout."""
    import UnityPy,struct
    f,=UnityPy.load(raw).files.values()
    obj=f.objects[5230]
    src=obj.get_raw_data()
    if len(src)!=40 or src[-8:]!=bytes.fromhex('0400000048dc913f'):
        raise ValueError('JP video preview fitter')
    expected=src[:-8]+struct.pack('<if',3,1680/350)
    obj.set_raw_data(expected)
    result=f.save()
    check,=UnityPy.load(result).files.values()
    for i,o in f.objects.items():
        assert check.objects[i].get_raw_data()==(expected if i==5230 else o.get_raw_data())
    return result



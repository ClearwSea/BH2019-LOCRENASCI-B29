"""R35 local override for the unpatched 2.9 Dirac tower jump pair."""
import hashlib
from pathlib import Path

CONFIG = 'NewOpenWorld_OWEndless_Config.lua'
SOURCE_SHA = 'd24a4a59c439aaf219115b05172bd574fd72dff518967532bc115851e9d98da0'
CALL = 'jump_interact["create_static_jumpPointsPair"]("Jump03", nil, true, 60, 0, 3, 3)'


def patch_script(original):
    if hashlib.sha256(original.encode('utf8')).hexdigest() != SOURCE_SHA:
        raise ValueError('Tower config changed. Review the upstream Jump03 implementation first.')
    if original.count(CALL) != 1 or CALL not in original.split('elseif (owName == "OW_Endless_Tower_04") then')[-1]:
        raise ValueError('Unexpected tower Jump03 registration')
    override = Path(__file__).with_name('tower_jump03.lua').read_text(encoding='utf8')
    return original.replace(CALL, override)


def patch_tower(sf):
    obj, = [o for o in sf.objects.values() if o.type.name == 'TextAsset' and o.peek_name() == CONFIG]
    row = obj.read_typetree()
    row['m_Script'] = patch_script(row['m_Script'])
    obj.save_typetree(row)

import dev_paths29
from pathlib import Path
import json

source_dir = dev_paths29.WORK / 'bh3-2019-dyn-check/proto'
dest_dir = dev_paths29.WORK / 'bh3-2019-build/p10a/server-ow-endless'
dest_dir.mkdir(parents=True, exist_ok=True)

TARGET_TYPES = {
    # Shared Endless
    'EndlessAvatarHp',
    'EndlessStatus',
    'EndlessWarInfo',
    'EndlessWarInfoNotify',
    'GetEndlessStatusReq',
    'GetEndlessStatusRsp',
    'SelectEndlessTypeReq',
    'SelectEndlessTypeRsp',
    'TakeEndlessBaseRewardReq',
    'TakeEndlessBaseRewardRsp',
    'GetLastEndlessRewardDataReq',
    'GetLastEndlessRewardDataRsp',
    'GetEndlessAvatarHpReq',
    'GetEndlessAvatarHpRsp',
    # OpenworldEndless Req/Rsp/Notify
    'GetOpenworldEndlessDataReq',
    'GetOpenworldEndlessDataRsp',
    'OpenworldEndlessItemUpdateNotify',
    'UseOpenworldEndlessItemReq',
    'UseOpenworldEndlessItemRsp',
    'FinishOpenworldEndlessMonsterGroupReq',
    'FinishOpenworldEndlessMonsterGroupRsp',
    'GetOpenworldEndlessStageInnerDataReq',
    'GetOpenworldEndlessStageInnerDataRsp',
    'TriggerOpenworldEndlessTrapReq',
    'TriggerOpenworldEndlessTrapRsp',
    'FinishOpenworldEndlessInvasionMonsterReq',
    'FinishOpenworldEndlessInvasionMonsterRsp',
    'ReportOpenworldEndlessDataReq',
    'ReportOpenworldEndlessDataRsp',
    'OpenworldEndlessBattleBeginReq',
    'OpenworldEndlessBattleBeginRsp',
    'OpenworldEndlessBattleEndReq',
    'OpenworldEndlessBattleEndRsp',
    'OpenworldEndlessWarInfoNotify',
    'GetOpenworldEndlessPlayerWarInfoReq',
    'GetOpenworldEndlessPlayerWarInfoRsp',
    'OpenworldEndlessPlayerUpdateNotify',
    'GetOpenworldEndlessTopGroupReq',
    'GetOpenworldEndlessTopGroupRsp',
    'SetOpenworldEndlessMonsterGroupProgressReq',
    'SetOpenworldEndlessMonsterGroupProgressRsp',
    'OpenworldEndlessChangeAvatarReq',
    'OpenworldEndlessChangeAvatarRsp',
    # OpenworldEndless Data Structs & Enums
    'OpenworldEndlessBattle',
    'OpenworldEndlessDataType',
    'OpenworldEndlessInvasionBuffConditionType',
    'OpenworldEndlessItem',
    'OpenworldEndlessItemType',
    'OpenworldEndlessMonsterGroup',
    'OpenworldEndlessPlayer',
    'OpenworldEndlessPlayerInvasionData',
    'OpenworldEndlessReprotBattle',
    'OpenworldEndlessReprotInvasion',
    'OpenworldEndlessTrap',
    'OpenworldEndlessWarInfo',
    # Also check EndlessType / EndlessSinType / EndlessGroupLevel enums if present
    'EndlessType',
    'EndlessSinType',
    'EndlessAvatar',
    'StageInnerAvatarData',
    'OpenworldInvasionItem',
}

src = dev_paths29.schema_source(source_dir, dest_dir)
src = src.replace(
    "target={a+b for a in base for b in ('Req','Rsp')}",
    'target=' + repr(TARGET_TYPES)
)
prefix = src.split('out={}')[0]
exec(src)
for fname in ['attributes.py', 'managed_type_extract.py', 'enum_extract.py']:
    code = (source_dir / fname).read_text(encoding='utf8')
    code = code.replace(code.splitlines()[0], prefix)
    exec(code)

schema = json.loads((dest_dir / 'v29_login_bridge_schema.json').read_text(encoding='utf8'))
schema['source'] = 'JP 2.9 APK metadata and ARMv7 ProtoMemberAttribute (OpenworldEndless full wire evidence)'
for msg_name, message in list(schema['messages'].items()):
    message.pop('methods', None)
    if message.get('status') == 'NOT_FOUND_EXACT_NAME':
        continue
    # Keep tagged fields (and for enums, keep all enum value fields if tag is None)
    tagged = [f for f in message['fields'] if f.get('tag') is not None]
    if tagged:
        message['fields'] = tagged

out_path = Path(__file__).with_name('fixtures').joinpath('ow_endless_wire_evidence.json')
out_path.write_text(json.dumps(schema, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
print(f'Wrote {out_path} ({len(schema["messages"])} types)')

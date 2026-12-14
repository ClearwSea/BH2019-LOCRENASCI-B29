import dev_paths29
from pathlib import Path
source_dir=dev_paths29.WORK / 'bh3-2019-dyn-check/proto'
dest_dir=dev_paths29.WORK / 'bh3-2019-build/p10a/server-c'
src = dev_paths29.schema_source(source_dir, dest_dir)
src=src.replace("target={a+b for a in base for b in ('Req','Rsp')}","target={'GetExtraStoryActivityActReq','GetExtraStoryActivityActRsp','UserRankData','RankShowData','ChallengeModeArea','GetExBossRankReq','GetExBossRankRsp','GetExtraStoryChallengeModeDataReq','GetExtraStoryChallengeModeDataRsp','EndlessPlayerData','PlayerFriendBriefData','EndlessStatus','GetEndlessStatusReq','GetEndlessStatusRsp','WorldMapData','WeekDayActivity','ExtraStoryChapter','ExtraStoryArea','ExtraStoryAct','ExBossInfo','ExBossIdInfo','GetEndlessDataReq','GetEndlessDataRsp','GetOpenworldEndlessDataReq','GetOpenworldEndlessDataRsp','GetExBossScheduleReq','GetExBossScheduleRsp','GetExBossInfoReq','GetExBossInfoRsp'}")
prefix=src.split('out={}')[0]
exec(src)
for fname in ['attributes.py','managed_type_extract.py','enum_extract.py']:
 code=(source_dir/fname).read_text(encoding='utf8')
 code=code.replace(code.splitlines()[0],prefix)
 exec(code)




# Keep only fields and their evidence in the runtime projection.
import json
schema = json.loads((dest_dir / 'v29_login_bridge_schema.json').read_text(encoding='utf8'))
schema['source'] = 'JP 2.9 APK metadata and ARMv7 ProtoMemberAttribute; runtime behavior OPEN'
for message in schema['messages'].values():
    message.pop('methods', None)
    message['fields'] = [f for f in message['fields'] if f.get('tag') is not None]
Path(__file__).with_name('fixtures').joinpath('entry_wire_evidence.json').write_text(
    json.dumps(schema, ensure_ascii=False, indent=2) + '\n', encoding='utf8')












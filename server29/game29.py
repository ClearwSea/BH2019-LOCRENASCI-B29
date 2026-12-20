"""Local-only 2.9 dispatch and TCP probe. Captures include authentication data."""
import select
import time
import argparse, datetime, json, os, socket, socketserver, threading, uuid
from contextlib import ExitStack
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from handshake29 import GMHTTP, HTTP, LOOPBACK
from save29 import Save

import frame29
from modules29 import core_login, daily, endless, ow_endless, init_compat, router, story_missions, unity_cache

LIMIT=4*1024*1024
HTTP_PORT = 32989
TCP_PORT = 32961
GM_PORT = 32981
NAMES={24:'GetAvatarDataReq',25:'GetAvatarDataRsp',26:'GetEquipmentDataReq',27:'GetEquipmentDataRsp',41:'GetStageDataReq',42:'GetStageDataRsp',47:'GetAvatarTeamDataReq',48:'GetAvatarTeamDataRsp',127:'GetFinishGuideDataReq',128:'GetFinishGuideDataRsp',129:'FinishGuideReportReq',130:'FinishGuideReportRsp',1:'KeepAliveNotify',4:'GetPlayerTokenReq',5:'GetPlayerTokenRsp',6:'PlayerLoginReq',7:'PlayerLoginRsp',10:'GetMainDataReq',11:'GetMainDataRsp'}
SCHEMA=Path(__file__).resolve().parent / 'schema29_r2b2.json'
if SCHEMA.exists():
    for _name,_message in json.loads(SCHEMA.read_text(encoding='utf8'))['messages'].items():
        if isinstance(_message.get('cmd_id'),int): NAMES[_message['cmd_id']]=_name

# IDs confirmed in the 2.9 JP CmdId table; these messages are outside the
# original login-bridge schema and otherwise appear as UNKNOWN in TCP logs.
NAMES[149] = 'GetEndlessAvatarHpReq'
NAMES[150] = 'GetEndlessAvatarHpRsp'
NAMES[151] = 'EndlessPlayerDataUpdateNotify'
NAMES.update({139: 'GetEndlessDataReq', 140: 'GetEndlessDataRsp',
              233: 'GetExtraStoryActivityActReq', 234: 'GetExtraStoryActivityActRsp',
              447: 'GetWareHouseDataReq', 448: 'GetWareHouseDataRsp',
              235: 'GetExtraStoryAchieveDataReq', 236: 'GetExtraStoryAchieveDataRsp',
              237: 'GetExtraStoryAchieveRewardReq', 238: 'GetExtraStoryAchieveRewardRsp',
              259: 'ExchangeWeekDayActivityTimesReq', 260: 'ExchangeWeekDayActivityTimesRsp',
              602: 'GetExtraStoryChallengeModeDataReq', 603: 'GetExtraStoryChallengeModeDataRsp',
              604: 'ResetExtraStoryChallengeModeReq', 605: 'ResetExtraStoryChallengeModeRsp',
              608: 'GetExBossScheduleReq', 609: 'GetExBossScheduleRsp',
              610: 'GetExBossInfoReq', 611: 'GetExBossInfoRsp',
              627: 'GetExBossRankReq', 628: 'GetExBossRankRsp',
              629: 'ExBossStageBeginReq', 630: 'ExBossStageBeginRsp',
              631: 'ExBossStageEndReq', 632: 'ExBossStageEndRsp',
              633: 'TakeExBossScoreRewardNotify',
              634: 'OpenWeekDayActivityReq', 635: 'OpenWeekDayActivityRsp',
              664: 'TakeDailyCompensationRewardReq', 665: 'TakeDailyCompensationRewardRsp',
              72: 'GetPlayerDetailDataReq', 73: 'GetPlayerDetailDataRsp',
              582: 'ChangePlayerCardReq', 583: 'ChangePlayerCardRsp',
              590: 'GetOtherPlayerCardDataReq', 591: 'GetOtherPlayerCardDataRsp',
              764: 'GetOtherMasterPupilReq', 765: 'GetOtherMasterPupilRsp',
              1771: 'GetSnsShowDataReq', 1772: 'GetSnsShowDataRsp',
              1776: 'UpdateClientSettingReq',
              1778: 'GetOtherPlayerClientSettingReq', 1779: 'GetOtherPlayerClientSettingRsp',
              907: 'TakeExtraStoryChallengeModeChapterRewardReq', 908: 'TakeExtraStoryChallengeModeChapterRewardRsp',
              909: 'GetAvatarBindEquipInChallengeModeReq', 910: 'GetAvatarBindEquipInChallengeModeRsp',
              936: 'TakeExtraStoryLineStoryFinishRewardReq', 937: 'TakeExtraStoryLineStoryFinishRewardRsp',
              1101: 'CheckExtraStoryLockedAvatarBindEquipReq', 1102: 'CheckExtraStoryLockedAvatarBindEquipRsp',
              1103: 'SwitchExtraStoryLockedAvatarBindEquipReq', 1104: 'SwitchExtraStoryLockedAvatarBindEquipRsp',
              1219: 'TakeWeekDayActivityReturnCoinReq', 1220: 'TakeWeekDayActivityReturnCoinRsp',
              1224: 'SwitchExtraStoryLineEnhanceReq', 1225: 'SwitchExtraStoryLineEnhanceRsp',
              1251: 'GetOpenworldEndlessDataReq', 1252: 'GetOpenworldEndlessDataRsp',
              1253: 'OpenworldEndlessItemUpdateNotify',
              1254: 'UseOpenworldEndlessItemReq', 1255: 'UseOpenworldEndlessItemRsp',
              1256: 'FinishOpenworldEndlessMonsterGroupReq', 1257: 'FinishOpenworldEndlessMonsterGroupRsp',
              1258: 'GetOpenworldEndlessStageInnerDataReq', 1259: 'GetOpenworldEndlessStageInnerDataRsp',
              1260: 'TriggerOpenworldEndlessTrapReq', 1261: 'TriggerOpenworldEndlessTrapRsp',
              1262: 'FinishOpenworldEndlessInvasionMonsterReq', 1263: 'FinishOpenworldEndlessInvasionMonsterRsp',
              1264: 'GetEndlessStatusReq', 1265: 'GetEndlessStatusRsp',
              1266: 'ReportOpenworldEndlessDataReq', 1267: 'ReportOpenworldEndlessDataRsp',
              1268: 'SelectEndlessTypeReq', 1269: 'SelectEndlessTypeRsp',
              1270: 'OpenworldEndlessBattleBeginReq', 1271: 'OpenworldEndlessBattleBeginRsp',
              1272: 'OpenworldEndlessBattleEndReq', 1273: 'OpenworldEndlessBattleEndRsp',
              1274: 'OpenworldEndlessWarInfoNotify',
              1275: 'GetOpenworldEndlessPlayerWarInfoReq', 1276: 'GetOpenworldEndlessPlayerWarInfoRsp',
              1277: 'OpenworldEndlessPlayerUpdateNotify',
              1278: 'GetOpenworldEndlessTopGroupReq', 1279: 'GetOpenworldEndlessTopGroupRsp',
              1280: 'SetOpenworldEndlessMonsterGroupProgressReq', 1281: 'SetOpenworldEndlessMonsterGroupProgressRsp',
              1282: 'OpenworldEndlessChangeAvatarReq', 1283: 'OpenworldEndlessChangeAvatarRsp'})


# JP 2.9 CmdId and Rsp.retcode verified from the client metadata. These
# requests have no local transaction yet. Never claim success or drop them.
CLOSED_CODES = {1604:4, 1608:4, 1612:2, 1614:2, 1616:2, 1618:2}
UNAVAILABLE_ACTIONS = {
    1604: "UnlockDungeonsEntrance", 1608: "UnlockDungeons", 1612: "DungeonsForge",
    1614: "TakeDungeonsWeeklyReward", 1616: "GetDungeonsStageRank", 1618: "DungeonsMirrorRecovery",
    1664: "TakeReclaimLevelReward", 1666: "SetReclaimAvatarTeam", 1670: "GetReclaimRank",
    1672: "ReclaimGacha", 1674: "ChooseReclaimGacha", 1676: "UseReclaimItem",
    273: "GetIslandVisitRecord", 733: "GetOtherDormData", 739: "LikeDorm",
    324: "LevelUpStigmataTitle", 326: "EvoStigmataTitle",
    328: "InheritStigmataTitle", 330: "ResetStigmataTitle",
    870: "ExtractEquipment", 872: "ReforgeEquipment",
    1668: "DressReclaimEquipment",
}
NAMES.update({332:"PromoteStigmataRuneReq",333:"PromoteStigmataRuneRsp"})
NAMES.update({1955:"GetEquipmentForgeDataReq",1956:"GetEquipmentForgeDataRsp",1957:"ForgeEquipmentReq",1958:"ForgeEquipmentRsp"})
NAMES.update({251: "UseMaterialReq", 252: "UseMaterialRsp"})
for _cid, _base in UNAVAILABLE_ACTIONS.items():
    NAMES[_cid] = _base + "Req"
    NAMES[_cid + 1] = _base + "Rsp"

# Only paired requests whose response requires just a retcode.
TRANSACTION_REQUESTS = frozenset((
    31, 33, 37, 39, 50, 74, 106, 114, 179, 185, 237, 288, 558, 907, 936, 191, 193, 195, 251, 332, 1957, 1643, 1650,
    156, 158, 160, 162, 164, 166, 168, 171, 173, 175, 177, 181, 183, 209, 221, 241, 243, 358,
    701, 703, 705, 707, 709, 711, 713, 715, 717, 719, 721, 723, 725, 727, 729, 731,
    735, 737, 741, 780, 1109, 1111, 1205, 1207, 1209, 1629, 1631, 1633,
))


def varint(n):
    if n < 0: n &= (1<<64)-1
    out=bytearray()
    while n>=128: out.append((n&127)|128); n>>=7
    out.append(n); return bytes(out)

def field(tag,value):
    if isinstance(value,str): value=value.encode('utf8')
    if isinstance(value,bytes): return varint((tag<<3)|2)+varint(len(value))+value
    return varint(tag<<3)+varint(int(value))

def decode(body):
    def number(pos):
        n=0; shift=0
        while True:
            if pos>=len(body) or shift>63: raise ValueError('invalid varint')
            b=body[pos]; pos+=1; n|=(b&127)<<shift
            if not b&128: return n,pos
            shift+=7
    result={}; pos=0
    while pos<len(body):
        key,pos=number(pos); tag=key>>3; wire=key&7
        if not tag: raise ValueError('zero protobuf tag')
        if wire==0: value,pos=number(pos)
        elif wire==2:
            length,pos=number(pos); end=pos+length
            if end>len(body): raise ValueError('truncated protobuf')
            value=body[pos:end]; pos=end
        else: raise ValueError(f'unsupported wire type {wire}')
        result.setdefault(tag,[]).append(value)
    return result

def numeric_list(req,tag):
    result=[]
    for value in req.get(tag,[]):
        if isinstance(value,int): result.append(value); continue
        pos=0
        while pos<len(value):
            number=0; shift=0
            while True:
                if pos>=len(value) or shift>63: raise ValueError('invalid packed varint')
                b=value[pos]; pos+=1; number|=(b&127)<<shift
                if not b&128: break
                shift+=7
            result.append(number)
    return result

def encode_record(row, tags):
    return b''.join(field(tag,row[name]) for name,tag in tags.items() if name in row)

CODEC = SimpleNamespace(decode=decode, field=field, numeric_list=numeric_list,
                        encode_record=encode_record)
ALL_AVATARS = field(1, 0)
ALL_EQUIPMENT = b"".join(field(tag, 0) for tag in (1, 2, 3))


def recruitment_order(packets):
    """Resolve new or replaced gear before Unity builds the avatar's stats."""
    ordered = list(packets)
    for i in range(1, len(ordered)):
        if ordered[i - 1][0] == 25 and ordered[i][0] == 27:
            ordered[i - 1], ordered[i] = ordered[i], ordered[i - 1]
    return tuple(ordered)


def switch_mail_cache(save, external):
    """Unity merges mail_backup/<uid> with the server inbox. Offline saves reuse uid 1."""
    uid = str(int(save.data['uid']))
    key = save.mail_cache_key()
    marker = save.path.parent.parent / ('mail-owner-' + uid)
    previous = marker.read_text('ascii') if marker.exists() else ''
    active = external / 'mail_backup' / uid
    parked = external / 'mail_archives' / uid
    if previous != key:
        if active.exists():
            # Pre-upgrade read receipts have no provable owner. Keep them apart.
            old = previous if len(previous) == 32 and all(x in '0123456789abcdef' for x in previous) else 'legacy'
            parked.mkdir(parents=True, exist_ok=True)
            target = parked / old
            if target.exists():
                target = parked / (old + '-' + uuid.uuid4().hex)
            active.rename(target)
        tmp = marker.with_suffix('.tmp')
        tmp.write_text(key, encoding='ascii')
        tmp.replace(marker)
    if not active.exists() and (parked / key).is_dir():
        active.parent.mkdir(parents=True, exist_ok=True)
        (parked / key).rename(active)
    unity_cache.park_stale_receipts(active, parked, save.data)
    return previous != key


class Context:
    def __init__(self,output,save):
        self.output=Path(output); self.output.mkdir(parents=True,exist_ok=True)
        self.save=Save(save); self.lock=threading.Lock()
        self._live_lock=threading.Lock(); self._live_sessions={}
        fixtures = Path(__file__).resolve().parent / 'fixtures'
        self.catalog = json.loads((fixtures / 'p1_catalog.json').read_text(encoding='utf8'))
        drop_rows = json.loads((fixtures / 'stage_drop_display.json').read_text(encoding='utf8'))['rows']
        self.catalog['stage_drop_display'] = {stage: (display, first) for stage, display, first in drop_rows}
        self.catalog['growth'] = json.loads((fixtures / 'growth_catalog.json').read_text(encoding='utf8'))
        self.catalog['supply_unlock'] = json.loads((fixtures / 'supply_unlock.json').read_text(encoding='utf8'))
    def register_session(self, ident, sock, send_lock, rawout, client_version):
        with self.save.lock, self._live_lock:
            if not self._live_sessions:
                # After an interrupted client returns to the bridge, the first
                # valid begin can resume the old fight or abandon it for another.
                active = self.save.reload().get('stage_runtime', {}).get('active') or {}
                self.save.interrupted_stage = active.get('begin_response')
            self._live_sessions[ident] = {
                'sock': sock, 'lock': send_lock, 'rawout': rawout,
                'client_version': int(client_version),
            }
    def unregister_session(self, ident):
        with self._live_lock:
            self._live_sessions.pop(ident, None)
    def has_live_sessions(self):
        with self._live_lock:
            return bool(self._live_sessions)
    def push_live(self, packets):
        """Push protocol responses/notifications to all active logged-in TCP clients."""
        if not packets:
            return 0
        with self._live_lock:
            sessions = list(self._live_sessions.items())
        if not sessions:
            return 0
        with self.save.lock:
            uid = int(self.save.reload().get('uid', 0))
        pushed = 0
        dead = []
        for ident, sess in sessions:
            try:
                with sess['lock']:
                    for out_cmd, out_body, out_rc in packets:
                        out = frame29.pack(out_cmd, out_body, client_version=sess['client_version'], uid=uid)
                        sess['sock'].sendall(out)
                        if sess['rawout'] is not None:
                            try:
                                sess['rawout'].write(out)
                            except (OSError, ValueError):
                                # A disconnected peer may have already closed its trace.
                                # The socket write succeeded and other peers still need the batch.
                                pass
                        self.log('tcp.jsonl', event='gm_push', direction='out', connection=ident,
                                 cmd=out_cmd, name=NAMES.get(out_cmd, 'UNKNOWN'),
                                 body_length=len(out_body), retcode=out_rc)
                pushed += 1
            except OSError:
                dead.append(ident)
        if dead:
            with self._live_lock:
                for ident in dead:
                    self._live_sessions.pop(ident, None)
        return pushed
    def log(self,filename,**entry):
        entry={'time':datetime.datetime.now().astimezone().isoformat(),**entry}
        with self.lock, (self.output/filename).open('a',encoding='utf8') as f:
            f.write(json.dumps(entry,ensure_ascii=False)+'\n'); f.flush()


class StartupConfirmation:
    """Confirm a pending compatibility prompt only after a stable login."""
    def __init__(self, account):
        self.token = None
        path = Path(account)
        if path.name != 'account.json' or path.parent.name != 'save':
            return
        self.root = path.parent.parent
        try:
            value = (self.root / 'abi.pending').read_text('ascii')
            if str(uuid.UUID(value)) == value:
                self.token = value
        except (OSError, ValueError):
            return
        self.seen = set()
        self.ready = None

    def sent(self, command, rc):
        if not self.token:
            return
        if command == 7:
            self.ready = None
            self.seen.clear()
        elif command in (11, 63) and rc == 0:
            self.seen.add(command)
            if len(self.seen) == 2 and self.ready is None:
                self.ready = time.monotonic()
        elif command == 1 and self.ready is not None and time.monotonic() - self.ready >= 10:
            try:
                if (self.root / 'abi.pending').read_text('ascii') == self.token:
                    (self.root / 'abi.live').write_text(self.token, 'ascii')
            except (OSError, ValueError):
                return
            self.token = None


def abyss_payout_updates(save):
    return (core_login.main_data(save, b"", CODEC),
            core_login.equipment_data(save, ALL_EQUIPMENT, CODEC),
            init_compat.medal_data(save, CODEC))


def refresh_abyss_period(ctx, advertised):
    """Publish the chooser before a cached ranking can consume a new period."""
    with ctx.save.lock:
        state = ctx.save.reload()
        if not endless.period_changed(state, advertised):
            return (), None
        previous = state.get('endless_runtime', {}).get('current_mode')
        paid = state.get('abyss_paid_period')
        status = endless.status(ctx.save, b'', CODEC, ctx.catalog)
        if status[2]:
            return (status,), None
        packets = (status,)
        rt = ctx.save.data['endless_runtime']
        if paid != ctx.save.data.get('abyss_paid_period'):
            packets += abyss_payout_updates(ctx.save)
        return packets, previous if not rt.get('current_mode') else None


class TCP(socketserver.BaseRequestHandler):
    def handle(self):
        visited_abyss = False
        sea_board = False
        ctx=self.server.context; ident=uuid.uuid4().hex; buf=b''; authed=False; logged=False
        paired_board = None
        advertised_period = stale_board = None
        confirmation = StartupConfirmation(ctx.save.path)
        has_mission_snapshot = False
        has_roster = False
        mail_count = None
        send_lock = threading.Lock()
        ctx.log('tcp.jsonl',event='connect',connection=ident,peer=self.client_address)
        try:
            with (ctx.output/f'tcp-{ident}-in.bin').open('wb',buffering=0) as rawin, (ctx.output/f'tcp-{ident}-out.bin').open('wb',buffering=0) as rawout:
                while True:
                    chunk=self.request.recv(65536)
                    if not chunk: break
                    rawin.write(chunk); buf+=chunk
                    while len(buf)>=frame29.HEADER.size:
                        h=dict(zip(frame29.FIELDS,frame29.HEADER.unpack_from(buf)))
                        if h['magic']!=frame29.HEAD or h['body_length']>LIMIT: raise ValueError('invalid magic or oversized frame')
                        size=frame29.HEADER.size+h['body_length']+4
                        if len(buf)<size: break
                        packet=buf[:size]; buf=buf[size:]; parsed=next(frame29.parse(packet)); body=bytes.fromhex(parsed['body_hex']); cmd=h['cmd']
                        sigstatus=parsed['signature_status']
                        ctx.log('tcp.jsonl',event='packet',direction='in',connection=ident,cmd=cmd,name=NAMES.get(cmd,'UNKNOWN'),body_length=len(body),signature_status=sigstatus,computed_signature=parsed.get('computed_signature'),sign_type=h['sign_type'],retcode=None,raw_hex=packet.hex())
                        if sigstatus!='VALID': raise ValueError('invalid or unsupported signature')
                        updates = ()
                        # A full roster request starts Unity's live avatar cache.
                        # Explicit fragment unlocks also need the gear-first order
                        # when reconnecting with an already open character screen.
                        owned_before = ({a['id'] for a in ctx.save.data['avatars'] if a.get('star')}
                                        if has_roster or cmd == 29 else None)
                        rollover = ()
                        if logged and not body and (cmd in (139, 1251) or (
                                cmd == 1 and (visited_abyss or advertised_period))):
                            snapshots = ctx.save.data.get('local_snapshots', {})
                            if not {'endless_status', 'endless_data', 'openworld_endless_data'} & snapshots.keys():
                                rollover, old_board = refresh_abyss_period(ctx, advertised_period)
                                if rollover:
                                    visited_abyss = sea_board = False
                                    if not rollover[0][2]:
                                        advertised_period = ctx.save.data['endless_runtime']['begin']
                                        stale_board = old_board
                        watch_war = logged and (cmd in (141, 143, 147) or (cmd == 1 and visited_abyss))
                        if cmd in (139, 513, 515, 1258, 1270):
                            sea_board = False
                        watch_sea = logged and (cmd in (1254, 1256, 1262, 1266) or (cmd == 1 and visited_abyss))
                        if watch_sea:
                            sea_before = ctx.save.reload().get('ow_endless_runtime', {}).get('sea_seq', 0)
                        if watch_war:
                            war_before = ctx.save.reload().get('endless_runtime', {}).get('war_sequence', 0)
                        story_before = None
                        level_before = ctx.save.data['main']['level']
                        story_line = None
                        if has_mission_snapshot and cmd in (86, 123, 156, 237, 558, 907, 936):
                            story_before = story_missions.projection(ctx.save.reload())
                        if cmd in (1264, 145):
                            paid_before = ctx.save.reload().get('abyss_paid_period')
                        choice_changed = False
                        signin_delivered = False
                        if cmd==1 and not body:
                            if logged and visited_abyss:
                                endless.heartbeat(ctx.save, ident, int(time.time()))
                            response=1; reply=b''; rc=None
                        elif cmd == 4:
                            response, reply, rc = core_login.token(ctx.save, body, CODEC)
                            authed = rc == 0
                        elif cmd == 6 and authed:
                            has_roster = False
                            response, reply, rc = core_login.login(ctx.save, body, CODEC)
                            logged = rc == 0
                            if logged:
                                from modules29 import newbie
                                try:
                                    newbie.touch_login(ctx.save)
                                except (OSError, ValueError) as exc:
                                    ctx.log('tcp.jsonl', event='error', connection=ident, cmd=cmd,
                                            operation='record newbie login', error=repr(exc))
                                try:
                                    daily.retry_signin_pending(ctx.save, CODEC, ctx.catalog)
                                except (OSError, ValueError) as exc:
                                    ctx.log('tcp.jsonl', event='error', connection=ident, cmd=cmd,
                                            operation='retry sign-in rewards', error=repr(exc))
                                ctx.register_session(ident, self.request, send_lock, rawout, h['client_version'])
                        elif logged and cmd in core_login.SNAPSHOTS:
                            response, reply, rc = core_login.SNAPSHOTS[cmd](ctx.save, body, CODEC)
                            if cmd == 24 and rc == 0 and 0 in numeric_list(decode(body), 1):
                                has_roster = True
                        elif logged and cmd in (139, 1251) and not body and not (
                            {'endless_data', 'openworld_endless_data'} & ctx.save.reload().get('local_snapshots', {}).keys()
                        ):
                            # Both 139,1251 and 1251,139 are JP menu previews. Only
                            # consume the paired flag for the very next frame.
                            mode = 1 if cmd == 139 else 2
                            preview = cmd == paired_board
                            paired_board = None
                            if not preview:
                                while len(buf) < frame29.HEADER.size and select.select([self.request], [], [], 0.35)[0]:
                                    more = self.request.recv(65536)
                                    if not more:
                                        break
                                    rawin.write(more)
                                    buf += more
                                if len(buf) >= frame29.HEADER.size:
                                    other = frame29.HEADER.unpack_from(buf)[8]
                                    if other == (1251 if cmd == 139 else 139):
                                        paired_board = other
                                        preview = True
                            with ctx.save.lock:
                                previous = ctx.save.reload().get('endless_runtime', {}).get('current_mode')
                                # One unpaired refresh may be sent by the previous
                                # screen even after the heartbeat delivered 1265.
                                preview = preview or (not previous and stale_board == mode)
                                stale_board = None
                                if rollover and rollover[0][2]:
                                    response, reply, rc = cmd + 1, field(1, 1), 1
                                else:
                                    response, reply, rc = endless.enter(ctx.save, mode, CODEC, ctx.catalog,
                                                                      preview=preview)
                                if not preview and rc == 0:
                                    visited_abyss = True
                                    sea_board = cmd == 1251
                                choice_changed = not preview and not previous and rc == 0
                                advertised_period = ctx.save.data.get('endless_runtime', {}).get('begin')
                                updates = rollover
                        elif logged and cmd in init_compat.COMMANDS:
                            def note_open(reason):
                                ctx.log('tcp.jsonl', event='open', connection=ident, cmd=cmd, reason=reason)

                            result = init_compat.dispatch(cmd, ctx.save, body, CODEC, note_open, ctx.catalog)
                            if result is None:
                                continue
                            response, reply, rc = result
                        elif logged and cmd == 1776:
                            # JP waits for GetClientSettingRsp after UpdateClientSettingReq.
                            if router.NOTIFICATIONS[cmd](ctx.save, body, CODEC, ctx.catalog):
                                response, reply, rc = init_compat.settings(ctx.save, {1:decode(body)[1]}, CODEC, None)
                            else:
                                response, reply, rc = 1777, CODEC.field(1,2), 2
                        elif logged and cmd in router.NOTIFICATIONS:
                            packets = ()
                            with ctx.save.lock:
                                accepted = router.NOTIFICATIONS[cmd](ctx.save, body, CODEC, ctx.catalog)
                                if accepted and cmd == 761:
                                    from modules29 import recharge
                                    uid = ctx.save.reload()['uid']
                                    packets = (recharge.recharge_notify(ctx.save, body, CODEC),
                                               core_login.main_data(ctx.save, b"", CODEC),
                                               recharge.vip_reward_data(ctx.save, b"", CODEC, ctx.catalog))
                            ctx.log('tcp.jsonl', event='notification', connection=ident, cmd=cmd,
                                    accepted=accepted)
                            with send_lock:
                                for out_cmd, out_body, out_rc in packets:
                                    out = frame29.pack(out_cmd, out_body, client_version=h['client_version'], uid=uid)
                                    self.request.sendall(out)
                                    rawout.write(out)
                                    ctx.log('tcp.jsonl', event='packet', direction='out', connection=ident,
                                            cmd=out_cmd, name=NAMES.get(out_cmd, 'UNKNOWN'), body_length=len(out_body),
                                            signature_status=next(frame29.parse(out))['signature_status'],
                                            retcode=out_rc, raw_hex=out.hex())
                            continue
                        elif logged and cmd in UNAVAILABLE_ACTIONS:
                            ctx.log('tcp.jsonl', event='open', connection=ident, cmd=cmd,
                                    reason='unavailable local action, explicit failure')
                            rc = CLOSED_CODES.get(cmd, 1)
                            response, reply = cmd + 1, field(1, rc)
                        elif logged and cmd in router.COMMANDS:
                            with ctx.save.lock:
                                pending_before = ctx.save.reload().get('signin_pending') if cmd in (121, 334) else None
                                mission_level = ctx.save.reload()['main']['level'] if cmd in (86, 114, 288) else None
                                try:
                                    response, reply, rc = router.dispatch(cmd, ctx.save, body, CODEC, ctx.catalog)
                                except (OSError, ValueError, TypeError, KeyError, IndexError,
                                        OverflowError, StopIteration) as exc:
                                    if cmd not in TRANSACTION_REQUESTS and cmd not in (121, 123, 334, 336, 338):
                                        raise
                                    ctx.log('tcp.jsonl', event='error', connection=ident, cmd=cmd,
                                            operation='gameplay transaction' if cmd in TRANSACTION_REQUESTS else 'sign-in or newbie rewards', error=repr(exc))
                                    response, reply, rc = cmd + 1, field(1, 1), 1
                                    if cmd == 121:
                                        reply += field(2, 0)
                                    elif cmd in (336, 338) and isinstance(exc, OSError):
                                        reward_id = decode(body).get(1, [0])[0]
                                        if type(reward_id) is int:
                                            reply += field(2, reward_id)
                                if pending_before and rc == 0:
                                    signin_delivered = pending_before != ctx.save.reload().get('signin_pending')
                                if cmd == 39 and rc == 0:
                                    avatar_id = decode(body)[1][0]
                                    updates = (
                                        core_login.avatar_data(ctx.save, field(1, avatar_id), CODEC),
                                        core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC),
                                    )
                                elif cmd in (717,741) and rc == 0:
                                    updates = (core_login.avatar_data(ctx.save, ALL_AVATARS, CODEC),)
                                    if cmd == 741:
                                        updates += (core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC),)
                                elif cmd == 251 and rc == 0:
                                    updates = (core_login.main_data(ctx.save, b"", CODEC),
                                               core_login.avatar_data(ctx.save, ALL_AVATARS, CODEC),
                                               core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC))
                                    if decode(reply)[4][0] in (7240,7246):
                                        updates += (router.COMMANDS[707](ctx.save, b"", CODEC, ctx.catalog),)
                                elif cmd == 1631 and rc == 0:
                                    updates = (core_login.main_data(ctx.save, b"", CODEC),)
                                elif cmd == 711 and rc == 0:
                                    house_id = decode(body)[1][0]
                                    updates = (router.COMMANDS[703](ctx.save, field(1, house_id), CODEC, ctx.catalog),)
                                elif cmd in (154, 915) and rc == 0:
                                    updates = (core_login.avatar_data(ctx.save, ALL_AVATARS, CODEC),)
                                elif cmd == 705 and rc == 0:
                                    house_id = decode(body).get(1, [101])[0]
                                    updates = (
                                        router.COMMANDS[703](ctx.save, field(1, house_id), CODEC, ctx.catalog),
                                        router.COMMANDS[707](ctx.save, b"", CODEC, ctx.catalog),
                                        router.COMMANDS[701](ctx.save, field(1, 0), CODEC, ctx.catalog),
                                    )
                                elif cmd in (709, 713, 723, 725) and rc == 0:
                                    updates = (
                                        core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC),
                                        router.COMMANDS[701](ctx.save, field(1, 0), CODEC, ctx.catalog),
                                    )
                                elif cmd in (721, 780) and rc == 0:
                                    updates = (
                                        core_login.main_data(ctx.save, b"", CODEC),
                                        core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC),
                                        router.COMMANDS[707](ctx.save, b"", CODEC, ctx.catalog),
                                        router.COMMANDS[719](ctx.save, b"", CODEC, ctx.catalog),
                                    )
                                elif cmd in (727, 729, 731) and rc == 0:
                                    updates = (
                                        core_login.main_data(ctx.save, b"", CODEC),
                                        core_login.avatar_data(ctx.save, ALL_AVATARS, CODEC),
                                        core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC),
                                        router.COMMANDS[701](ctx.save, field(1, 0), CODEC, ctx.catalog),
                                    )
                                elif cmd in (715, 735) and rc == 0:
                                    updates = (router.COMMANDS[701](ctx.save, field(1, 0), CODEC, ctx.catalog),)
                                elif cmd == 1629 and rc == 0:
                                    updates = (
                                        core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC),
                                        router.COMMANDS[707](ctx.save, b"", CODEC, ctx.catalog),
                                    )
                                elif cmd in (160, 162, 164, 166, 358) and rc == 0:
                                    updates = (router.COMMANDS[156](ctx.save, b"", CODEC, ctx.catalog),)
                                    if cmd in (160, 358):
                                        updates += (core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC),)
                                    if cmd in (160, 162, 164, 166):
                                        updates += (core_login.main_data(ctx.save, b"", CODEC),)
                                    if cmd in (162, 164, 166) and decode(body).get(1) == [5]:
                                        updates += (router.COMMANDS[168](ctx.save, b"", CODEC, ctx.catalog),)
                                elif cmd in (1205,1209) and rc == 0:
                                    updates = (core_login.main_data(ctx.save,b"",CODEC),
                                               core_login.stage_data(ctx.save,field(1,0),CODEC),
                                               router.COMMANDS[1207](ctx.save,b"",CODEC,ctx.catalog))
                                    if cmd == 1209:
                                        updates += (core_login.avatar_data(ctx.save,ALL_AVATARS,CODEC),
                                                    core_login.equipment_data(ctx.save,ALL_EQUIPMENT,CODEC))
                                elif cmd in (171, 173, 175, 177, 209) and rc == 0:
                                    updates = (
                                        core_login.main_data(ctx.save, b"", CODEC),
                                        router.COMMANDS[168](ctx.save, b"", CODEC, ctx.catalog),
                                    )
                                    if cmd in (175, 209):
                                        updates += (core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC),)
                                elif cmd in (853, 855, 857, 859, 861) and rc == 0:
                                    updates = (router.COMMANDS[606](ctx.save, b"", CODEC, ctx.catalog),)
                                    if cmd in (853, 859, 861):
                                        updates = (*updates, core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC))
                                elif cmd == 1643 and rc == 0:
                                    # Sync cost first, then preview only the new instance.
                                    uid, = decode(reply)[2]
                                    state = ctx.save.reload()
                                    stack = next(m for m in state['materials'] if m['id']==5400)
                                    item = next(m for m in state['mechas'] if m['unique_id']==uid)
                                    cost = field(4, encode_record(stack, core_login.MATERIAL_TAGS))
                                    preview = field(6, field(1,uid) + field(2,item['id']))
                                    updates = ((27, field(1,0)+cost, 0), (27, field(1,0)+preview, 0))
                                elif cmd in (529, 535) and rc == 0:
                                    updates = (core_login.main_data(ctx.save, b"", CODEC),)
                                elif cmd in (507, 509, 533, 541, 543, 614, 1627, 1718, 1720) and rc == 0:
                                    updates = (
                                        core_login.main_data(ctx.save, b"", CODEC),
                                        core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC),
                                    )
                                    if cmd in (507,509,533) and ctx.save.reload().get("openworld",{}).get("active_map_id")==2:
                                        updates += (router.COMMANDS[1053](ctx.save,field(1,2),CODEC,ctx.catalog),)
                                elif cmd == 1650 and rc == 0:
                                    updates = (router.COMMANDS[1051](ctx.save,field(1,0),CODEC,ctx.catalog),)
                                elif cmd == 1057 and rc == 0:
                                    updates = (router.COMMANDS[1053](ctx.save,field(1,decode(body)[1][0]),CODEC,ctx.catalog),)
                                elif cmd == 1059 and rc == 0:
                                    act_mid = decode(body).get(1, [1])[0]
                                    updates = (
                                        router.COMMANDS[1051](ctx.save, field(1, 0), CODEC, ctx.catalog),
                                        router.COMMANDS[1053](ctx.save, field(1, act_mid), CODEC, ctx.catalog),
                                        core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC),
                                    )
                                elif rc == 0 and (signin_delivered or cmd in (*router.PROGRESSION_COMMANDS, 86, 114, 123, 288, 336, 338)):
                                    updates = (
                                        core_login.main_data(ctx.save, b"", CODEC),
                                        core_login.avatar_data(ctx.save, ALL_AVATARS, CODEC),
                                        core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC),
                                    )
                                    if cmd == 1957:
                                        updates += (router.COMMANDS[1955](ctx.save,b"",CODEC,ctx.catalog),)
                                    if cmd == 203:
                                        from modules29 import shop29
                                        kind = shop29.GOODS[decode(body)[2][0]]["kind"]
                                        if kind == "medal":
                                            updates += (init_compat.medal_data(ctx.save, CODEC),)
                                        elif kind == "furniture":
                                            updates += (router.COMMANDS[701](ctx.save, field(1, 1), CODEC, ctx.catalog),)
                                    if cmd in (86, 114, 288):
                                        if cmd != 86:
                                            updates = (*updates, router.COMMANDS[112](ctx.save, b'', CODEC, ctx.catalog))
                                        if ctx.save.reload()['main']['level'] > mission_level:
                                            updates += (core_login.stage_data(ctx.save, field(1, 0), CODEC),)
                                    if cmd == 123:
                                        updates = (*updates, daily.signin_status_snapshot(ctx.save.reload(), CODEC))
                                    if cmd == 179:
                                        kind = decode(body)[1][0]
                                        tag = {3:1, 4:2, 34:3}[kind]
                                        deleted = b"".join(field(tag, uid) for uid in numeric_list(decode(reply), 2))
                                        if kind == 34:
                                            updates += (router.COMMANDS[1051](ctx.save,field(1,0),CODEC,ctx.catalog),
                                                        router.COMMANDS[1623](ctx.save,b"",CODEC,ctx.catalog))
                                        updates = ((28, deleted, None), *updates)
                                    elif cmd == 37:
                                        from modules29.avatar_equip import _equipment_args
                                        kind, target, _, consumed = _equipment_args(body, CODEC)
                                        # A normal 27 updates XP but retains the old form's static
                                        # data for a known UID. Evict the client instance, then
                                        # rebuild it before resolving the equipped avatar and 38.
                                        deleted = b''.join(field(1, item) for item in consumed)
                                        deleted += field({3: 1, 4: 2}[kind], target)
                                        updates = ((28, deleted, None), *recruitment_order(updates))
                                    elif cmd == 33:
                                        items = decode(decode(body)[1][0])[1]
                                        deleted = b"".join(
                                            field(item[1][0] - 2, item[2][0]) for item in map(decode, items)
                                        )
                                        updates = ((28, deleted, None), *updates)
                            if cmd == 62 and rc != 0:
                                ctx.log('tcp.jsonl',event='open',connection=ident,cmd=cmd,reason='catalog semantics not established; explicit failure')
                        else:
                            ctx.log('tcp.jsonl',event='unimplemented',connection=ident,cmd=cmd,name=NAMES.get(cmd,'UNKNOWN'),raw_hex=packet.hex(),body_hex=body.hex(),reason='not implemented or session not authenticated'); continue
                        uid=ctx.save.reload()['uid'] if authed and response!=1 else 0
                        # Ordinary custom gacha data is refreshed by the standalone
                        # display handler; the embedded display is consumed for
                        # box/pray data only by the JP client.
                        after = ()
                        if cmd == 1:
                            after = rollover
                        if cmd == 1264 and rc == 0:
                            advertised_period = ctx.save.data.get('endless_runtime', {}).get('begin')
                            stale_board = None
                        if cmd == 112 and rc == 0:
                            has_mission_snapshot = True
                        if cmd == 84 and rc == 0:
                            mail_count = len(ctx.save.data.get('mail_list', ()))
                        tower_win = rc == 0 and cmd == 143 and decode(reply).get(3) == [1]
                        if tower_win:
                            after = (endless.player_update(ctx.save, CODEC),)
                        elif logged and rc and cmd in (336, 338):
                            # A claim from a banner opened before a GM preset can arrive late.
                            from modules29 import newbie
                            after = (newbie.snapshot(ctx.save.reload(), CODEC),)
                        elif rc == 0 and cmd == 1201:
                            paid = decode(reply)
                            if paid.get(5) == [1]:
                                after = (endless.player_update(ctx.save, CODEC),)
                            elif paid.get(4):
                                after = (ow_endless.player_update(ctx.save, CODEC),)
                            if paid.get(4):
                                after += (core_login.main_data(ctx.save, b"", CODEC),
                                          core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC))
                        elif rc == 0 and cmd in (1264, 145) and paid_before != ctx.save.reload().get('abyss_paid_period'):
                            after = abyss_payout_updates(ctx.save)
                        elif rc == 0 and cmd == 58:
                            after = ((63, decode(reply)[5][0], 0),)
                        elif rc == 0 and cmd in (14, 18, 20, 54, 78, 271):
                            after = (core_login.main_data(ctx.save, b"", CODEC),)
                        elif rc == 0 and cmd == 181:
                            after = (core_login.main_data(ctx.save, b"", CODEC),
                                     router.COMMANDS[183](ctx.save, b"", CODEC, ctx.catalog))
                        elif rc == 0 and cmd == 158:
                            after = (core_login.main_data(ctx.save, b"", CODEC),
                                     core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC),
                                     router.COMMANDS[156](ctx.save, b"", CODEC, ctx.catalog))
                        elif rc == 0 and cmd == 185:
                            after = (core_login.main_data(ctx.save, b"", CODEC),
                                     core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC))
                            if decode(body).get(1) == [1054]:
                                after += (core_login.avatar_data(ctx.save, ALL_AVATARS, CODEC),)
                        elif rc == 0 and cmd == 205:
                            after = (core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC),
                                     router.COMMANDS[201](ctx.save, b"", CODEC, ctx.catalog))
                        elif rc == 0 and cmd == 905:
                            from modules29 import recharge
                            after = (recharge.recharge_notify(ctx.save, body, CODEC),
                                     core_login.main_data(ctx.save, b"", CODEC),
                                     recharge.vip_reward_data(ctx.save, b"", CODEC, ctx.catalog))
                        elif rc == 0 and cmd == 199:
                            from modules29 import recharge
                            after = (core_login.main_data(ctx.save, b"", CODEC),
                                     core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC),
                                     recharge.vip_reward_data(ctx.save, b"", CODEC, ctx.catalog))
                        elif rc == 0 and cmd == 45:
                            after = (core_login.main_data(ctx.save, b"", CODEC),
                                     core_login.avatar_data(ctx.save, ALL_AVATARS, CODEC),
                                     core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC),
                                     core_login.stage_data(ctx.save, field(1, 0), CODEC),
                                     router.COMMANDS[556](ctx.save, b"", CODEC, ctx.catalog))
                            from modules29 import weekday_activity
                            settled_sid = decode(reply).get(2, [0])[0]
                            from modules29 import extra_story
                            extra_stage = extra_story.extra_stage_config(settled_sid)
                            if extra_stage is not None:
                                after += (router.COMMANDS[112](ctx.save, b"", CODEC, ctx.catalog),)
                                if not extra_stage["isChallenge"] and decode(reply).get(22) == [1]:
                                    story_line = extra_stage["lineId"]
                            if weekday_activity.weekday_stage_config(settled_sid) is not None:
                                wd_rsp = init_compat.dispatch(125, ctx.save, b"", CODEC, lambda _: None, ctx.catalog)
                                if wd_rsp is not None:
                                    after = (*after, wd_rsp)
                        elif rc == 0 and cmd == 259:
                            wd_rsp = init_compat.dispatch(125, ctx.save, b"", CODEC, lambda _: None, ctx.catalog)
                            after = (core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC),) + ((wd_rsp,) if wd_rsp else ())
                        elif rc == 0 and cmd == 634:
                            wd_rsp = init_compat.dispatch(125, ctx.save, b"", CODEC, lambda _: None, ctx.catalog)
                            after = (core_login.main_data(ctx.save, b"", CODEC),) + ((wd_rsp,) if wd_rsp else ())
                        elif rc == 0 and cmd == 1219:
                            after = (core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC),)
                        elif rc == 0 and cmd == 106:
                            after = (core_login.main_data(ctx.save, b"", CODEC),)
                        elif rc == 0 and cmd == 108:
                            after = (core_login.main_data(ctx.save, b"", CODEC),
                                     core_login.stage_data(ctx.save, field(1, 0), CODEC))
                        elif rc == 0 and cmd == 251:
                            from modules29 import battle_stage
                            sample = battle_stage.TRIAL_SAMPLES.get(decode(reply)[4][0])
                            if sample is not None:
                                after = (battle_stage.trial_avatar_list(
                                    ctx.save, b"", CODEC, ctx.catalog, activated=sample),)
                        elif rc == 0 and cmd == 683:
                            after = (core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC),
                                     router.COMMANDS[685](ctx.save, b"", CODEC, ctx.catalog))
                        elif rc == 0 and cmd == 1103 and decode(reply).get(2, [0])[0]:
                            after = (core_login.avatar_data(ctx.save, ALL_AVATARS, CODEC),
                                     core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC))
                        elif rc == 0 and cmd == 558:
                            after = (core_login.main_data(ctx.save, b"", CODEC),
                                     core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC),
                                     router.COMMANDS[556](ctx.save, b"", CODEC, ctx.catalog))
                        elif rc == 0 and cmd == 604:
                            after = (core_login.stage_data(ctx.save, field(1, 0), CODEC),)
                            if decode(reply).get(3) == [0]:
                                from modules29 import extra_story
                                mode = extra_story.encode_challenge_mode_rsp(ctx.save.data, decode(reply)[2][0], CODEC)
                                if mode is not None:
                                    after += ((603, mode, 0),)
                        elif rc == 0 and cmd in (237, 907, 936):
                            after = (core_login.main_data(ctx.save, b"", CODEC),
                                     core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC))
                        elif rc == 0 and cmd == 631:
                            from modules29 import exboss
                            notify = exboss.pop_score_reward_notify(ctx.save, CODEC)
                            if notify is not None:
                                after = (notify,
                                         core_login.main_data(ctx.save, b"", CODEC),
                                         core_login.avatar_data(ctx.save, ALL_AVATARS, CODEC),
                                         core_login.equipment_data(ctx.save, ALL_EQUIPMENT, CODEC))
                        if cmd == 936 and rc in (0, 3):
                            chapters = init_compat.dispatch(231, ctx.save, b"", CODEC, lambda _: None, ctx.catalog)
                            if chapters is not None:
                                after += (chapters,)
                        if rc == 0 and owned_before is not None and any(
                                a.get('star') and a['id'] not in owned_before for a in ctx.save.data['avatars']):
                            updates = recruitment_order(updates)
                            after = recruitment_order(after)
                        if choice_changed:
                            updates += (endless.status(ctx.save, b'', CODEC, ctx.catalog),)
                        if rc == 0 and cmd in (139, 143):
                            after += endless.hp_update(ctx.save, CODEC)
                        elif cmd == 141 and rc == 1:
                            # A stale saved team can still contain a dead member.
                            after = endless.hp_update(ctx.save, CODEC, refresh=True)
                        if watch_sea and rc in (None, 0):
                            inventory = cmd in (1254, 1256) or (cmd == 1266 and decode(body).get(1) == [2])
                            after += ow_endless.changes(ctx.save, CODEC, sea_before, inventory,
                                                        refresh=sea_board and cmd == 1)
                        if watch_war and rc in (None, 0):
                            after += endless.changes(ctx.save, CODEC, war_before, cmd in (143, 147))
                        if tower_win:
                            after += (core_login.main_data(ctx.save, b"", CODEC),)
                        if logged and rc == 0 and (story_line or ctx.save.data['main']['level'] > level_before):
                            from modules29 import extra_story
                            if (ctx.save.data['main']['level'] > level_before
                                    and all(p[0] != 126 for p in (*updates, *after))):
                                from modules29 import local_modes
                                state = ctx.save.data
                                old = dict(state, main=dict(state['main'], level=level_before))
                                if local_modes.weekday(old) != local_modes.weekday(state):
                                    schedule = init_compat.dispatch(125, ctx.save, b"", CODEC, lambda _: None, ctx.catalog)
                                    if schedule is not None:
                                        after += (schedule,)
                            modes = extra_story.mode_updates(ctx.save.data, CODEC, level_before, story_line)
                            if modes:
                                if all(p[0] != 42 for p in (*updates, *after)):
                                    after += (core_login.stage_data(ctx.save, field(1, 0), CODEC),)
                                if ctx.save.data['main']['level'] > level_before:
                                    chapters = init_compat.dispatch(231, ctx.save, b"", CODEC, lambda _: None, ctx.catalog)
                                    if chapters is not None:
                                        after += (chapters,)
                                after += modes
                        story_changed = (rc == 0 and story_before is not None and
                                         story_before != story_missions.projection(ctx.save.reload()))
                        if rc == 0 and has_mission_snapshot and (story_changed or cmd in (
                            14, 18, 29, 31, 35, 37, 45, 50, 58, 143, 158, 162, 173, 175, 177, 181, 185,
                            209, 1205, 1209,
                            203, 251, 1957, 741, 507, 533, 539, 631, 723, 725, 729, 1256, 1627,
                        )) and all(packet[0] != 113 for packet in (*updates, *after)):
                            after = (*after, router.COMMANDS[112](ctx.save, b"", CODEC, ctx.catalog))
                        if rc == 0 and (mail_count is not None or cmd == 86):
                            mailbox = ctx.save.data.get('mail_list', ())
                            # 87 only acknowledges the new claims. Publish the actual
                            # remaining attachments while leaving local read receipts intact.
                            if cmd == 86 or any('story_mid' in row for row in mailbox[mail_count:]):
                                after = (*after, router.COMMANDS[84](ctx.save, b'', CODEC, ctx.catalog))
                            mail_count = len(mailbox)
                        with send_lock:
                            for out_cmd, out_body, out_rc in (*updates, (response, reply, rc), *after):
                                out = frame29.pack(out_cmd, out_body, client_version=h['client_version'], uid=uid)
                                self.request.sendall(out)
                                if logged and confirmation.token:
                                    confirmation.sent(out_cmd, out_rc)
                                rawout.write(out)
                                ctx.log('tcp.jsonl', event='packet', direction='out', connection=ident,
                                        cmd=out_cmd, name=NAMES.get(out_cmd, 'UNKNOWN'), body_length=len(out_body),
                                        signature_status=next(frame29.parse(out))['signature_status'],
                                        retcode=out_rc, raw_hex=out.hex())
                if buf: ctx.log('tcp.jsonl',event='partial_frame',connection=ident,raw_hex=buf.hex())
        except (OSError,ValueError,KeyError,TypeError) as exc:
            ctx.log('tcp.jsonl',event='error',connection=ident,error=repr(exc),remaining_hex=buf.hex())
        finally:
            ctx.unregister_session(ident)
            ctx.log('tcp.jsonl',event='close',connection=ident)

class TCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address=True; daemon_threads=True

class GMServer(ThreadingHTTPServer):
    daemon_threads = False


class ListenerBindError(OSError):
    pass


def bind_listener(stack, name, port, server_class, handler):
    server = server_class((LOOPBACK, port), handler, bind_and_activate=False)
    stack.callback(server.server_close)
    try:
        if os.name == 'nt':
            server.allow_reuse_address = False
            server.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        server.server_bind()
        server.server_activate()
    except OSError as exc:
        raise ListenerBindError(f'{name} bind to {LOOPBACK}:{port} failed: {exc}') from exc
    return server


def start(output, save, http_port=HTTP_PORT, tcp_port=TCP_PORT, gm_port=None):
    """Bind the listeners. Omit gm_port to retain the two-listener Python API."""
    with ExitStack() as pending:
        http = bind_listener(pending, 'HTTP', http_port, ThreadingHTTPServer, HTTP)
        tcp = bind_listener(pending, 'TCP', tcp_port, TCPServer, TCP)
        servers = (http, tcp)
        http.game_port = tcp.server_address[1]
        http.legacy_gm = gm_port is None
        if gm_port is not None:
            gm = bind_listener(pending, 'GM', gm_port, GMServer, GMHTTP)
            gm.gm_token = os.environ.get('BH3_GM_TOKEN', '')
            servers += (gm,)
        context = Context(output, save)
        if Path(save).name == 'account.json' and Path(save).parent.name == 'save':
            try:
                from com.chaquo.python import Python
            except ImportError:
                pass  # Standalone server has no Unity mailbox.
            else:
                try:
                    app = Python.getPlatform().getApplication()
                    folder = app.getExternalFilesDir(None)
                    switched = False
                    if folder is not None:
                        switched = switch_mail_cache(context.save, Path(str(folder.getAbsolutePath())))
                    unity_cache.prepare(app, context.save.data, switched)
                except (OSError, ValueError, TypeError) as exc:
                    context.log('tcp.jsonl', event='mail_cache_error', error=type(exc).__name__)
        for server in servers:
            server.context = context
        pending.pop_all()
    return servers


def parse_port(value):
    port = int(value)
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError('port must be between 0 and 65535')
    return port


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--save', type=Path, required=True)
    parser.add_argument('--http-port', type=parse_port, default=HTTP_PORT)
    parser.add_argument('--tcp-port', type=parse_port, default=TCP_PORT)
    parser.add_argument('--gm-port', type=parse_port, default=GM_PORT)
    args = parser.parse_args()
    try:
        http, tcp, gm = start(args.output_dir, args.save, args.http_port, args.tcp_port, args.gm_port)
    except ListenerBindError as exc:
        parser.exit(1, f'{exc}\n')

    with http, tcp, gm, ExitStack() as running:
        for server in (tcp, gm):
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            running.callback(thread.join)
            running.callback(server.shutdown)
        addresses = ' '.join(
            f'{name}={LOOPBACK}:{server.server_address[1]}'
            for name, server in (('http', http), ('tcp', tcp), ('gm', gm))
        )
        print(f'READY {addresses}', flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__=='__main__': main()

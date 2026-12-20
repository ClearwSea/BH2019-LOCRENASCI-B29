"""Isolated 2.9 GM Virtual Training Ground (stage 10998) session & mailbox protocol."""
from __future__ import annotations

import hashlib
import hmac
import os
from pathlib import Path
import secrets
import tempfile
import time

STAGE_ID = 10998
PENDING_SECONDS = 86400
CAPABILITIES = frozenset({'model', 'ai', 'reset', 'hp', 'life', 'shield', 'sp'})
DEFAULT_SETTINGS = {
    'model': 'UlyssesFast',
    'ai': False,
    'hp': 100,
    'life': 'normal',
    'shield': 'none',
}
SETTINGS_FILES = (
    'battle-lab',
    'battle-ack',
    'battle-ack.tmp',
    'battle-sp',
    'battle-sp-ack',
    'battle-sp-ack.tmp',
)
_MODELS = ('UlyssesFast', 'RobotAssistant', 'DeadWalker')
_HPS = (100, 200, 500, 1000, 2000, 5000, 10000, 50000, 100000)
_LIFES = ('normal', 'true')
_SHIELDS = ('none', 'normal')


def _now(catalog) -> int:
    clock = catalog.get('battle_lab_clock', time.time)
    return int(clock())


def _stage_id(catalog) -> int:
    identity = catalog.get('battle_lab_stage_id')
    if type(identity) is not int or identity != STAGE_ID:
        raise ValueError('虚拟训练场关卡未配置')
    return identity


def stage_id(catalog) -> int | None:
    return _stage_id(catalog) if catalog.get('battle_lab_stage_id') is not None else None


def _active(runtime: dict):
    active = runtime.get('active')
    return active if active and active.get('kind') == 'battle_lab29' else None


def _capabilities(catalog) -> frozenset[str]:
    return frozenset(catalog.get('battle_lab_capabilities', ()))


def _settings(runtime: dict, catalog) -> dict:
    caps = _capabilities(catalog)
    saved = runtime.get('lab_settings', {})
    return {
        key: saved.get(key, value) if key in caps else value
        for key, value in DEFAULT_SETTINGS.items()
    }


def _ack(catalog, name: str, token: str, revision: int) -> bool:
    directory = catalog.get('battle_lab_mailbox')
    if directory is None:
        return False
    try:
        with (Path(directory) / name).open('rb') as stream:
            return stream.read(80).strip() == f'{token} {revision}'.encode('ascii')
    except OSError:
        return False


def _write(catalog, name: str, line: str) -> None:
    directory = Path(catalog['battle_lab_mailbox'])
    directory.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, prefix=name + '.', delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(line.encode('ascii') + b'\n')
        os.replace(temporary, directory / name)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _clear(catalog, names) -> None:
    directory = catalog.get('battle_lab_mailbox')
    if directory is not None:
        base = Path(directory)
        for name in names:
            (base / name).unlink(missing_ok=True)


def expire(state: dict, catalog) -> bool:
    runtime = state.get('stage_runtime', {})
    pending = runtime.get('lab_pending')
    if pending and _now(catalog) >= pending['expires']:
        del runtime['lab_pending']
        return True
    return False


def cancel(state: dict) -> bool:
    runtime = state.get('stage_runtime', {})
    changed = False
    if 'lab_pending' in runtime:
        del runtime['lab_pending']
        changed = True
    if _active(runtime):
        runtime['active'] = None
        changed = True
    return changed


def status(state: dict, catalog) -> dict:
    runtime = state.get('stage_runtime', {})
    expire(state, catalog)
    pending = runtime.get('lab_pending')
    active = _active(runtime)
    revision = active.get('revision', 0) if active else 0
    sp_revision = active.get('sp_revision', 0) if active else 0
    return {
        'status': 'active' if active else 'pending' if pending else 'idle',
        'active': bool(active),
        'stage_id': stage_id(catalog),
        'available': 'battle_lab_mailbox' in catalog and catalog.get('battle_lab_stage_id') == STAGE_ID,
        'expires': pending['expires'] if pending else None,
        'settings': _settings(runtime, catalog),
        'capabilities': sorted(_capabilities(catalog)),
        'settings_pending': bool(active and not _ack(catalog, 'battle-ack', active['token'], revision)),
        'sp_pending': bool(sp_revision and not _ack(catalog, 'battle-sp-ack', active['token'], sp_revision)),
    }


def publish_settings(state: dict, catalog) -> None:
    runtime = state.get('stage_runtime', {})
    active = _active(runtime)
    if active and 'battle_lab_mailbox' in catalog:
        s = _settings(runtime, catalog)
        _write(
            catalog,
            'battle-lab',
            f"{active['token']} {active['revision']} {s['model']} {int(bool(s['ai']))} {s['hp']} {s['life']} {s['shield']}",
        )


def clear_session(save, catalog, *, expired_only: bool = False) -> None:
    if 'battle_lab_mailbox' not in catalog:
        return
    with save.lock:
        state = save.reload()
        changed = expire(state, catalog) if expired_only else cancel(state)
        if changed:
            save.commit()
        if changed or not expired_only:
            _clear(catalog, ('battle-open', *SETTINGS_FILES))


def gm_command(state: dict, catalog, action: str, req: dict) -> tuple[dict, str | None]:
    """Mutate state for a GM battle_* action and return (battle_status, mailbox_effect)."""
    expire(state, catalog)
    if action in ('battle_state', 'battle_status'):
        if set(req) - {'action'}:
            raise ValueError('invalid fields')
        return status(state, catalog), None

    if 'battle_lab_mailbox' not in catalog or catalog.get('battle_lab_stage_id') != STAGE_ID:
        raise ValueError('训练场资源读取失败')

    runtime = state.setdefault('stage_runtime', {})
    active = _active(runtime)
    caps = _capabilities(catalog)

    if action == 'battle_open':
        if set(req) - {'action'}:
            raise ValueError('invalid fields')
        if runtime.get('active'):
            raise ValueError('请先退出当前战斗')
        runtime['lab_pending'] = {'stage_id': _stage_id(catalog), 'expires': _now(catalog) + PENDING_SECONDS}
        return status(state, catalog), 'open'

    if action == 'battle_set':
        updates = {k: v for k, v in req.items() if k != 'action'}
        if not updates or any(k not in DEFAULT_SETTINGS or k not in caps for k in updates):
            raise ValueError('无效的木桩设置')
        validators = {
            'model': lambda x: x in _MODELS,
            'ai': lambda x: type(x) is bool,
            'hp': lambda x: type(x) is int and x in _HPS,
            'life': lambda x: x in _LIFES,
            'shield': lambda x: x in _SHIELDS,
        }
        if any(not validators[k](v) for k, v in updates.items()):
            raise ValueError('无效的木桩设置')
        if active and ('reset' not in caps or status(state, catalog)['settings_pending']):
            raise ValueError('木桩尚未同步，请稍后再试')
        runtime['lab_settings'] = {**_settings(runtime, catalog), **updates}
        if active:
            active['revision'] += 1
        return status(state, catalog), 'settings'

    if action in ('battle_reset', 'battle_fill_sp'):
        if set(req) - {'action'}:
            raise ValueError('invalid fields')
        need = 'reset' if action == 'battle_reset' else 'sp'
        if need not in caps:
            raise ValueError('当前训练场不支持该操作')
        if not active:
            raise ValueError('请先进入训练场')
        cur = status(state, catalog)
        if cur['settings_pending']:
            raise ValueError('木桩尚未同步，请稍后再试')
        if action == 'battle_fill_sp' and cur['sp_pending']:
            raise ValueError('正在补充全队 SP')
        field = 'revision' if action == 'battle_reset' else 'sp_revision'
        active[field] = active.get(field, 0) + 1
        return status(state, catalog), ('settings' if action == 'battle_reset' else 'sp')

    raise ValueError('不支持的训练场操作')


def apply_mailbox_effect(state: dict, catalog, effect: str | None) -> None:
    if not effect or 'battle_lab_mailbox' not in catalog:
        return
    active = _active(state.get('stage_runtime', {}))
    if effect == 'open':
        _clear(catalog, SETTINGS_FILES)
        _write(catalog, 'battle-open', str(_stage_id(catalog)))
    elif effect == 'settings':
        publish_settings(state, catalog)
    elif effect == 'sp' and active:
        _write(catalog, 'battle-sp', f"{active['token']} {active['sp_revision']}")


def begin(save, body: bytes, c, catalog):
    from modules29 import dispatch_jobs
    req = c.decode(body)
    slots = c.numeric_list(req, 2)
    occupied = [i for i in slots if i]
    fingerprint = hashlib.sha256(body).hexdigest()
    with save.lock:
        state = save.reload()
        expire(state, catalog)
        runtime = state.setdefault('stage_runtime', {})
        active = runtime.get('active')
        if active:
            if active.get('kind') == 'battle_lab29' and active['fingerprint'] == fingerprint:
                return 44, bytes.fromhex(active['begin_response']), 0
            return 44, c.field(1, 1), 1
        pending = runtime.get('lab_pending')
        if not pending or pending.get('stage_id') != STAGE_ID:
            return 44, c.field(1, 2), 2
        if req.get(3, [0])[0] or req.get(4, [0])[0] or req.get(5) or req.get(6, [0])[0]:
            return 44, c.field(1, 5), 5
        owned = {a['id'] for a in state.get('avatars', []) if a.get('star', 0)}
        if dispatch_jobs.unavailable(state, occupied) or not 1 <= len(slots) <= 3 or not occupied or len(occupied) != len(set(occupied)) or not set(occupied) <= owned:
            return 44, c.field(1, 5), 5
        key = secrets.token_hex(16)
        reply = c.field(1, 0) + c.field(2, STAGE_ID) + c.field(3, 0) + c.field(5, 0) + c.field(6, key) + c.field(7, 0)
        runtime['active'] = {
            'kind': 'battle_lab29',
            'stage_id': STAGE_ID,
            'avatar_ids': occupied,
            'token': secrets.token_hex(16),
            'revision': 1,
            'fingerprint': fingerprint,
            'sign_key': key,
            'begin_response': reply.hex(),
        }
        runtime.pop('lab_pending', None)
        try:
            save.commit()
        except Exception:
            save.reload()
            raise
        try:
            publish_settings(state, catalog)
            _clear(catalog, ('battle-open',))
        except OSError:
            # No successful begin was sent. Leave the invitation available
            # for a retry and do not strand the save in a phantom battle.
            runtime['active'] = None
            runtime['lab_pending'] = pending
            save.commit()
            return 44, c.field(1, 1), 1
        return 44, reply, 0


def end(save, body: bytes, c, catalog):
    req = c.decode(body)
    if len(req.get(1, [])) != 1 or len(req.get(2, [])) != 1 or not isinstance(req[1][0], bytes) or not isinstance(req[2][0], bytes):
        return None
    payload, sign = req[1][0], req[2][0]
    digest = hashlib.sha256(payload + b'\0' + sign).hexdigest()
    with save.lock:
        state = save.reload()
        runtime = state.get('stage_runtime', {})
        for receipt in runtime.get('lab_settlements', []):
            if receipt['digest'] == digest:
                return 46, bytes.fromhex(receipt['response']), 0
        active = runtime.get('active')
        if not active or active.get('kind') != 'battle_lab29':
            return None
        expected = hashlib.sha256(payload + active['sign_key'].encode('ascii') + b'A0SL8WDU2DS').hexdigest().encode('ascii')
        if not hmac.compare_digest(sign, expected):
            return 46, c.field(1, 2), 2
        values = c.decode(payload)
        if (values.get(1) != [active['stage_id']] or len(values.get(2, ())) != 1
                or values[2][0] not in (1, 2, 3, 4)):
            return 46, c.field(1, 2), 2
        if values.get(4, [0])[0] or values.get(5, [0])[0] or c.numeric_list(values, 6) or values.get(7):
            return 46, c.field(1, 3), 3
        status_code = values[2][0]
        reply = (
            c.field(1, 0)
            + c.field(2, active['stage_id'])
            + c.field(3, 0)
            + c.field(4, 0)
            + c.field(5, 0)
            + c.field(7, 0)
            + c.field(8, 0)
            + c.field(22, status_code)
        )
        receipts = runtime.setdefault('lab_settlements', [])
        receipts.append({'digest': digest, 'response': reply.hex()})
        del receipts[:-8]
        runtime['active'] = None
        save.commit()
        _clear(catalog, ('battle-open', *SETTINGS_FILES))
        return 46, reply, 0

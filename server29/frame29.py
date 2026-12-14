"""NetPacketV1 frame utilities using the original JP 2.9 CRC table polynomial."""
import argparse, json, struct
HEADER = struct.Struct('!IHHIIIIIHIHI')
FIELDS = ('magic','version','client_version','timestamp','uid','ip','session','gateway','cmd','body_length','sign_type','signature')
HEAD = 0x01234567
TAIL = 0x89abcdef
SEED = 0xf0e1d2c3
LIMIT = 4 * 1024 * 1024

def _entry(value):
    for _ in range(8):
        value=(value>>1) ^ (0xedb88323 if value & 1 else 0)
    return value

CRC_TABLE=tuple(_entry(i) for i in range(256))

def signature(body):
    """2.9 native reflected CRC, seed 0xf0e1d2c3, initial and final complement."""
    value=SEED ^ 0xffffffff
    for byte in body:
        value=CRC_TABLE[(value ^ byte) & 255] ^ (value >> 8)
    return value ^ 0xffffffff

def pack(cmd, body=b'', **fields):
    body = bytes(body)
    if len(body)>LIMIT: raise ValueError('body too large')
    h = dict(magic=HEAD, version=1, client_version=0, timestamp=0, uid=0, ip=0, session=0, gateway=0, cmd=cmd, body_length=len(body), sign_type=0, signature=0 if cmd==1 and not body else signature(body))
    if set(fields)-set(h): raise TypeError('unknown header fields: '+str(set(fields)-set(h)))
    h.update(fields)
    if h['body_length']!=len(body): raise ValueError('body_length mismatch')
    return HEADER.pack(*(h[n] for n in FIELDS))+body+struct.pack('!I',TAIL)

def extract(data):
    data=bytes(data); offset=0; out=[]
    while len(data)-offset>=HEADER.size:
        h=dict(zip(FIELDS, HEADER.unpack_from(data,offset)))
        if h['magic']!=HEAD: raise ValueError(f'bad magic at {offset}')
        if h['body_length']>LIMIT: raise ValueError(f'body too large at {offset}')
        end=offset+HEADER.size+h['body_length']
        if end+4>len(data): break
        body=data[offset+HEADER.size:end]
        tail=struct.unpack_from('!I',data,end)[0]
        if tail!=TAIL: raise ValueError(f'bad tail at {end}')
        hb=(h['cmd']==1 and not body and h['sign_type']==0 and h['signature']==0)
        computed=0 if h['cmd']==1 and not body else signature(body)
        status=('UNSUPPORTED_SIGN_TYPE' if h['sign_type'] != 0 else
                'VALID' if h['signature']==computed else 'INVALID')
        out.append({'offset':offset,'header':h,'body_hex':body.hex(),'tail':tail,
                    'signature_status':status, 'computed_signature':computed,
                    'signature_matches':status=='VALID', 'empty_heartbeat':hb})
        offset=end+4
    return out,data[offset:]

def parse(data):
    frames, rest=extract(data)
    if rest: raise ValueError(f'incomplete frame at {len(data)-len(rest)}')
    yield from frames

def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('stream'); a=ap.parse_args()
    with open(a.stream,'rb') as f: print(json.dumps(list(parse(f.read())),indent=2))
if __name__=='__main__': main()

"""Select a verified local movie for the JP custom tab. Never replace the supplied originals."""
from hashlib import sha256
import os
from pathlib import Path
import tempfile
from functools import lru_cache

KIANA=('Kiana_Gacha.mp4','96f869a70d656f0129e79f3e9e087d675280cd9c165af5ffdaab3489c3192be7')
MOVIES={'E25':KIANA, 'E28':KIANA,
        'E27':('Himeko_Gacha_Fix.mp4','27d0bb5e32adef0ef5a169e6e1ce8de623fd9cc34785d8e76e017b1afd36e1b6'),
        'E29':('2.9_Gacha.mp4','1ddb1497b4d67aee9ca9232da07981f90c8d8e008765285557bf485340bb844b')}
ACTIVE='B29_ActiveGacha.mp4'
INDEX_LINE=b'Video/B29_ActiveGacha.mp4\t1\n'
INDEX_SHA='794fc216218e0c6d90f20102faadb9e5470bf2a61ea808c8f724efa641f288f6'
_ready=False

def movie_dir():
    from com.chaquo.python import Python
    app=Python.getPlatform().getApplication()
    folder=Path(str(app.getExternalFilesDir(None).getAbsolutePath()))/'assets'/'Video'
    return folder if consume_index(folder) else None

def consume_index(folder):
    """After JP has loaded the index return the on-disk copy to the imported bytes."""
    global _ready
    index=folder/'Version.txt'
    raw=index.read_bytes()
    if raw.endswith(INDEX_LINE) and sha256(raw[:-len(INDEX_LINE)]).hexdigest()==INDEX_SHA:
        with tempfile.NamedTemporaryFile(dir=folder,delete=False) as out:
            scratch=Path(out.name)
        try:
            scratch.write_bytes(raw[:-len(INDEX_LINE)])
            os.replace(scratch,index)
        finally:
            scratch.unlink(missing_ok=True)
        _ready=True
    return _ready

@lru_cache(maxsize=12)
def digest(path,size,mtime,inode):
    if not 0<size<5000000:
        return None
    return sha256(path.read_bytes()).hexdigest()

def valid(path,expected):
    if not path.is_file(): return False
    stat=path.stat()
    return digest(path,stat.st_size,stat.st_mtime_ns,stat.st_ino)==expected

def prepare(key):
    try:
        folder=movie_dir()
        if folder is None or key not in MOVIES: return False
        name,expected=MOVIES[key]
        source=folder/name
        target=folder/ACTIVE
        if not valid(source,expected): return False
        if valid(target,expected): return True
        with tempfile.NamedTemporaryFile(dir=folder,delete=False) as tmp:
            scratch=Path(tmp.name)
        try:
            scratch.write_bytes(source.read_bytes())
            if not valid(scratch,expected): return False
            os.replace(scratch,target)
            return True
        finally:
            scratch.unlink(missing_ok=True)
    except ImportError:
        return False
    except Exception as exc:
        print('B29 supply static fallback',key,type(exc).__name__,str(exc))
        return False


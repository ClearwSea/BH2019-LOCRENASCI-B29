"""Maintainer-only inputs. BH3_B29_WORK points to the common temporary workspace."""
import os
import re
from pathlib import Path

WORK = Path(os.environ.get('BH3_B29_WORK') or Path(__file__).resolve().parents[1] / 'build')
REFERENCE = Path(os.environ.get('BH3_B29_REFERENCE') or WORK / 'bh3-2019-audit-20261210/ref-30/root')
LEGACY = Path(os.environ.get('BH3_B29_LEGACY') or WORK / 'bh3 2017')


def schema_source(source_dir, dest_dir):
    text = (source_dir / 'schema_extract.py').read_text(encoding='utf8')
    pattern = r'(?m)^p=pathlib\.Path\(r?["\x27][^"\x27\n]+["\x27]\)$'
    result, count = re.subn(pattern, lambda _: 'p=pathlib.Path(' + repr(str(dest_dir)) + ')', text)
    if count != 1:
        raise ValueError('Expected one schema output path assignment')
    dest_dir.mkdir(parents=True, exist_ok=True)
    return result

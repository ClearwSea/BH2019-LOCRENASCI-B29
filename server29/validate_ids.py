"""Rebuild the local save's catalog evidence from the read-only CN 2.9 CAB."""
import argparse
import hashlib
import json
import dev_paths29
from pathlib import Path
import sys

if '--gacha' in sys.argv:
    sys.argv.remove('--gacha')
    import validate_gacha_pools
    raise SystemExit(0)

if '--peripheral' in sys.argv:
    sys.argv.remove('--peripheral')
    from validate_peripherals import main
    main()
    raise SystemExit(0)

if '--home' in sys.argv:
    sys.argv.remove('--home')
    from validate_home import main
    main()
    raise SystemExit(0)

if '--growth' in sys.argv:
    sys.argv.remove('--growth')
    from validate_p9_growth import main
    main()
    raise SystemExit(0)

# Keep the inherited no-argument catalog behavior; select save-aware validation explicitly.
if "--save" in sys.argv:
    from validate_lv80 import validate
    from validate_shop import validate as validate_shop
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--save", type=Path, required=True)
    p.add_argument("--output", type=Path, default=Path(__file__).with_name("id_validation_lv80.json"))
    p.add_argument("--reference", type=Path, default=dev_paths29.REFERENCE)
    a = p.parse_args()
    validate_shop(a.save)
    validate(a.save, a.output, a.reference)
    raise SystemExit(0)

REFERENCE = dev_paths29.REFERENCE

RULES = {
    "AvatarData": ("avatarID", {101}, ("avatarID", "classID", "roleID", "avatarRegistryKey", "initialWeapon")),
    "WeaponData": ("ID", {20001}, ("ID", "weaponType", "baseType")),
    "StigmataData": ("ID", {30001}, ("ID", "baseType")),
    "ChapterData": ("chapterId", {1}, ("chapterId", "chapterMaxLevelID")),
    "StageData_Main": ("levelId", {10101}, ("levelId", "chapterId", "difficulty", "type", "teamNum")),
    "DressData": ("dressID", {50009, 50019}, ("dressID", "avatarIDList", "dressResource")),
    "CgData": ("CgID", {41001}, ("CgID", "initialUnlock", "CgPath", "CgPlayMode")),
    "PlayerLevelData": ("level", {1, 2}, ("level", "exp", "stamina")),
}

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output", type=Path, default=Path(__file__).with_name("id_validation.json"))
parser.add_argument("--reference", type=Path, default=REFERENCE)
options = parser.parse_args()
sys.path.insert(0, str(options.reference / "packages"))
import UnityPy
source = options.reference / "v29-excel.cab"
evidence = {}
for obj in UnityPy.load(str(source)).objects:
    if obj.type.name != "MonoBehaviour" or obj.peek_name() not in RULES:
        continue
    table = obj.read_typetree()
    name = table["m_Name"]
    key, ids, columns = RULES[name]
    matching = [row for row in table["itemList"] if row[key] in ids]
    if {row[key] for row in matching} != ids:
        raise ValueError(f"Missing required rows from {name}")
    evidence[name] = {
        "path_id": obj.path_id, "row_count": len(table["itemList"]),
        "matches": [{k: row[k] for k in columns} for row in matching],
        "meaning": "Rows confirmed in CN 2.9; JP equivalence and default ownership OPEN",
    }
if set(evidence) != set(RULES):
    raise ValueError(f"Tables absent: {set(RULES) - set(evidence)}")
if any(101 not in row["avatarIDList"] for row in evidence["DressData"]["matches"]):
    raise ValueError("DressData does not support avatar 101")

data = {
    "status": "Catalog evidence",
    "source": {"file": str(source), "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
               "provenance": "Decrypted external CN 2.9 excel_output; JP equivalence OPEN"},
    "records": evidence,
    "cg_41001": {
        "source": "JP CGModule.MarkCGIDFinish 0x39561AC and OnFinishGuideReportRsp 0x3955F80",
        "meaning": "Observed forced report is recorded as local CG completion; official rewards OPEN",
    },
}
options.output.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"Validated {len(evidence)}/{len(RULES)} tables from {source}")

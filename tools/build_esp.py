"""
Generateur binaire officiel TES4/Skyrim SE (Form Version 44, flag ESL 0x0200)
pour SkyrimNetTogetherBridge.esp :
  - Master : Skyrim.esm uniquement (zero risque de missing master)
  - FACT 0x000800 : SNTB_RemotePlayerFaction
  - QUST 0x000801 : SNTB_BridgeQuest (Start Game Enabled, script SNTB_Controller,
                    Alias 0 PlayerAlias -> PlayerRef 0x14 avec script SNTB_PlayerAlias)
"""
import os
import struct
import sys


def wstring(s: str) -> bytes:
    b = s.encode("utf-8")
    return struct.pack("<H", len(b)) + b


def zstring(s: str) -> bytes:
    return s.encode("utf-8") + b"\x00"


def subrecord(tag: bytes, data: bytes) -> bytes:
    assert len(tag) == 4
    return tag + struct.pack("<H", len(data)) + data


def record(tag: bytes, flags: int, form_id: int, subrecords_bytes: bytes, form_ver: int = 44) -> bytes:
    assert len(tag) == 4
    # Skyrim SE Record header = 24 bytes:
    # type(4), dataSize(4), flags(4), formID(4), timestamp/vc1(4), version(2), internalVer(2)
    header = struct.pack("<4sIIIIHH", tag, len(subrecords_bytes), flags, form_id, 0, form_ver, 0)
    return header + subrecords_bytes


def grup(label: bytes, group_type: int, content: bytes) -> bytes:
    assert len(label) == 4
    # GRUP header = 24 bytes: 'GRUP'(4), groupSize(4, includes header!), label(4), groupType(4), stamp(4), unknown(4)
    total_size = 24 + len(content)
    header = struct.pack("<4sI4sIII", b"GRUP", total_size, label, group_type, 0, 0)
    return header + content


def build_tes4_header(num_records: int, next_object_id: int) -> bytes:
    # HEDR: version(float=1.70), numRecords(uint32), nextObjectId(uint32)
    hedr = subrecord(b"HEDR", struct.pack("<fII", 1.70, num_records, next_object_id))
    cnam = subrecord(b"CNAM", zstring("Maxence"))
    snam = subrecord(b"SNAM", zstring("SkyrimNet Together Bridge - Native Coop Bridge for Skyrim Together Reborn & SkyrimNet"))
    mast = subrecord(b"MAST", zstring("Skyrim.esm"))
    data = subrecord(b"DATA", struct.pack("<Q", 0))
    # ESL Light Plugin flag = 0x00000200
    return record(b"TES4", 0x00000200, 0x00000000, hedr + cnam + snam + mast + data)


def build_fact_record(form_id: int) -> bytes:
    subs = b""
    subs += subrecord(b"EDID", zstring("SNTB_RemotePlayerFaction"))
    subs += subrecord(b"FULL", zstring("SkyrimNet Together Remote Player"))
    # Faction DATA: flags(uint32) = 0x00000001 (Hidden From PC)
    subs += subrecord(b"DATA", struct.pack("<I", 0x00000001))
    return record(b"FACT", 0x00000000, form_id, subs)


def build_qust_vmad(quest_form_id: int) -> bytes:
    # Papyrus VMAD v5, objectFormat=2 (Skyrim SE)
    # 1) Quest scripts (1 script: SNTB_Controller, 0 properties)
    vmad = struct.pack("<HHH", 5, 2, 1)
    vmad += wstring("SNTB_Controller") + struct.pack("<BH", 0, 0)

    # 2) Quest Fragment section:
    # unknown(1)=2, fragmentCount(2)=0, fileName(wstring="")
    vmad += struct.pack("<BH", 2, 0) + wstring("")

    # 3) Alias scripts section:
    # aliasCount(2) = 1
    vmad += struct.pack("<H", 1)
    # Alias object handle (objectFormat=2: unused(2), aliasId(2)=0, formId(4)=quest_form_id)
    vmad += struct.pack("<HHI", 0, 0, quest_form_id)
    # version(2)=5, objectFormat(2)=2, scriptCount(2)=1
    vmad += struct.pack("<HHH", 5, 2, 1)
    # Script: SNTB_PlayerAlias, status=0, propertyCount=1
    vmad += wstring("SNTB_PlayerAlias") + struct.pack("<BH", 0, 1)
    # Property: Controller (type=1 Object, status=1 Edited, objectFormat=2: unused=0, alias=-1/0xFFFF, formId=quest_form_id)
    vmad += wstring("Controller") + struct.pack("<BBHHI", 1, 1, 0, 0xFFFF, quest_form_id)
    return vmad


def build_qust_record(quest_form_id: int) -> bytes:
    subs = b""
    subs += subrecord(b"EDID", zstring("SNTB_BridgeQuest"))
    subs += subrecord(b"VMAD", build_qust_vmad(quest_form_id))
    subs += subrecord(b"FULL", zstring("SkyrimNet Together Bridge Controller"))
    # DNAM: flags(uint16) = 0x0111 (StartGameEnabled=0x0001 | AllowRepeatedStages=0x0008 | 0x0100),
    # priority(uint8)=60, formVerUnused(uint8)=0, unknown(uint32)=0, questType(uint32)=0
    subs += subrecord(b"DNAM", struct.pack("<HBBII", 0x0111, 60, 0, 0, 0))
    # ANAM: nextAliasId = 1
    subs += subrecord(b"ANAM", struct.pack("<I", 1))
    # Alias 0: PlayerAlias forced to PlayerRef (0x00000014)
    subs += subrecord(b"ALST", struct.pack("<I", 0))
    subs += subrecord(b"ALID", zstring("PlayerAlias"))
    subs += subrecord(b"FNAM", struct.pack("<I", 0x00000000))
    subs += subrecord(b"ALFR", struct.pack("<I", 0x00000014))
    subs += subrecord(b"VTCK", struct.pack("<I", 0x00000000))
    subs += subrecord(b"ALED", b"")
    return record(b"QUST", 0x00000000, quest_form_id, subs)


def validate_esp(path: str):
    data = open(path, "rb").read()
    pos = 0
    rec_count = 0
    while pos < len(data):
        tag = data[pos : pos + 4]
        size = struct.unpack_from("<I", data, pos + 4)[0]
        if tag == b"GRUP":
            label = data[pos + 8 : pos + 12]
            print(f"  [VALID] GRUP {label.decode('ascii')} total_size={size}")
            # Descend into GRUP
            end = pos + size
            pos += 24
            while pos < end:
                rtag = data[pos : pos + 4]
                rsize, rflags, rfid = struct.unpack_from("<III", data, pos + 4)
                print(f"    [VALID] {rtag.decode('ascii')} FormID=0x{rfid:08X} flags=0x{rflags:04X} size={rsize}")
                pos += 24 + rsize
                rec_count += 1
            assert pos == end, f"GRUP boundary mismatch: {pos} != {end}"
        else:
            rflags, rfid = struct.unpack_from("<II", data, pos + 8)
            print(f"  [VALID] {tag.decode('ascii')} FormID=0x{rfid:08X} flags=0x{rflags:04X} size={size}")
            pos += 24 + size
    assert pos == len(data), f"EOF mismatch: {pos} != {len(data)}"
    print(f"[OK] Binary TES4/Skyrim SE ESL validation passed! ({len(data)} bytes, {rec_count} records)")


def main():
    out_path = sys.argv[1] if len(sys.argv) > 1 else "SkyrimNetTogetherBridge.esp"
    fact_rec = build_fact_record(0x00000800)
    qust_rec = build_qust_record(0x00000801)
    g_fact = grup(b"FACT", 0, fact_rec)
    g_qust = grup(b"QUST", 0, qust_rec)
    # numRecords in HEDR includes top-level GRUPs + records (2 GRUPs + 2 records = 4)
    tes4 = build_tes4_header(num_records=4, next_object_id=0x00000802)

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(tes4 + g_fact + g_qust)
    print(f"Generated {out_path}")
    validate_esp(out_path)


if __name__ == "__main__":
    main()

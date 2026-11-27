#!/usr/bin/env python3
import struct
import sys
from pathlib import Path

PROG_TYPES = {0: "PS", 1: "VS", 2: "GS", 3: "HS", 4: "DS", 5: "CS"}
COMP_TYPES = {0: "unknown", 1: "uint32", 2: "sint32", 3: "float32"}
SYS_VALS = {
    0: "NONE", 1: "POS", 2: "CLIP_DIST", 3: "CULL_DIST", 4: "RT_INDEX", 5: "VP_INDEX",
    6: "VERT_ID", 7: "PRIM_ID", 8: "INST_ID", 9: "IS_FRONT", 10: "SAMPLE_IDX",
    64: "TARGET", 65: "DEPTH", 66: "COVERAGE",
}
PRIM_NAMES = {
    1: "point", 2: "line", 3: "triangle", 6: "line_adj", 7: "triangle_adj",
}
TOPO_NAMES = {1: "pointlist", 3: "linestrip", 5: "trianglestrip"}


def read_cstr(buf: bytes, off: int) -> str:
    end = buf.find(b"\x00", off)
    return buf[off:end].decode("ascii", errors="replace") if end != -1 else ""


def parse_sig(data: bytes, tag: str) -> list[dict]:
    count, _ = struct.unpack_from("<II", data, 0)
    out = []
    stride = 24 if tag in ("ISGN", "OSGN") else 28 if tag == "OSG5" else 32
    pos = 8
    for _ in range(count):
        if tag in ("ISGN", "OSGN"):
            name_off, sem_idx, sys_val, comp_type, reg, mask, rw_mask, _pad = struct.unpack_from("<IIIIIBBH", data, pos)
            stream = 0
        elif tag == "OSG5":
            stream, name_off, sem_idx, sys_val, comp_type, reg, mask, rw_mask, _pad = struct.unpack_from("<IIIIIIBBH", data, pos)
        else:
            stream, name_off, sem_idx, sys_val, comp_type, reg, mask, rw_mask, _pad, min_prec = struct.unpack_from("<IIIIIIBHI", data, pos) if False else struct.unpack_from("<IIIIIIBBHI", data, pos)
        pos += stride
        out.append({
            "stream": stream,
            "semantic": f"{read_cstr(data, name_off)}[{sem_idx}]",
            "sys": SYS_VALS.get(sys_val, f"SV({sys_val})"),
            "type": COMP_TYPES.get(comp_type, str(comp_type)),
            "reg": reg,
            "mask": "".join(c for i, c in enumerate("xyzw") if mask & (1 << i)),
            "rw_mask": "".join(c for i, c in enumerate("xyzw") if rw_mask & (1 << i)),
            "mask_bits": mask,
            "rw_bits": rw_mask,
        })
    return out


def parse_shex(data: bytes) -> dict:
    ver, dword_len = struct.unpack_from("<II", data, 0)
    ptype = PROG_TYPES.get((ver >> 16) & 0xFFFF, str((ver >> 16) & 0xFFFF))
    major, minor = (ver >> 4) & 0xF, ver & 0xF
    info = {
        "stage": ptype,
        "sm": f"{major}.{minor}",
        "dwords": dword_len,
        "gs_in": None,
        "gs_out": None,
        "gs_max_verts": None,
        "gs_instances": None,
        "loops": 0,
        "emits": 0,
        "cuts": 0,
        "uav_dcls": 0,
        "streams": 0,
    }
    i = 2
    while i < dword_len and i * 4 + 4 <= len(data):
        tok = struct.unpack_from("<I", data, i * 4)[0]
        op = tok & 0x7FF
        if op == 0x5C:  # DCL_GS_OUTPUT_PRIMITIVE_TOPOLOGY
            info["gs_out"] = TOPO_NAMES.get((tok >> 11) & 0x3F, str((tok >> 11) & 0x3F))
        elif op == 0x5D:  # DCL_INPUT_PRIMITIVE
            info["gs_in"] = PRIM_NAMES.get((tok >> 11) & 0x3F, str((tok >> 11) & 0x3F))
        elif op == 0x5E and i + 1 < dword_len:  # DCL_MAX_OUTPUT_VERTEX_COUNT
            info["gs_max_verts"] = struct.unpack_from("<I", data, (i + 1) * 4)[0]
        elif op == 0x70 and i + 1 < dword_len:  # DCL_GS_INSTANCE_COUNT
            info["gs_instances"] = struct.unpack_from("<I", data, (i + 1) * 4)[0]
        elif op == 0x30:  # LOOP
            info["loops"] += 1
        elif op in (0x3D, 0x3F, 0x75, 0x77):  # EMIT / EMITTHENCUT / EMIT_STREAM / EMITTHENCUT_STREAM
            info["emits"] += 1
        elif op in (0x3E, 0x76):  # CUT / CUT_STREAM
            info["cuts"] += 1
        elif op in (0x9C, 0x9D, 0x9E, 0xA0, 0xA1):  # UAV typed/raw/structured
            info["uav_dcls"] += 1
        elif op == 0x6F:  # DCL_STREAM
            info["streams"] += 1

        if op == 0x6A:  # CUSTOMDATA
            step = struct.unpack_from("<I", data, (i + 1) * 4)[0] if i + 1 < dword_len else 1
        else:
            step = max(1, (tok >> 24) & 0x7F)
        i += step
    return info


def parse_dxbc(path: Path) -> dict:
    raw = path.read_bytes()
    if raw[:4] != b"DXBC":
        return {"error": "not DXBC"}
    chunk_count = struct.unpack_from("<I", raw, 28)[0]
    offsets = struct.unpack_from(f"<{chunk_count}I", raw, 32)
    res = {"size": len(raw), "chunks": {}}
    for off in offsets:
        tag = raw[off:off + 4].decode("ascii", errors="replace")
        clen = struct.unpack_from("<I", raw, off + 4)[0]
        cdata = raw[off + 8:off + 8 + clen]
        if tag in ("ISGN", "OSGN", "ISG1", "OSG1", "OSG5"):
            res["chunks"][tag] = parse_sig(cdata, tag)
        elif tag in ("SHDR", "SHEX"):
            res["chunks"][tag] = parse_shex(cdata)
    return res


def fmt_sig(rows: list[dict]) -> str:
    return ", ".join(
        f"s{r['stream']}:r{r['reg']}.{r['mask']}(rw={r['rw_mask']},{r['semantic']},{r['sys']},{r['type']})"
        for r in rows
    )


def main():
    dump_dir = Path(sys.argv[1])
    triples = [
        ("GEOM_FAIL_user_reg0_0_A", ["bf5c577cbe9b6ea14bc8ee0230fcf9a49cd19784", "1f3d6dbce282a8e57ec0602ef1410572c9218087", "30c415e0da7e62ebdd7e9b571d3e49aa55e7cb4f"]),
        ("GEOM_FAIL_user_reg0_0_B", ["bf5c577cbe9b6ea14bc8ee0230fcf9a49cd19784", "1f3d6dbce282a8e57ec0602ef1410572c9218087", "fc0d9b94118286d77b84bbad398876e8116d5f59"]),
        ("GEOM_FAIL_user_reg2_0_A", ["139d820427be003d50092d9fb847297b8953d278", "c0ba2dbdbb944be0b2819960c413fe541abf41fa", "d22956c36254038018ec81d6deff772f9771d7a2"]),
        ("GEOM_FAIL_user_reg2_0_B", ["e359ee22be02e381c16809bdbb9a78da4b15fe4a", "c0ba2dbdbb944be0b2819960c413fe541abf41fa", "0c03fd0985dbf8c763a26fdcc14e1715bd292c62"]),
        ("HANG_CB64117_A", ["5918024cd57c852ebe712eea8bdb632f7dad3011", "d1cea162edf2dc02664c060263bba248ebe53d42", "f364efa2307a16e221b18b4c1ed848a3a23c2ec9"]),
        ("HANG_CB64117_B", ["5f18523f0f682973df278c3ac8ed239d65d262d0", "5be4b31cdc234551d90708c5ff05b46091577c68", "1bc36127a873520fbe7253d104064374b03b93d2"]),
    ]
    for label, hashes in triples:
        print(f"=== {label} ===")
        stages = []
        for stage, h in zip(("VS", "GS", "PS"), hashes):
            p = dump_dir / f"{h}.dxbc"
            if not p.exists():
                print(f"  [{stage}] {h}: MISSING")
                stages.append(None)
                continue
            info = parse_dxbc(p)
            stages.append(info)
            shex = info["chunks"].get("SHEX") or info["chunks"].get("SHDR") or {}
            print(f"  [{stage}] {h} ({info['size']} B) {shex}")
            for k in ("ISGN", "ISG1", "OSGN", "OSG5", "OSG1"):
                if k in info["chunks"]:
                    print(f"    {k}: {fmt_sig(info['chunks'][k])}")
        if stages[1] and stages[2]:
            gs_out = next((stages[1]["chunks"][k] for k in ("OSG1", "OSG5", "OSGN") if k in stages[1]["chunks"]), [])
            ps_in = next((stages[2]["chunks"][k] for k in ("ISG1", "ISGN") if k in stages[2]["chunks"]), [])
            gs_regs = {(r["stream"], r["reg"]): r for r in gs_out if r["sys"] == "NONE"}
            for pr in ps_in:
                if pr["sys"] != "NONE":
                    continue
                gr = gs_regs.get((pr["stream"], pr["reg"]))
                if not gr:
                    print(f"  -> DIFF PS input r{pr['reg']}.{pr['mask']} ({pr['semantic']}) MISSING from GS output!")
                elif (gr["mask_bits"] & pr["mask_bits"]) != pr["mask_bits"]:
                    print(f"  -> DIFF PS input r{pr['reg']}.{pr['mask']} partially missing in GS output r{gr['reg']}.{gr['mask']}")


if __name__ == "__main__":
    main()

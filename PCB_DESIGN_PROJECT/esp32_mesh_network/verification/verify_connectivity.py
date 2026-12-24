#!/usr/bin/env python3
"""Independent connectivity/footprint audit of the generated KiCad schematic.

Compares the canonical circuit-synth JSON netlist against the KiCad-exported
netlist by node set, per child sheet.  Net names are intentionally ignored for
comparison because KiCad may prefix or auto-name wired nets.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
JSON_PATH = PROJECT / "esp32_mesh_network.json"
NETLIST_PATH = HERE / "netlist.net"
STOCK_FP = Path("/usr/share/kicad/footprints")

NC_PINS = {
    "sensor": {
        "esp": ["4", "5", "6", "7", "8", "9", "10", "11", "13", "14", "16", "23", "24", "27", "28", "29", "30", "31"],
        "tmp": ["3"],
        "acc": ["9", "13", "15", "16"],
    },
    "gateway": {
        "esp": ["4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "16", "23", "27", "28", "29", "30", "31", "33", "36", "37"],
        "cp": ["1", "2", "11", "12", "13", "14", "15", "16", "17", "18", "19", "20", "21", "22", "23", "24", "27", "28"],
        "usb": ["A8", "B8"],
        "buck": ["8"],
    },
}


def parse_components(text: str):
    """Return {ref: {'value','footprint'}} from the kicadsexpr netlist."""
    start = text.index("\n\t(components\n")
    end = text.index("\n\t(libparts\n")
    section = text[start:end]
    comps = {}
    for m in re.finditer(
        r'\n\t\t\(comp\n\t\t\t\(ref "([^"]+)"\)\n\t\t\t\(value "([^"]*)"\)\n\t\t\t\(footprint "([^"]*)"\)',
        section,
    ):
        comps[m.group(1)] = {"value": m.group(2), "footprint": m.group(3)}
    return comps


def parse_nets(text: str):
    """Return list of {'name', 'nodes': set[(ref,pin)]} from kicadsexpr netlist."""
    start = text.index("\n\t(nets\n")
    section = text[start:]
    nets = []
    for m in re.finditer(r'\n\t\t\(net\n(.*?)\n\t\t\)', section, re.S):
        block = m.group(1)
        nm = re.search(r'\(name "([^"]*)"\)', block)
        if not nm:
            continue
        nodes = set(re.findall(r'\(node\s*\(ref "([^"]+)"\)\s*\(pin "([^"]+)"\)', block))
        nets.append({"name": nm.group(1), "nodes": frozenset(nodes)})
    return nets


def main() -> int:
    data = json.loads(JSON_PATH.read_text())
    text = NETLIST_PATH.read_text()
    exported = parse_nets(text)
    comps = parse_components(text)
    children = data["subcircuits"]
    problems: list[str] = []

    # 1. Component coverage: refs, values, footprints.
    canonical_physical = {}
    canonical_flags = set()
    for child in children:
        for ref, comp in child["components"].items():
            if ref.startswith("#"):
                canonical_flags.add(ref)
            else:
                canonical_physical[ref] = comp
    if set(comps) != set(canonical_physical):
        problems.append(
            f"component ref mismatch: missing={sorted(set(canonical_physical)-set(comps))} "
            f"extra={sorted(set(comps)-set(canonical_physical))}"
        )
    missing_fp = []
    for ref, comp in canonical_physical.items():
        exp = comp["footprint"]
        if ref in comps and comps[ref]["footprint"] != exp:
            problems.append(f"{ref}: footprint {comps[ref]['footprint']} != {exp}")
        if not exp:
            missing_fp.append(ref)
            continue
        lib, fp = exp.split(":", 1)
        path = STOCK_FP / f"{lib}.pretty" / f"{fp}.kicad_mod"
        if not path.is_file():
            missing_fp.append(f"{ref}:{exp}")
    if missing_fp:
        problems.append(f"missing footprint files/assignments: {missing_fp}")

    # 2. Per-child net node-set comparison.
    net_by_nodes = {}
    for net in exported:
        net_by_nodes.setdefault(net["nodes"], []).append(net["name"])

    canonical_pin_owner: dict[tuple[str, str], str] = {}
    checked_nets = 0
    checked_pins = 0
    for child in children:
        cname = child["name"]
        prefix = f"/{cname}/"
        exported_child = [n for n in exported if n["name"].startswith(prefix)]
        expected_nets = {}
        for nname, net in child["nets"].items():
            nodes = frozenset(
                (c["component"], str(c["pin"]["number"]))
                for c in net["nodes"]
                if not c["component"].startswith("#")
            )
            expected_nets[nname] = nodes
            for ref, pin in nodes:
                canonical_pin_owner[(ref, pin)] = cname
        for nname, nodes in expected_nets.items():
            checked_nets += 1
            checked_pins += len(nodes)
            matches = [n for n in exported_child if n["nodes"] == nodes]
            if not matches:
                problems.append(f"{cname}: net {nname} node-set not found in KiCad netlist")
            elif len(matches) != 1:
                problems.append(f"{cname}: net {nname} matched multiple KiCad nets: {[m['name'] for m in matches]}")
            elif not matches[0]["name"].endswith("/" + nname):
                problems.append(
                    f"{cname}: net {nname} matched KiCad net with unexpected name {matches[0]['name']}"
                )
        # No cross-child leakage: every net under this prefix must use only refs in this child.
        child_refs = set(child["components"])
        for n in exported_child:
            leaks = {r for r, _ in n["nodes"] if r not in child_refs and not r.startswith("#")}
            if leaks:
                problems.append(f"{cname}: net {n['name']} has foreign refs {sorted(leaks)}")

    # 3. Isolation: no exported net contains refs belonging to two different children.
    ref_child = {}
    for child in children:
        for ref in child["components"]:
            ref_child[ref] = child["name"]
    for net in exported:
        owners = {ref_child.get(r) for r, _ in net["nodes"] if not r.startswith("#")}
        owners.discard(None)
        if len(owners) > 1:
            problems.append(f"cross-sheet net {net['name']}: {sorted(owners)}")

    # 4. Every physical pin is either on exactly one canonical net or is in the NC list.
    for child in children:
        cname = child["name"]
        refs = child["components"]
        is_sensor = cname.startswith("Sensor_Node_")
        num = int(re.search(r"(\d+)$", cname).group(1))
        base = num * 100 if is_sensor else 500 + num * 100
        nc_map = NC_PINS["sensor" if is_sensor else "gateway"]
        nc = set()
        if is_sensor:
            nc |= {(f"U{base+4}", p) for p in nc_map["esp"]}
            nc |= {(f"U{base+5}", p) for p in nc_map["tmp"]}
            nc |= {(f"U{base+6}", p) for p in nc_map["acc"]}
        else:
            nc |= {(f"U{base+2}", p) for p in nc_map["esp"]}
            nc |= {(f"U{base+3}", p) for p in nc_map["cp"]}
            nc |= {(f"J{base+1}", p) for p in nc_map["usb"]}
            nc |= {(f"U{base+1}", p) for p in nc_map["buck"]}
        for ref, comp in refs.items():
            if ref.startswith("#"):
                continue
            for pin in comp["pins"]:
                pnum = str(pin["pin_id"])
                key = (ref, pnum)
                on_canonical = key in canonical_pin_owner
                should_nc = key in nc
                ptype = pin.get("func", "")
                if on_canonical and should_nc:
                    problems.append(f"{ref}.{pnum}: both connected and listed as NC")
                if not on_canonical and not should_nc and ptype != "no_connect":
                    problems.append(f"{ref}.{pnum} ({pin.get('name')}): neither connected nor marked NC")
                if ptype == "no_connect" and on_canonical:
                    problems.append(f"{ref}.{pnum}: no_connect pin connected to a net")

    print(json.dumps({
        "children": [c["name"] for c in children],
        "physical_components_total": len(canonical_physical),
        "physical_components_by_sheet": {c["name"]: sum(1 for r in c["components"] if not r.startswith("#")) for c in children},
        "canonical_nets_checked": checked_nets,
        "canonical_connections_checked": checked_pins,
        "exported_nets": len(exported),
        "canonical_pwr_flag_symbols": len(canonical_flags),
        "problems": problems,
    }, indent=2))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0
"""Generate a qcom-ptool style partition.xml from gadget.yaml.

gadget.yaml is the source of truth: one volume per UFS LUN (ufs-lun<N>), the
partitions, their order, sizes, types and the images to flash come from it.
Qualcomm only partition flags (readonly, bootable, dontautomount, ...), which
gadget.yaml has no place for, are taken from a reference partition xml by LUN
and partition name, if the firmware bundle ships one. Without one, or for a
partition not in it, LUN 0 is writable and the firmware LUNs are readonly.

The generated file is the input of ptool, which creates gpt_*.bin, patch<N>.xml
and rawprogram<N>.xml.

usage:
  gen-partition-xml.py --gadget gadget.yaml --ref ref.xml --out partition.xml
                       [--images DIR]
  gen-partition-xml.py --gadget gadget.yaml --list-images
      prints the images gadget.yaml refers to in content entries
  gen-partition-xml.py --gadget gadget.yaml --partition-number NAME
      prints <lun>:<partition number> (1 based), as U-Boot addresses it
"""
import argparse
import math
import os
import re
import sys
import xml.etree.ElementTree as ET

import yaml

SECTOR = 4096
# Where qcom-ptool puts the first partition of a LUN with 4 KiB sectors (right
# after the GPT header area), same as the stock layout. There is no way to
# change it, offsets in gadget.yaml are checked against it.
FIRST_SECTOR = 6
FLAGS = ("bootable", "readonly", "dontautomount", "system")
# partitions snapd creates at install time, no image is flashed for them
SNAPD_CREATED = ("system-boot", "system-save", "system-data")


def die(msg):
    sys.exit(f"gen-partition-xml: {msg}")


def parse_size(value):
    m = re.fullmatch(r"(\d+)\s*([KMG]?)B?", str(value).strip(), re.I)
    if not m:
        die(f"cannot parse size {value!r}")
    mult = {"": 1, "K": 1 << 10, "M": 1 << 20, "G": 1 << 30}[m.group(2).upper()]
    return int(m.group(1)) * mult


def load_luns(gadget):
    with open(gadget) as f:
        data = yaml.safe_load(f)
    luns = {}
    for name, vol in data["volumes"].items():
        m = re.fullmatch(r"ufs-lun(\d+)", name)
        if not m:
            die(f"volume {name!r} is not named ufs-lun<N>")
        luns[int(m.group(1))] = vol.get("structure", [])
    return luns


def load_reference(path):
    """(lun, label) -> flags and label -> flags from the reference xml."""
    by_lun, by_label = {}, {}
    if not path:
        return by_lun, by_label
    root = ET.parse(path).getroot()
    for lun, phys in enumerate(root.findall("physical_partition")):
        for p in phys.findall("partition"):
            flags = {k: p.get(k).strip() for k in FLAGS if p.get(k) is not None}
            by_lun[(lun, p.get("label"))] = flags
            by_label.setdefault(p.get("label"), flags)
    return by_lun, by_label


def partition_number(luns, name):
    for lun, structure in sorted(luns.items()):
        for i, s in enumerate(structure, 1):
            if s.get("name") == name:
                return f"{lun}:{i}"
    die(f"no partition named {name!r} in gadget.yaml")


def content_images(luns):
    return sorted({os.path.basename(c["image"]) for structure in luns.values()
                   for s in structure for c in s.get("content", []) or [] if "image" in c})


def generate(luns, ref, images):
    by_lun, by_label = ref
    out = ['<?xml version="1.0"?>', "", "<configuration>", "    <parser_instructions>",
           "        WRITE_PROTECT_BOUNDARY_IN_KB=0",
           f"        SECTOR_SIZE_IN_BYTES = {SECTOR}",
           "        GROW_LAST_PARTITION_TO_FILL_DISK=true",
           "    </parser_instructions>", ""]
    seen_images = []
    for lun in range(max(luns) + 1):
        structure = luns.get(lun, [])
        out.append(f'    <!-- LUN {lun} -->')
        out.append("    <physical_partition>")
        sector = FIRST_SECTOR
        for s in structure:
            name = s["name"]
            size = parse_size(s["size"])
            if "offset" in s and parse_size(s["offset"]) != sector * SECTOR:
                die(f"ufs-lun{lun}/{name}: offset {s['offset']} does not match the "
                    f"position {sector * SECTOR} the partition table puts it at "
                    "(partitions are laid out back to back, starting at sector "
                    f"{FIRST_SECTOR}); fix the offset or the sizes before it")
            sector += math.ceil(size / SECTOR)

            filename = ""
            sparse = False
            for c in s.get("content", []) or []:
                if "image" in c:
                    filename = os.path.basename(c["image"])
                    seen_images.append(filename)
            if not filename and s.get("role") not in SNAPD_CREATED and \
                    (s.get("filesystem") or s.get("role") == "system-boot-state"):
                # image provided by uc-image, which writes filesystem images
                # sparse; qdl unpacks those for sparse="true", and writes a file
                # which is not sparse as it is when it has the partition's size.
                # The boot state is a raw U-Boot environment.
                filename = f"{name}.img"
                sparse = bool(s.get("filesystem"))

            flags = by_lun.get((lun, name)) or by_label.get(name) or {}
            attrs = {"readonly": "true" if lun else "false", "bootable": "false"}
            attrs.update(flags)
            attrs["sparse"] = "true" if sparse else "false"
            attr_str = " ".join(f'{k}="{v}"' for k, v in attrs.items())
            size_kb = math.ceil(size / 1024)
            out.append(f'        <partition label="{name}" size_in_kb="{size_kb}" '
                       f'type="{s["type"]}" {attr_str} filename="{filename}"/>')
        if lun > 0 and structure:
            # grown to fill the LUN
            out.append('        <partition label="last_parti" size_in_kb="0" '
                       'type="00000000-0000-0000-0000-000000000000" bootable="false" '
                       'readonly="true" filename=""/>')
        out.append("    </physical_partition>")
        out.append("")
    out.append("</configuration>")

    if images:
        missing = sorted({i for i in seen_images if not os.path.exists(os.path.join(images, i))})
        if missing:
            die("images referenced by gadget.yaml are missing in %s: %s" % (images, ", ".join(missing)))
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gadget", required=True)
    ap.add_argument("--ref", help="reference partition xml for the Qualcomm partition flags")
    ap.add_argument("--out")
    ap.add_argument("--images", help="directory the content images of gadget.yaml have to be in")
    ap.add_argument("--partition-number", metavar="NAME")
    ap.add_argument("--list-images", action="store_true")
    args = ap.parse_args()

    luns = load_luns(args.gadget)
    if args.partition_number:
        print(partition_number(luns, args.partition_number))
        return
    if args.list_images:
        print("\n".join(content_images(luns)))
        return
    if not args.out:
        die("--out is required")
    xml = generate(luns, load_reference(args.ref), args.images)
    with open(args.out, "w") as f:
        f.write(xml)


if __name__ == "__main__":
    main()

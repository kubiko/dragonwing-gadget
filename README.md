# Rubik Pi 3 gadget snap (Qualcomm QCS6490)

Ubuntu Core gadget snap for the [Rubik Pi 3](https://www.rubikpi.ai/) (QCS6490 /
QCM6490 / Kodiak / SC7280), snap name `rubik-pi3`. It is the gadget for the
Qualcomm RB3 Gen 2 development kit with the board's boot assets, U-Boot build and
LUN 6 added.

## Boot chain

```
PBL -> XBL (Qualcomm, prebuilt) -> TF-A BL2   [tz partition]      replaces Qualcomm TZ
                                   -> TF-A BL31 + OP-TEE OS (BL32) + U-Boot (BL33)
                                                                  [uefi partition, fip.elf]
                                   -> Linux (kernel snap)
```

| component | source | built here |
|---|---|---|
| OP-TEE OS 4.11.0 (`PLATFORM=qcom`, flavor `kodiak`) | upstream | yes |
| TF-A v2.15.0 (`PLAT=rb3gen2`, same SoC memory map, `SPD=opteed`) | upstream | yes |
| U-Boot `qcm-uc` (`qcom_qcs6490_rubikpi3_defconfig` + `tfa-optee.config` + `board/u-boot.config`, the Ubuntu Core policy) with the boot env of the gadget, FIT signature check and redundant env on SCSI | [fork](https://git.launchpad.net/~ondrak/+git/u-boot) | yes |
| fTPM TA (optee_ftpm 4.11.0 + ms-tpm-20-ref), early TA in OP-TEE | upstream | yes |
| optee-client (`tee-supplicant`, libckteec), rsa-key-manager | upstream / optee-uc-fde | yes |
| `libqtisec.a` (TF-A links this Qualcomm secure library) | coreboot/qc_blobs, pinned + sha256 | pulled |
| xbl, xbl_config, aop, hyp, devcfg, shrm, cpucp, imagefv, uefisecapp, programmer, ... | [rubikpi-ai/boot-assets](https://github.com/rubikpi-ai/boot-assets) (QLI 2.1.1), pinned commit | pulled |
| Rubik Pi 3 board data: `cdt.bin`, `rubikpi_config.img`, `rubikpi_dtso.img`, `devcfg_full.img` | same | pulled |

Boot state is stored with snapd's `ubootpart` bootloader in the
`ubuntu-boot-state` partition (`role: system-boot-state`), as a redundant
environment.

U-Boot boots from its built in environment, the gadget's `board/u-boot.env`,
which the build puts in U-Boot's board directory; there is no `boot.scr`. It
loads the kernel snap's UKI and the FIT with the device trees of the board's
SoC, `dtbs/dtbs-qcs6490.img` (`UBOOT_FIT_IMAGE` in `board/board.conf`), from
`ubuntu-seed` or `ubuntu-boot`. The env boots from partitions of LUN 0 by
number, which the build fills in from `gadget.yaml`.

## Repository layout

```
gadget.yaml            partitions of all UFS LUNs, one volume per LUN (single source of truth)
snap/snapcraft.yaml    board independent build recipe + apps/slots/plugs
snap/hooks/            tee / secure-storage / hardware-observe / prepare-device hooks
glue/                  generate-hw-id-key and p11tool/pkcs11-tool wrappers
p11-manager/           p11-kit server manager (Rust)
board/board.conf       board constants sourced by the parts (TF-A plat, OP-TEE flavor, ...)
board/u-boot.config    snap specific U-Boot config fragment
sign-boot-assets       signing step (see below)
tools/gen-partition-xml.py  gadget.yaml -> partition.xml (input of ptool)
tools/flashall         qdl wrapper, shipped in the snap
```

Services: `tee-supplicant`, `p11-kit-server-0`..`-2` (one p11-kit server per
OP-TEE pkcs11 slot, socket activated), `generate-hw-id-key` (same behaviour and interface wiring
as `imx-gadget`).

### Adding another QCS6490 board

Branch (this branch is the Rubik Pi 3 one) and change only:

1. `board/board.conf` - `TFA_PLAT`, memory regions, OP-TEE flavor, U-Boot defconfig and extra kernel command line options (`UBOOT_EXTRA_BOOTARGS`), firmware names and source.
2. `board/u-boot.config` - Ubuntu Core's U-Boot policy and the board's U-Boot settings;
   `board/u-boot.env`, the boot env; `board/u-boot-ubuntu-core.dtsi`, the OP-TEE
   node and the FIT key of U-Boot's device tree.
3. `gadget.yaml` - partition layout of every LUN (volumes `ufs-lun<N>`).
4. `snap/snapcraft.yaml` - `name`, `title`, `summary` only.

The partition table, flash files, env partition number, signing and the
OP-TEE / p11-kit pieces are all derived from these.

## Building

Needs `snapcraft`. The signed Qualcomm firmware (xbl, aop, hyp, devcfg, shrm,
cpucp, imagefv, programmer) and the Rubik Pi 3 board images are fetched from
<https://github.com/rubikpi-ai/boot-assets> (`BOOT_ASSETS_GIT`, pinned to
`BOOT_ASSETS_COMMIT` in `board/board.conf`). `devcfg_full.img` is a Git LFS
object, so `git-lfs` is a build package. A board can instead set
`BOOT_ASSETS_URL` and `BOOT_ASSETS_SHA256` for an archive. The bundle's
`SHA256SUMS` is checked if it has one. The firmware is under the Qualcomm
license in that repository's `LICENSE.txt`, which allows redistribution of the
binaries only for platforms with Qualcomm chipsets.

```
snapcraft pack        # or lxd_snapcraft --verbose
```

To use other firmware, put the same files in a directory (or archive) and either set
`QCS6490_GADGET_SNAP_BOOT_ASSETS` to the directory/archive/URL, or, for
`lxd_snapcraft` which does not pass the environment into the container, put it
in a git ignored `boot-assets/` directory in the project.

## Partitioning

`gadget.yaml` defines every partition of every UFS LUN (one volume `ufs-lun<N>`
per LUN, back to back from sector 6, 4 KiB sectors, offsets are checked).
At build time:

1. `tools/gen-partition-xml.py` writes `partition.xml` from `gadget.yaml`. The
   Qualcomm only flags (`readonly`, `bootable`, `dontautomount`) come from a
   `partition_ufs*.xml` if the bundle has one, matched by name. Without one, as
   here, the firmware LUNs are readonly, which is what the stock tables have. It also checks
   that every `content: image:` exists.
2. [`qcom-ptool`](https://github.com/qualcomm-linux/qcom-ptool) (`ptool`, pinned commit) turns it into `gpt_*.bin`, `rawprogram<N>.xml` and `patch<N>.xml` for
   all LUNs.

So adding, resizing or reordering a partition only means editing `gadget.yaml`.
The bundle's own `tz.mbn`, `uefi.elf`, partition tables and rawprogram/patch
files are not used.

## Signing the boot assets

`sign-assets` signs the two images this gadget builds: BL2 as `tz`, the FIP ELF as `aboot`.

| `QCS6490_GADGET_SNAP_SIGN` | behaviour |
|---|---|
| `qtestsign` (default) | open source [qtestsign](https://github.com/msm8916-mainline/qtestsign) (`-v6`) test signature. Works only on devices with firmware secure boot **not** fused (not verified for the Rubik Pi 3). U-Boot does not ask TrustZone for the secure boot state. Version `26-1-test`. |
| `custom` | runs `$QCS6490_GADGET_SNAP_SIGNER <tz\|aboot> <unsigned in> <signed out>`, for production keys (e.g. Qualcomm sectools v2, which is not open source and is not included). Version `26-1-secure`. |
| `none` | no signing; the snap version gets `-unsigned` and ships `*.nonsecure` copies. |

An unsigned snap can be signed later, a signed one is refused:

```
./sign-boot-assets sign-repack --gadget-snap rubik-pi3_*.snap \
    [--backend custom --signer <exe>] [--qtestsign <qtestsign.py>]
```

## Flashing

Boot the board into EDL, unpack the gadget snap, put the images `uc-image`
produced (`ubuntu-seed.img`, `ubuntu-boot-state.img`, `partner.img`,
`secure-storage.img`) in
`blobs/`, then run `blobs/flashall` ([qdl](https://github.com/linux-msm/qdl) is needed).
`--lun0-only` / `--firmware-only` limit what is written.

The filesystem images `uc-image` writes are sparse, and the generated
`rawprogram0.xml` marks them `sparse="true"`, which `qdl` unpacks while it
flashes. `flashall` sets the flag of every image from the file itself, so raw
images flash as well.

## Firmware TPM and measured boot

OP-TEE carries the fTPM TA as an early TA, U-Boot cannot load TAs. Its state is
on the UFS RPMB (`CFG_RPMB_FS=y`, storage `TEE_STORAGE_PRIVATE_RPMB`): U-Boot
has no REE FS, the fork routes OP-TEE's RPMB requests to the UFS RPMB LUN
(`CONFIG_SUPPORT_UFS_RPMB`). Everything else stays on the REE FS
(`secure-storage`), without RPMB rollback protection
(`CFG_REE_FS_INTEGRITY_RPMB=n`).

U-Boot binds the fTPM through OP-TEE service discovery
(`CONFIG_TPM2_FTPM_TEE`). bootm hands the EFI stub kernel of the FIT to the EFI
loader, `CONFIG_EFI_TCG2_PROTOCOL` measures it (PCR 4) and the Secure Boot
state (PCR 7) and passes the event log to Linux. The device tree is not
measured, U-Boot fixes it up on every boot.

Before it works:

* The RPMB key has to be programmed, once per device; the TEE does not do it
  (`CFG_RPMB_WRITE_KEY=n`). Without it the fTPM refuses sessions, U-Boot and
  Linux find no TPM and boot without measurements. OP-TEE derives the key from
  the hardware unique key, which is all zeros on `kodiak` (see below), so a key
  programmed now is a known one.
* In the EFI path the initrd, which bootm passes in the device tree, and the
  kernel command line are not measured.
* The kernel needs `CONFIG_TCG_FTPM_TEE` and the UFS RPMB driver of the RPMB
  subsystem: tee-supplicant serves RPMB only on eMMC. `/dev/tpmrm0` shows up
  once `tee-supplicant` runs.

## Known constrains

* OP-TEE `qcom` runs `CFG_INSECURE=y` by default (the hardware unique key is not
  backed by fuses), so `generate-hw-id-key` keys are not hardware bound yet.
* LUN 1-5 keep the RB3 Gen 2 layout, not the stock Rubik one: `usb_fw` and
  `mdtp*` are extra, so LUN 3 needs 1 MiB and LUN 4 needs 72 MiB more than stock,
  and the `_b` firmware slots are not flashed. The provisioned LUN sizes of the
  board are not known here. If a LUN turns out too small, these partitions are
  the ones to drop.
* LUN 6 (`rubikpi_con`, `devcfg_full`, `dtb_con`) is flashed as on the stock
  board, but its reader is the stock UEFI, which U-Boot replaces. qcom-ptool's
  Rubik layout says the platform does not come up without it. Nothing here reads
  it, so any setup UEFI does from these partitions is missing.

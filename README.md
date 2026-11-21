# Qualcomm IQ-9075 EVK gadget snap

Ubuntu Core gadget snap for the Qualcomm IQ-9075 Evaluation Kit (QCS9075 /
QCS9100 family / lemans / SA8775P), snap name `iq-9075-evk`. It is the RB3 Gen 2
gadget with the lemans boot chain, firmware and partition layout.

## Boot chain

```
PBL -> XBL (Qualcomm, prebuilt) -> TF-A BL2   [tz partition]      replaces Qualcomm TZ
                                   -> TF-A BL31 + OP-TEE OS (BL32) + U-Boot (BL33)
                                                                  [uefi partition, fip.elf]
                                   -> Linux (kernel snap)
```

| component | source | built here |
|---|---|---|
| OP-TEE OS 4.11.0 (`PLATFORM=qcom`, flavor `lemans`) | upstream | yes |
| TF-A `qcom-next-2.15-20261117` (`PLAT=lemans_evk`, `SPD=opteed`), BL2 with a SWIV segment ([swiv_build_utility](https://github.com/qualcomm-linux/boot-firmware-ci)) | [Qualcomm](https://github.com/qualcomm-linux/trusted-firmware-a) | yes |
| U-Boot `qcm-uc` (`qcom_qcs9100_defconfig` + `tfa-optee.config` + `board/u-boot.config`, the Ubuntu Core policy) with the boot env of the gadget, FIT signature check and redundant env on SCSI | [fork](https://git.launchpad.net/~ondrak/+git/u-boot) | yes |
| fTPM TA (optee_ftpm 4.11.0 + ms-tpm-20-ref), early TA in OP-TEE | upstream | yes |
| optee-client (`tee-supplicant`, libckteec), rsa-key-manager | upstream / optee-uc-fde | yes |
| xbl, xbl_config, aop, hyp, devcfg, shrm, cpucp, imagefv, uefisecapp, dsp, programmer, ... | Qualcomm flash bundle | pulled |

Boot state is stored with snapd's `ubootpart` bootloader in the
`ubuntu-boot-state` partition (`role: system-boot-state`), as a redundant
environment.

U-Boot boots from its built in environment, the gadget's `board/u-boot.env`,
which the build puts in U-Boot's board directory; there is no `boot.scr`. It
loads the kernel snap's UKI and the FIT with the device trees of the board's
SoC, `dtbs/dtbs-qcs9100.img` (`UBOOT_FIT_IMAGE` in `board/board.conf`), from
`ubuntu-seed` or `ubuntu-boot`, and boots its configuration
`lemans-evk-el2.dtb` (`UBOOT_FIT_CONFIG`): U-Boot leaves the Gunyah hypervisor
(`exit-gunyah.config`, with the KVM `xbl_config`) and Linux runs in EL2, as in
meta-qcom's `iq-9075-evk-open-fw` machine. The env boots from partitions of
LUN 0 by number, which the build fills in from `gadget.yaml`.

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

### Adding another QCS6490 board (e.g. Rubik Pi 3)

Branch and change only:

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
cpucp, imagefv, programmer and the partition tables of the firmware LUNs) is
downloaded from the Linaro/Qualcomm NHLOS binaries release configured in
`board/board.conf` (`BOOT_ASSETS_URL`, checked against `BOOT_ASSETS_SHA256`):
<https://artifacts.codelinaro.org/ui/native/qli-ci/flashable-binaries/ubuntu-fw/QCS9100/>
A board can instead set `BOOT_ASSETS_GIT` and `BOOT_ASSETS_COMMIT` for a git
repository, Git LFS objects included. The bundle's `SHA256SUMS` is checked if it
has one.

```
snapcraft pack        # or lxd_snapcraft --verbose
```

To use other firmware, extract it (same layout: images in the root, rawprogram/
patch/gpt files in `partition_ufs/`) and either set
`QCS6490_GADGET_SNAP_BOOT_ASSETS` to the directory/archive/URL, or, for
`lxd_snapcraft` which does not pass the environment into the container, put it
in a git ignored `boot-assets/` directory in the project.

## Partitioning

`gadget.yaml` defines every partition of every UFS LUN (one volume `ufs-lun<N>`
per LUN, back to back from sector 6, 4 KiB sectors, offsets are checked).
At build time:

1. `tools/gen-partition-xml.py` writes `partition.xml` from `gadget.yaml`. The
   Qualcomm only flags (`readonly`, `bootable`, `dontautomount`) come from the
   bundle's own `partition_ufs_headless.xml`, matched by name, a partition that
   is not in it is writable on LUN 0 and readonly elsewhere. It also checks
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
| `qtestsign` (default) | open source [qtestsign](https://github.com/msm8916-mainline/qtestsign) (`-v6`) test signature. Works only on devices with firmware secure boot **not** fused. U-Boot does not ask TrustZone for the secure boot state. Version `26-1-test`. |
| `custom` | runs `$QCS6490_GADGET_SNAP_SIGNER <tz\|aboot> <unsigned in> <signed out>`, for production keys (e.g. Qualcomm sectools v2, which is not open source and is not included). Version `26-1-secure`. |
| `none` | no signing; the snap version gets `-unsigned` and ships `*.nonsecure` copies. |

An unsigned snap can be signed later, a signed one is refused:

```
./sign-boot-assets sign-repack --gadget-snap iq-9075-evk_*.snap \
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
  the hardware unique key, on lemans from the hardware key manager
  (`CFG_QCOM_HWKM`, unlike on kodiak, where it is all zeros); that it works
  under this TF-A is not verified.
* In the EFI path the initrd, which bootm passes in the device tree, and the
  kernel command line are not measured.
* The kernel needs `CONFIG_TCG_FTPM_TEE` and the UFS RPMB driver of the RPMB
  subsystem: tee-supplicant serves RPMB only on eMMC. `/dev/tpmrm0` shows up
  once `tee-supplicant` runs.

## Known constrains

* OP-TEE `qcom` runs `CFG_INSECURE=y` by default, fuse provisioning is off.
* `tee-raw.bin` as the BL32 input, the 2 MiB BL32 region with the early TAs, and
  U-Boot as raw BL33 at `0xaf400000` are untested on hardware.
* IQ-9075 EVK specifics are untested: Qualcomm's TF-A without libqtisec, the
  SWIV segment in BL2, U-Boot leaving Gunyah when started by TF-A, and the
  kernel snap's FIT configuration name `lemans-evk-el2.dtb`.
* LUN 1-5 are qcom-ptool's `iq-9075-evk` layout: the bundle's, less its
  unpaired `mdtp_a`/`mdtpsecapp_a` (ptool refuses an `_a` without `_b`), with
  ptool's `persist` type. Only the `_a` slots and none of `cdt`,
  `ddr`, `dtb`, `persist` are flashed, so the factory CDT stays. The SAIL
  (safety island) firmware on the SPI-NOR (`partition_spinor/`, `sailhyp.elf`,
  `sailsw1.elf`) is not flashed by this gadget.

# Patches the gadget applies to the sources it builds

Each file says by its prefix where it stands upstream:

- `backport-<project>-*.patch`: a commit already upstream, carried until the
  gadget builds a release that has it. Its header names the upstream commit.
- `staged-<project>-*.patch`: proposed upstream and not merged yet, exactly as
  sent. Replace it with the merged version, or a `backport-` of it.
- `downstream-<project>-*.patch`: specific to this gadget or board, not meant
  for upstream.

`<project>` is the part that applies it: `optee-os`, `optee-ftpm` or
`arm-trusted-firmware`. They are applied in the order of their series, see
`snap/snapcraft.yaml`.

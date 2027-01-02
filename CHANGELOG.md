# Changelog

## [0.5.1](https://github.com/wlix13/NullForge/compare/v0.5.0...v0.5.1) (2027-01-02)


### Features

* **xray:** add configurable weekly geodata update timer ([9f243e5](https://github.com/wlix13/NullForge/commit/9f243e5138bce2fb8f6d93204a344ff035aefdf7))


### Documentation

* **xray:** document geodata_update timer option ([65a6ddb](https://github.com/wlix13/NullForge/commit/65a6ddb5c863de7a19be175b164028ef54699f6b))

## [0.5.0](https://github.com/wlix13/NullForge/compare/v0.4.3...v0.5.0) (2026-12-28)


### ⚠ BREAKING CHANGES

* **smithy:** split ACL helpers into smithy.acl and move is_root to smithy.system

### Features

* **acl:** role-gate xray and haproxy ACLs with opt-in and revocation ([14657d9](https://github.com/wlix13/NullForge/commit/14657d9470da813c78f06679081bd327adbaabde))
* **users:** validate sudoers with visudo and harden deploy defaults ([6eec2ec](https://github.com/wlix13/NullForge/commit/6eec2ec4cd4461f33de2a27fd56954e9ced5cf44))


### Documentation

* **features:** document sudoers hardening and role-gated ACLs ([47eae0a](https://github.com/wlix13/NullForge/commit/47eae0a19c9395dbe523ee1a277e1b06721d8aa7))


### Code Refactoring

* **smithy:** split ACL helpers into smithy.acl and move is_root to smithy.system ([7b0b94b](https://github.com/wlix13/NullForge/commit/7b0b94bda07990f028d91f43005df367ab8f87d8))

## [0.4.3](https://github.com/wlix13/NullForge/compare/v0.4.2...v0.4.3) (2026-12-18)


### Bug Fixes

* **profiles:** normalize nvim-source perms after appimage extract ([b9fa07e](https://github.com/wlix13/NullForge/commit/b9fa07e0ce44a56c52f5e76bb84cc610c952025e))
* **smithy:** fix ACLs for files created by earlier ops in same cast ([04a5c17](https://github.com/wlix13/NullForge/commit/04a5c1757814680ff36697a895d67d2ce49b66ba))
* **xray:** verify geodata files with sha ([217dbe2](https://github.com/wlix13/NullForge/commit/217dbe2ee847413f1b0ee53739d1806aef4614b3))

## [0.4.2](https://github.com/wlix13/NullForge/compare/v0.4.1...v0.4.2) (2026-12-18)


### Bug Fixes

* **versions:** bump all tool pins to latest and support legacy doggo pins ([14cf8d8](https://github.com/wlix13/NullForge/commit/14cf8d8f335bd91be55f27343195705682273160))

## [0.4.1](https://github.com/wlix13/NullForge/compare/v0.4.0...v0.4.1) (2026-12-14)


### Features

* **netsec:** offer PQ host keys with Ed25519 fallback ([de86ec0](https://github.com/wlix13/NullForge/commit/de86ec0953083f971c8f1e5280d8690f288b2b6a))

## [0.4.0](https://github.com/wlix13/NullForge/compare/v0.3.4...v0.4.0) (2026-11-27)


### ⚠ BREAKING CHANGES

* **telemt:** add WEB proxy mode behind telemt-caddy TLS front
* **telemt:** support synfix fix variants v2, v3, v4

### Features

* **telemt:** add WEB proxy mode behind telemt-caddy TLS front ([5fd7a93](https://github.com/wlix13/NullForge/commit/5fd7a93498dfe68bbe197b825d5f37ca9270908b))
* **telemt:** support synfix fix variants v2, v3, v4 ([964b3c2](https://github.com/wlix13/NullForge/commit/964b3c2235732a2b015c769e5522f42430eeea1a))


### Documentation

* **telemt:** document synfix variants and WEB proxy mode ([fbac499](https://github.com/wlix13/NullForge/commit/fbac49959b3406b899e0cfe6db4c659d5d112692))

## [0.3.4](https://github.com/wlix13/NullForge/compare/v0.3.3...v0.3.4) (2026-11-26)


### Features

* **profiles:** make shell profiles per-user ([6b80c99](https://github.com/wlix13/NullForge/commit/6b80c996975dcbc7ba840348c3191455b1f15285))
* **users:** model users as role-carrying list ([8df3d70](https://github.com/wlix13/NullForge/commit/8df3d7007751f2e4cf8ac1b4ce18ac60a5d7e2ac))


### Documentation

* **users:** document role-carrying users list ([1429842](https://github.com/wlix13/NullForge/commit/1429842cb85fe27c5c6fe7d9ba561540bfac5b91))

## [0.3.3](https://github.com/wlix13/NullForge/compare/v0.3.2...v0.3.3) (2026-11-21)


### Bug Fixes

* **netsec:** manage IPv6 firewall when WARP is the only IPv6 path ([6123b29](https://github.com/wlix13/NullForge/commit/6123b29f5575a26a4ec8b0d47854167c959f7540))
* **warp:** refresh existing usque enrollment ([070a12f](https://github.com/wlix13/NullForge/commit/070a12f91c5b4f2d928c3601c6dab943a4ea4d6b))

## [0.3.2](https://github.com/wlix13/NullForge/compare/v0.3.1...v0.3.2) (2026-11-12)


### Bug Fixes

* **foundry:** support pyinfra 3.11 ([4d4b17b](https://github.com/wlix13/NullForge/commit/4d4b17bfb4fe1a5b41333fd6e53b117c0dad170b))

## [0.3.1](https://github.com/wlix13/NullForge/compare/v0.3.0...v0.3.1) (2026-09-18)


### Features

* **runes:** enhance Podman support with rootless prerequisites and auto-updater ([9c02ab7](https://github.com/wlix13/NullForge/commit/9c02ab7de2196149c500ac6aa3ddd457896af31b))


### Bug Fixes

* **docs:** cut repeated and internal detail from docs and contributing guide ([21741ef](https://github.com/wlix13/NullForge/commit/21741efe1a785fc5c3fe3b22b58aaefff43f8e70))
* **inventories:** keep example presets out of pyinfra group discovery ([73578d6](https://github.com/wlix13/NullForge/commit/73578d65f7ceef892491905cc1c670c2e92f7a04))

## [0.3.0](https://github.com/wlix13/NullForge/compare/v0.2.0...v0.3.0) (2026-08-28)


### ⚠ BREAKING CHANGES

* **molds:** deploy warp before other features
* **smithy:** fall back to WARP interface for filtered downloads

### Features

* **molds:** deploy warp before other features ([a97cbfe](https://github.com/wlix13/NullForge/commit/a97cbfe9020bf0708acec4adf370cfa7113ea964))
* **smithy:** fall back to WARP interface for filtered downloads ([25f0b28](https://github.com/wlix13/NullForge/commit/25f0b28cb7d0efb89cf7710aa922d52a9651c985))


### Documentation

* describe WARP download fallback ([8b57441](https://github.com/wlix13/NullForge/commit/8b57441c8ecc234db4f9131e5ab9a603e3384b4c))
* **site:** add documentation ([d6b8575](https://github.com/wlix13/NullForge/commit/d6b857541d8ed35a5fe8fa3a32cdef95d8d8bf8c))

## [0.2.0](https://github.com/wlix13/NullForge/compare/v0.1.0...v0.2.0) (2026-07-25)


### ⚠ BREAKING CHANGES

* **cli:** `nullforge cast -i <inventory>` replaces `pyinfra <inventory> nullforge/foundry/full_cast.py` invocation.

### Features

* **cli:** add nullforge CLI ([1f842e3](https://github.com/wlix13/NullForge/commit/1f842e38e1cecffa9ea390a1142d38854c1bde9b))

## 0.1.0 (2026-07-25)


### Features

* **foundry:** add foundry entrypoints and example inventory ([4d808c3](https://github.com/wlix13/NullForge/commit/4d808c347dc08c7758f0d7e759b5b13b1890f97a))
* **molds:** add domain models and molds for configuration ([9001568](https://github.com/wlix13/NullForge/commit/9001568a7fccbac336745310fcc743f28effeb8b))
* **runes:** add runes for provisioning ([0b62afd](https://github.com/wlix13/NullForge/commit/0b62afd41eb3c2ded3bbdaba923232d47059d5d8))
* **smithy:** add cross-distro provisioning helpers ([5a33b0d](https://github.com/wlix13/NullForge/commit/5a33b0dba1c9b47704722be1cb3deb606b5a0efc))
* **templates:** add jinja2 templates and scripts ([aabfc23](https://github.com/wlix13/NullForge/commit/aabfc2332e24b5e78320fa99ebaade8883a5ca95))


### Documentation

* **readme:** add basic readme ([bd57bfc](https://github.com/wlix13/NullForge/commit/bd57bfcaac156b8a5f8771379779cf3cd9893df6))


### Miscellaneous Chores

* **release:** cut the initial release as 0.1.0 ([951f6d5](https://github.com/wlix13/NullForge/commit/951f6d5baea2828164c324018cbb4ddaf198d4e9))

# Xray

Installs [Xray-core](https://github.com/XTLS/Xray-core) with fresh geo data, ready for your own configuration.

**Rune:** `xray` - **Active when:** `install = true` - **Default:** off

## What it deploys

- Xray-core via the official [Xray-install](https://github.com/XTLS/Xray-install) script (`--beta` channel), skipped when `/usr/local/bin/xray` exists.
- `geoip.dat` / `geosite.dat` from [Loyalsoldier/v2ray-rules-dat](https://github.com/Loyalsoldier/v2ray-rules-dat) into `/usr/local/share/xray`.
- Ensures the `xray` service is running and enabled.
- When [`users` rune](users.md) is active, grants `admin` users and users listed in `acl_users` ACL access to `/usr/local/share/xray` and `/usr/local/etc/xray` (including `config.json`), and revokes ACLs from other managed users.

!!! note "Bring your own config"

    `config.json` is not managed - inbounds, outbounds and routing are yours to deploy (by hand, from your tooling, or via a [custom rune](../guides/custom-runes.md)).

## Configuration (`features.xray`)

| Field | Default | Description |
| --- | --- | --- |
| `install` | `false` | Install Xray-core |
| `acl_users` | `[]` | Non-admin users granted ACL access to Xray directories |

## Example

```python
from nullforge.molds import XrayCoreMold

xray = XrayCoreMold(install=True)
```

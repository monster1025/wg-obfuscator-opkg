# wg-obfuscator opkg feed

Entware/opkg feed with static `wg-obfuscator` packages built from
[ClusterM/wg-obfuscator](https://github.com/ClusterM/wg-obfuscator) upstream
release binaries.

Feed URL:

```
https://monster1025.github.io/wg-obfuscator-opkg/
```

## Supported Entware architectures

| Entware feed | Package Architecture | Upstream build |
|---|---|---|
| `aarch64-k3.10` | `aarch64-3.10` | `linux-arm64` |
| `armv5sf-k3.2` | `armv5-3.2` | `linux-armv5-sf` |
| `armv7sf-k2.6` | `armv7-2.6` | `linux-armv7-softfp` |
| `armv7sf-k3.2` | `armv7-3.2` | `linux-armv7-softfp` |
| `mipselsf-k3.4` | `mipsel-3.4` | `linux-mipsel-mips32-sf` |
| `mipssf-k3.4` | `mips-3.4` | `linux-mips-mips32-sf` |
| `x64-k3.2` | `x64-3.2` | `linux-x64` |
| `x86-k2.6` | `x86-2.6` | `linux-x86` |

Additionally all other Linux builds from the upstream release are packaged with
`Architecture` equal to the upstream variant name (`armv7-hf`, `riscv64`,
`mips64`, `powerpc`, etc.). They are not part of standard Entware feeds, but can
be used on custom opkg setups by adding `arch <variant> 10` to `opkg.conf`.

## Install on Keenetic with Entware

Add the feed to `/opt/etc/opkg.conf` (or `echo ... >> /opt/etc/opkg.conf`):

```sh
src/gz wg-obfuscator https://monster1025.github.io/wg-obfuscator-opkg/
```

Then:

```sh
opkg update
opkg install wg-obfuscator
```

Edit the sample config before starting:

```sh
vi /opt/etc/wg-obfuscator.conf
/opt/etc/init.d/S99wg-obfuscator start
```

The service script follows the standard Entware `rc.func` convention and
starts automatically on boot via `/opt/etc/init.d/rc.unslung`.

## Package contents

- `/opt/bin/wg-obfuscator` — statically linked upstream binary
- `/opt/etc/init.d/S99wg-obfuscator` — Entware init script
- `/opt/etc/wg-obfuscator.conf` — upstream sample configuration (conffile)
- `/opt/share/doc/wg-obfuscator/LICENSE` — upstream GPL-3.0 license

## Building locally

```sh
python3 scripts/build_feed.py --version latest --out public
```

GitHub Actions rebuilds the feed on push, on demand, and weekly to pick up
new upstream releases. The feed index (`Packages`, `Packages.gz`) and `.ipk`
files are published via GitHub Pages.

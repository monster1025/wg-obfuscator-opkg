#!/usr/bin/env python3
"""Build an Entware/opkg feed for ClusterM/wg-obfuscator from upstream releases."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import shutil
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

UPSTREAM_REPO = "ClusterM/wg-obfuscator"
PACKAGE = "wg-obfuscator"
MAINTAINER = "monster1025 <monster1025@users.noreply.github.com>"
DESCRIPTION = (
    "WireGuard Obfuscator - simple obfuscator for WireGuard traffic. "
    "Useful if your ISP/government blocks WireGuard traffic."
)

# Entware feed directory / package Architecture / upstream release build suffix
ARCHES = [
    ("aarch64-k3.10", "aarch64-3.10", "arm64"),
    ("armv5sf-k3.2", "armv5-3.2", "armv5-sf"),
    ("armv7sf-k2.6", "armv7-2.6", "armv7-softfp"),
    ("armv7sf-k3.2", "armv7-3.2", "armv7-softfp"),
    ("mipselsf-k3.4", "mipsel-3.4", "mipsel-mips32-sf"),
    ("mipssf-k3.4", "mips-3.4", "mips-mips32-sf"),
    ("x64-k3.2", "x64-3.2", "x64"),
    ("x86-k2.6", "x86-2.6", "x86"),
]

# Remaining upstream Linux builds, packaged under their upstream variant name as
# Architecture. They are not part of the standard Entware feed, but can be used
# on custom opkg setups with an explicit `arch <name> 10` entry.
EXTRA_VARIANTS = [
    "armv6-softfp",
    "armv7-hf",
    "mipsel-mips1",
    "mipsel-mips32",
    "mipsel-mips32r2",
    "mips-mips1",
    "mips-mips32",
    "mips-mips32r2",
    "mips64",
    "mips64el",
    "mips64elr2",
    "mips64r2",
    "powerpc",
    "ppc64le",
    "riscv32",
    "riscv64",
    "s390x",
]

# (feed_dir, Architecture, upstream build suffix)
ALL_BUILDS = ARCHES + [("extra", variant, variant) for variant in EXTRA_VARIANTS]


def log(msg: str) -> None:
    print(msg, flush=True)


def http_get(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "wg-obfuscator-opkg-feed-builder"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def resolve_latest_tag() -> str:
    data = json.loads(http_get(f"https://api.github.com/repos/{UPSTREAM_REPO}/releases/latest"))
    tag = data["tag_name"]
    if not tag:
        raise RuntimeError("cannot determine latest upstream release tag")
    return tag


def download_asset(tag: str, suffix: str, cache_dir: Path) -> Path:
    name = f"wg-obfuscator-{tag}-linux-{suffix}.tar.gz"
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / name
    if path.exists() and path.stat().st_size > 0:
        return path
    url = f"https://github.com/{UPSTREAM_REPO}/releases/download/{tag}/{name}"
    log(f"downloading {url}")
    try:
        data = http_get(url, timeout=120)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"failed to download {url}: HTTP {exc.code}") from exc
    path.write_bytes(data)
    return path


def read_upstream_files(tarball: Path) -> tuple[bytes, bytes, bytes]:
    """Return binary, config and license from an upstream release tarball."""
    with tarfile.open(tarball, "r:gz") as tf:
        members = {m.name.lstrip("./"): m for m in tf.getmembers() if m.isfile()}

        def get(name: str) -> bytes:
            for key, member in members.items():
                if key == name or key.endswith("/" + name):
                    f = tf.extractfile(member)
                    if f is None:
                        break
                    return f.read()
            raise RuntimeError(f"{name} not found in {tarball}")

        return get("wg-obfuscator"), get("wg-obfuscator.conf"), get("LICENSE")


def tarinfo(name: str, mode: int = 0o644, size: int = 0) -> tarfile.TarInfo:
    ti = tarfile.TarInfo(name=name)
    ti.mode = mode
    ti.size = size
    ti.uid = 0
    ti.gid = 0
    ti.uname = "root"
    ti.gname = "root"
    ti.mtime = 0
    return ti


def make_tar_gz(files: list[tuple[str, bytes, int]]) -> bytes:
    """Create a deterministic tar.gz from (arcname, content, mode) entries."""
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.GNU_FORMAT) as tf:
            # Add parent directories first
            dirs: set[str] = set()
            for arcname, _, _ in files:
                parts = arcname.strip("./").split("/")
                for i in range(1, len(parts)):
                    dirs.add("./" + "/".join(parts[:i]) + "/")
            for d in sorted(dirs):
                ti = tarinfo(d, mode=0o755)
                ti.type = tarfile.DIRTYPE
                tf.addfile(ti)
            for arcname, data, mode in files:
                ti = tarinfo(arcname, mode=mode, size=len(data))
                tf.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


def build_package(
    out_dir: Path,
    arch: str,
    suffix: str,
    tag: str,
    binary: bytes,
    config: bytes,
    license_text: bytes,
    init_script: bytes,
    postinst: bytes,
    prerm: bytes,
) -> dict[str, str]:
    version = tag.lstrip("v")
    pkg_version = f"{version}-1"
    filename = f"{PACKAGE}_{pkg_version}_{arch}.ipk"

    data_files = [
        ("./opt/bin/wg-obfuscator", binary, 0o755),
        ("./opt/etc/init.d/S99wg-obfuscator", init_script, 0o755),
        ("./opt/etc/wg-obfuscator.conf", config, 0o644),
        ("./opt/share/doc/wg-obfuscator/LICENSE", license_text, 0o644),
    ]
    installed_size = sum(len(data) for _, data, _ in data_files)

    control = "\n".join(
        [
            f"Package: {PACKAGE}",
            f"Version: {pkg_version}",
            f"Source: https://github.com/{UPSTREAM_REPO}",
            f"SourceName: {PACKAGE}",
            "Section: net",
            f"Maintainer: {MAINTAINER}",
            f"Architecture: {arch}",
            f"Installed-Size: {installed_size}",
            "License: GPL-3.0",
            f"URL: https://github.com/{UPSTREAM_REPO}",
            f"Description: {DESCRIPTION}",
            f" Statically linked upstream release {tag} ({suffix}).",
            "",
        ]
    ).encode()

    conffiles = b"/opt/etc/wg-obfuscator.conf\n"

    control_tar = make_tar_gz(
        [
            ("./control", control, 0o644),
            ("./conffiles", conffiles, 0o644),
            ("./postinst", postinst, 0o755),
            ("./prerm", prerm, 0o755),
        ]
    )
    data_tar = make_tar_gz(data_files)

    ipk_path = out_dir / filename
    with tempfile.NamedTemporaryFile(delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        with tarfile.open(tmp_path, "w:gz", format=tarfile.GNU_FORMAT) as tf:
            for name, content, mode in [
                ("./debian-binary", b"2.0\n", 0o644),
                ("./control.tar.gz", control_tar, 0o644),
                ("./data.tar.gz", data_tar, 0o644),
            ]:
                ti = tarinfo(name, mode=mode, size=len(content))
                tf.addfile(ti, io.BytesIO(content))
        shutil.move(tmp_path, ipk_path)
        ipk_path.chmod(0o644)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()

    ipk_bytes = ipk_path.read_bytes()
    return {
        "Package": PACKAGE,
        "Version": pkg_version,
        "Source": f"https://github.com/{UPSTREAM_REPO}",
        "SourceName": PACKAGE,
        "Section": "net",
        "Maintainer": MAINTAINER,
        "Architecture": arch,
        "Installed-Size": str(installed_size),
        "License": "GPL-3.0",
        "URL": f"https://github.com/{UPSTREAM_REPO}",
        "Description": DESCRIPTION + f"\n Statically linked upstream release {tag} ({suffix}).",
        "Filename": filename,
        "Size": str(len(ipk_bytes)),
        "SHA256sum": hashlib.sha256(ipk_bytes).hexdigest(),
    }


def render_index_html(version: str, entries: list[dict[str, str]]) -> str:
    rows = "\n".join(
        f"<tr><td><a href=\"{e['Filename']}\">{e['Filename']}</a></td>"
        f"<td>{e['Architecture']}</td><td>{e['Size']}</td></tr>"
        for e in entries
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>wg-obfuscator opkg feed</title>
<style>
body {{ font-family: sans-serif; max-width: 900px; margin: 2rem auto; padding: 0 1rem; }}
code, pre {{ background: #f4f4f4; padding: 0.15rem 0.3rem; border-radius: 3px; }}
table {{ border-collapse: collapse; width: 100%; }}
th, td {{ border: 1px solid #ccc; padding: 0.35rem 0.5rem; text-align: left; }}
</style>
</head>
<body>
<h1>wg-obfuscator opkg feed</h1>
<p>Entware packages for <a href="https://github.com/{UPSTREAM_REPO}">ClusterM/wg-obfuscator</a>
version <b>{version}</b>.</p>
<p>Add to <code>/opt/etc/opkg.conf</code> on your router:</p>
<pre>src/gz wg-obfuscator https://monster1025.github.io/wg-obfuscator-opkg/</pre>
<p>Then run:</p>
<pre>opkg update
opkg install wg-obfuscator</pre>
<p>Packages archive: <a href="Packages">Packages</a> / <a href="Packages.gz">Packages.gz</a></p>
<table>
<thead><tr><th>Package</th><th>Architecture</th><th>Size, bytes</th></tr></thead>
<tbody>
{rows}
</tbody>
</table>
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", default="latest", help="upstream tag, e.g. v1.6 or 'latest'")
    parser.add_argument("--out", default="public", help="output feed directory")
    parser.add_argument("--cache", default="build/cache", help="upstream download cache")
    args = parser.parse_args()

    tag = resolve_latest_tag() if args.version == "latest" else args.version
    if not tag.startswith("v"):
        tag = "v" + tag
    version = tag.lstrip("v")
    log(f"building feed for {UPSTREAM_REPO} {tag}")

    root = Path(__file__).resolve().parent.parent
    init_script = (root / "files" / "S99wg-obfuscator").read_bytes()
    postinst = (
        "#!/bin/sh\n"
        "[ -n \"$IPKG_INSTROOT\" ] && exit 0\n"
        "echo 'wg-obfuscator installed.'\n"
        "echo 'Edit /opt/etc/wg-obfuscator.conf and run /opt/etc/init.d/S99wg-obfuscator start'\n"
        "exit 0\n"
    ).encode()
    prerm = (
        "#!/bin/sh\n"
        "[ -n \"$IPKG_INSTROOT\" ] && exit 0\n"
        "[ -x /opt/etc/init.d/S99wg-obfuscator ] && /opt/etc/init.d/S99wg-obfuscator stop >/dev/null 2>&1 || true\n"
        "exit 0\n"
    ).encode()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = Path(args.cache)

    entries: list[dict[str, str]] = []
    for feed_dir, arch, suffix in ALL_BUILDS:
        tarball = download_asset(tag, suffix, cache_dir)
        binary, config, license_text = read_upstream_files(tarball)
        meta = build_package(
            out_dir, arch, suffix, tag, binary, config, license_text, init_script, postinst, prerm
        )
        entries.append(meta)
        log(f"built {meta['Filename']} ({feed_dir})")

    packages = "\n\n".join(
        "\n".join(
            [
                f"Package: {e['Package']}",
                f"Version: {e['Version']}",
                f"Source: {e['Source']}",
                f"SourceName: {e['SourceName']}",
                f"Section: {e['Section']}",
                f"Maintainer: {e['Maintainer']}",
                f"Architecture: {e['Architecture']}",
                f"Installed-Size: {e['Installed-Size']}",
                f"License: {e['License']}",
                f"URL: {e['URL']}",
                f"Description: {e['Description']}",
                f"Filename: {e['Filename']}",
                f"Size: {e['Size']}",
                f"SHA256sum: {e['SHA256sum']}",
            ]
        )
        for e in entries
    ) + "\n\n"

    (out_dir / "Packages").write_text(packages)
    with gzip.GzipFile(out_dir / "Packages.gz", "wb", mtime=0) as gz:
        gz.write(packages.encode())
    (out_dir / "index.html").write_text(render_index_html(version, entries))
    log(f"feed written to {out_dir} ({len(entries)} packages)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

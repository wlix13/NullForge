"""Xray proxy deployment module."""

from pyinfra.context import host
from pyinfra.facts.files import File
from pyinfra.operations import files, server, systemd

from nullforge.molds import FeaturesMold, XrayCoreMold
from nullforge.smithy.admin import ensure_acl_access
from nullforge.smithy.github import asset_sha256, fetch_release
from nullforge.smithy.http import curl_args_str
from nullforge.smithy.versions import STATIC_URLS, Versions


GEO_REPO = "Loyalsoldier/v2ray-rules-dat"

GEOIP_DAT_URL = f"https://github.com/{GEO_REPO}/releases/latest/download/geoip.dat"
GEOSITE_DAT_URL = f"https://github.com/{GEO_REPO}/releases/latest/download/geosite.dat"

GEO_DATS = {
    "geoip.dat": GEOIP_DAT_URL,
    "geosite.dat": GEOSITE_DAT_URL,
}

BASE_DIR = "/usr/local/share/xray"
CONFIG_DIR = "/usr/local/etc/xray"


def deploy_xray() -> None:
    """Deploy Xray proxy configuration."""

    features: FeaturesMold = host.data.features
    xray_opts: XrayCoreMold = features.xray

    _install_xray(xray_opts)
    _download_geo_data()

    systemd.service(
        name="Ensure Xray is running and enabled",
        service="xray",
        running=True,
        enabled=True,
        _sudo=True,
    )

    for user in host.loop(features.users):
        _setup_acls(user.name)


def _install_xray(opts: XrayCoreMold) -> None:
    """Install Xray using official installation script."""

    if host.get_fact(File, "/usr/local/bin/xray"):
        return

    server.shell(
        name="Install Xray proxy",
        commands=(
            f'script="$(curl -L {curl_args_str(STATIC_URLS["xray_install"])} {STATIC_URLS["xray_install"]})"'
            ' && bash -lc "$script" @ install --beta'
        ),
        _sudo=True,
    )


def _download_geo_data() -> None:
    """Download GeoIP and GeoSite data files."""

    for file, url in host.loop(GEO_DATS.items()):
        release = fetch_release(GEO_REPO, "latest")
        if release is None:
            host.noop(f"Skip {file}: no release metadata")
            continue
        asset = next((a for a in release.get("assets", []) if a.get("name") == file), {})
        src = asset.get("browser_download_url", url)
        checksum = asset_sha256(release, file)
        if checksum is None:
            host.noop(f"Skip {file}: no checksum")
            continue

        files.download(
            name=f"Download {file}",
            src=src,
            dest=f"{BASE_DIR}/{file}",
            sha256sum=checksum,
            extra_curl_args=Versions.release_curl_args(src),
            _sudo=True,
            _retries=3,
            _retry_delay=10,
            _ignore_errors=True,
        )


def _setup_acls(username: str) -> None:
    """Set up ACLs on Xray directories for config management."""

    ensure_acl_access(username, BASE_DIR)
    ensure_acl_access(username, CONFIG_DIR, [f"{CONFIG_DIR}/config.json"])


deploy_xray()

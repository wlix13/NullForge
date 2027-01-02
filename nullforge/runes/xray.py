"""Xray proxy deployment module."""

from pyinfra.context import host
from pyinfra.facts.files import File
from pyinfra.operations import files, server, systemd

from nullforge.molds import FeaturesMold, WarpMold, XrayCoreMold
from nullforge.smithy import acl
from nullforge.smithy.github import asset_sha256, fetch_release
from nullforge.smithy.http import curl_args_str, runtime_curl_opts
from nullforge.smithy.timer import TimerAsset, TimerSchedule, TimerSpec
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
GEODATA_TIMER = "xray-geodata-update"
GEODATA_UPDATE_SCRIPT = "/usr/local/sbin/xray-geodata-update.sh"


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

    acl.sync(features.users, BASE_DIR, extra_users=xray_opts.acl_users)
    acl.sync(features.users, CONFIG_DIR, [f"{CONFIG_DIR}/config.json"], extra_users=xray_opts.acl_users)

    _configure_geodata_timer(xray_opts, features.warp)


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


def _configure_geodata_timer(opts: XrayCoreMold, warp_opts: WarpMold) -> None:
    update_script = TimerAsset(
        template="scripts/xray-geodata-update.sh.j2",
        dest=GEODATA_UPDATE_SCRIPT,
        context={
            "BASE_DIR": BASE_DIR,
            "GEO_REPO": GEO_REPO,
            "GEO_FILES": tuple(GEO_DATS),
            "CURL_OPTS": runtime_curl_opts(),
        },
    )
    xray_timer = TimerSpec(
        name=GEODATA_TIMER,
        description="Weekly Xray geodata update",
        schedule=TimerSchedule(on_calendar="weekly", randomized_delay_sec="6h"),
        service_template="systemd/xray-geodata-update.service.j2",
        service_context={
            "UPDATE_SCRIPT": GEODATA_UPDATE_SCRIPT,
            "BASE_DIR": BASE_DIR,
            "WARP_ENABLED": warp_opts.is_active,
            "WARP_SERVICE": warp_opts.engine.systemd_service_name,
            "WARP_IFACE": warp_opts.iface,
        },
        assets=(update_script,),
    )
    xray_timer.sync(enabled=opts.geodata_update)


deploy_xray()

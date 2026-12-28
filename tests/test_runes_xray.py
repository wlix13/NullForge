from collections.abc import Callable, Generator
from unittest.mock import MagicMock, call, patch

import pytest

from nullforge.models.users import UserRole
from nullforge.molds import FeaturesMold, UserMold, UsersMold, XrayCoreMold
from nullforge.runes import xray


SHA = "c" * 64


def _release() -> dict:
    return {
        "tag_name": "v1",
        "assets": [
            {
                "name": file,
                "browser_download_url": f"pinned:{url}",
            }
            for file, url in xray.GEO_DATS.items()
        ],
    }


def _expected(src_for: Callable[[str], str], checksum: str | None) -> list[dict]:
    return [
        {
            "name": f"Download {file}",
            "src": src_for(url),
            "dest": f"{xray.BASE_DIR}/{file}",
            "sha256sum": checksum,
            "extra_curl_args": {},
            "_sudo": True,
            "_retries": 3,
            "_retry_delay": 10,
            "_ignore_errors": True,
        }
        for file, url in xray.GEO_DATS.items()
    ]


@pytest.fixture
def _wired() -> Generator[MagicMock]:
    """Patch pyinfra ops + release lookup."""

    ns = MagicMock()
    with (
        patch.object(xray, "host", ns.host),
        patch.object(xray, "files", ns.files),
        patch.object(xray, "fetch_release", ns.fetch),
        patch.object(xray, "asset_sha256", ns.sha),
        patch.object(xray.Versions, "release_curl_args", return_value={}),
    ):
        ns.host.loop.side_effect = lambda iterable: iter(iterable)
        ns.fetch.return_value = _release()
        ns.sha.side_effect = lambda release, name: SHA
        yield ns


class TestDownloadGeoData:
    def test_downloads_each_dat_pinned_with_checksum(self, _wired: MagicMock) -> None:
        xray._download_geo_data()

        expected = _expected(lambda url: f"pinned:{url}", SHA)
        assert [call.kwargs for call in _wired.files.download.call_args_list] == expected
        _wired.host.noop.assert_not_called()

    def test_unresolvable_release_skips_download(self, _wired: MagicMock) -> None:
        _wired.fetch.return_value = None

        xray._download_geo_data()

        _wired.files.download.assert_not_called()
        assert [call.args[0] for call in _wired.host.noop.call_args_list] == [
            f"Skip {file}: no release metadata" for file in xray.GEO_DATS
        ]

    def test_missing_checksum_skips_download(self, _wired: MagicMock) -> None:
        _wired.sha.side_effect = lambda release, name: None

        xray._download_geo_data()

        _wired.files.download.assert_not_called()
        assert [call.args[0] for call in _wired.host.noop.call_args_list] == [
            f"Skip {file}: no checksum" for file in xray.GEO_DATS
        ]


class TestDeployXrayAclGating:
    def test_syncs_acls_for_base_and_config_dirs(self) -> None:
        features = FeaturesMold(
            users=UsersMold(
                users=[
                    UserMold(name="ops", role=UserRole.ADMIN),
                    UserMold(
                        name="ci-opted",
                        role=UserRole.DEPLOY,
                        sudo_commands=["/usr/bin/systemctl restart xray"],
                    ),
                ]
            ),
            xray=XrayCoreMold(install=True, acl_users=["ci-opted"]),
        )
        ns = MagicMock()
        ns.host.data.features = features

        with (
            patch.object(xray, "host", ns.host),
            patch.object(xray, "systemd", ns.systemd),
            patch.object(xray, "_install_xray"),
            patch.object(xray, "_download_geo_data"),
            patch.object(xray, "sync_acl_access", ns.sync),
        ):
            xray.deploy_xray()

        assert ns.sync.call_args_list == [
            call(features.users, xray.BASE_DIR, extra_users=["ci-opted"]),
            call(features.users, xray.CONFIG_DIR, [f"{xray.CONFIG_DIR}/config.json"], extra_users=["ci-opted"]),
        ]

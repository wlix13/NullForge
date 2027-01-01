import shutil
import subprocess
from unittest.mock import MagicMock, call, patch

import pytest
from pydantic import ValidationError

from nullforge.smithy import timer
from nullforge.smithy.http import runtime_curl_opts
from nullforge.smithy.timer import TimerAsset, TimerOps, TimerSchedule, TimerSpec
from nullforge.templates import BLOCK_TRIM_ENV, get_template_path, render_template


def _spec() -> TimerSpec:
    return TimerSpec(
        name="foo.timer",
        description="Weekly foo",
        schedule=TimerSchedule(on_calendar="weekly", randomized_delay_sec="6h"),
        service_template="systemd/xray-geodata-update.service.j2",
        service_context={"UPDATE_SCRIPT": "/usr/local/sbin/foo.sh", "BASE_DIR": "/var/lib/foo"},
        assets=(
            TimerAsset(
                template="scripts/xray-geodata-update.sh.j2",
                dest="/usr/local/sbin/foo.sh",
                context={"BASE_DIR": "/var/lib/foo"},
            ),
        ),
    )


class TestTimerSpec:
    @pytest.mark.parametrize("name", ["", ".timer", "a/b", "a b"])
    def test_invalid_name_rejected(self, name: str) -> None:
        with pytest.raises(ValidationError):
            TimerSpec(
                name=name,
                description="Invalid",
                schedule=TimerSchedule(on_calendar="weekly"),
                service_template="systemd/xray-geodata-update.service.j2",
            )

    def test_deploy_deploys_units_reloads_restarts_and_enables(self) -> None:
        ns = MagicMock()
        asset_op = MagicMock(name="asset_op")
        service_op = MagicMock(name="service_op")
        timer_op = MagicMock(name="timer_op")
        ns.files.template.side_effect = [asset_op, service_op, timer_op]
        reload_cond = object()
        ns.any_changed.return_value = reload_cond

        with (
            patch.object(timer, "files", ns.files),
            patch.object(timer, "systemd", ns.systemd),
            patch.object(timer, "any_changed", ns.any_changed),
        ):
            result = _spec().deploy()

        assert result == TimerOps(service=service_op, timer=timer_op)
        assert ns.files.template.call_args_list == [
            call(
                name="Deploy /usr/local/sbin/foo.sh",
                src=get_template_path("scripts/xray-geodata-update.sh.j2"),
                dest="/usr/local/sbin/foo.sh",
                user="root",
                group="root",
                mode="0755",
                jinja_env_kwargs=BLOCK_TRIM_ENV,
                _sudo=True,
                BASE_DIR="/var/lib/foo",
            ),
            call(
                name="Deploy foo systemd service",
                src=get_template_path("systemd/xray-geodata-update.service.j2"),
                dest=f"{timer.SYSTEMD_DIR}/foo.service",
                mode="0644",
                jinja_env_kwargs=BLOCK_TRIM_ENV,
                _sudo=True,
                UPDATE_SCRIPT="/usr/local/sbin/foo.sh",
                BASE_DIR="/var/lib/foo",
            ),
            call(
                name="Deploy foo systemd timer",
                src=get_template_path("systemd/timer.j2"),
                dest=f"{timer.SYSTEMD_DIR}/foo.timer",
                mode="0644",
                jinja_env_kwargs=BLOCK_TRIM_ENV,
                _sudo=True,
                DESCRIPTION="Weekly foo",
                ON_CALENDAR="weekly",
                RANDOMIZED_DELAY_SEC="6h",
                PERSISTENT=True,
            ),
        ]
        ns.any_changed.assert_called_once_with(service_op, timer_op)
        ns.systemd.daemon_reload.assert_called_once_with(
            name="Reload systemd daemon for foo",
            _sudo=True,
            _if=reload_cond,
        )
        assert ns.systemd.service.call_args_list == [
            call(
                name="Restart foo.timer on change",
                service="foo.timer",
                restarted=True,
                _sudo=True,
                _if=timer_op.did_change,
            ),
            call(
                name="Ensure foo.timer is running and enabled",
                service="foo.timer",
                running=True,
                enabled=True,
                _sudo=True,
            ),
        ]

    def test_remove_stops_disables_removes_units_and_extra_files(self) -> None:
        ns = MagicMock()
        timer_rm = MagicMock(name="timer_rm")
        service_rm = MagicMock(name="service_rm")
        script_rm = MagicMock(name="script_rm")
        ns.files.file.side_effect = [timer_rm, service_rm, script_rm]
        reload_cond = object()
        ns.any_changed.return_value = reload_cond

        with (
            patch.object(timer, "files", ns.files),
            patch.object(timer, "systemd", ns.systemd),
            patch.object(timer, "any_changed", ns.any_changed),
        ):
            _spec().remove()

        assert ns.systemd.service.call_args_list == [
            call(
                name="Stop and disable foo.timer",
                service="foo.timer",
                running=False,
                enabled=False,
                _sudo=True,
            ),
            call(
                name="Stop foo.service",
                service="foo.service",
                running=False,
                _sudo=True,
            ),
        ]
        assert ns.files.file.call_args_list == [
            call(
                name="Remove foo.timer unit",
                path=f"{timer.SYSTEMD_DIR}/foo.timer",
                present=False,
                _sudo=True,
            ),
            call(
                name="Remove foo.service unit",
                path=f"{timer.SYSTEMD_DIR}/foo.service",
                present=False,
                _sudo=True,
            ),
            call(
                name="Remove /usr/local/sbin/foo.sh",
                path="/usr/local/sbin/foo.sh",
                present=False,
                _sudo=True,
            ),
        ]
        ns.any_changed.assert_called_once_with(timer_rm, service_rm)
        ns.systemd.daemon_reload.assert_called_once_with(
            name="Reload systemd daemon after removing foo",
            _sudo=True,
            _if=reload_cond,
        )

    @pytest.mark.parametrize("enabled", [True, False])
    def test_sync_dispatches_by_enabled_flag(self, enabled: bool) -> None:
        spec = _spec()
        ops = TimerOps(service=MagicMock(), timer=MagicMock())
        with (
            patch.object(TimerSpec, "deploy", return_value=ops) as deploy,
            patch.object(TimerSpec, "remove") as remove,
        ):
            result = spec.sync(enabled=enabled)

        if enabled:
            deploy.assert_called_once_with()
            remove.assert_not_called()
            assert result == ops
        else:
            deploy.assert_not_called()
            remove.assert_called_once_with()
            assert result is None


class TestTimerTemplates:
    @pytest.mark.parametrize(
        "delay,persistent,expected",
        [
            (
                "6h",
                True,
                "[Unit]\n"
                "Description=Weekly Xray geodata update\n"
                "\n"
                "[Timer]\n"
                "OnCalendar=weekly\n"
                "RandomizedDelaySec=6h\n"
                "Persistent=true\n"
                "\n"
                "[Install]\n"
                "WantedBy=timers.target\n",
            ),
            (
                None,
                False,
                "[Unit]\n"
                "Description=Weekly Xray geodata update\n"
                "\n"
                "[Timer]\n"
                "OnCalendar=weekly\n"
                "Persistent=false\n"
                "\n"
                "[Install]\n"
                "WantedBy=timers.target\n",
            ),
        ],
        ids=["with-delay-persistent", "without-delay-nonpersistent"],
    )
    def test_timer_template_full_output(self, delay: str | None, persistent: bool, expected: str) -> None:
        rendered = render_template(
            "systemd/timer.j2",
            BLOCK_TRIM_ENV,
            DESCRIPTION="Weekly Xray geodata update",
            ON_CALENDAR="weekly",
            RANDOMIZED_DELAY_SEC=delay,
            PERSISTENT=persistent,
        )
        assert rendered == expected

    @pytest.mark.parametrize(
        "warp_enabled,expected",
        [
            (
                False,
                "[Unit]\n"
                "Description=Update Xray GeoIP and GeoSite data files\n"
                "Wants=network-online.target\n"
                "After=network-online.target\n"
                "\n"
                "[Service]\n"
                "Type=oneshot\n"
                "ExecStart=/usr/local/sbin/xray-geodata-update.sh /usr/local/share/xray\n"
                "StandardOutput=journal\n"
                "StandardError=journal\n",
            ),
            (
                True,
                "[Unit]\n"
                "Description=Update Xray GeoIP and GeoSite data files\n"
                "Wants=network-online.target\n"
                "After=network-online.target cloudflare-warp.service\n"
                "\n"
                "[Service]\n"
                "Type=oneshot\n"
                "ExecStart=/usr/local/sbin/xray-geodata-update.sh /usr/local/share/xray warp\n"
                "StandardOutput=journal\n"
                "StandardError=journal\n",
            ),
        ],
        ids=["warp-disabled", "warp-enabled"],
    )
    def test_xray_geodata_service_template_full_output(self, warp_enabled: bool, expected: str) -> None:
        rendered = render_template(
            "systemd/xray-geodata-update.service.j2",
            BLOCK_TRIM_ENV,
            UPDATE_SCRIPT="/usr/local/sbin/xray-geodata-update.sh",
            BASE_DIR="/usr/local/share/xray",
            WARP_ENABLED=warp_enabled,
            WARP_SERVICE="cloudflare-warp",
            WARP_IFACE="warp",
        )
        assert rendered == expected

    def test_xray_geodata_script_renders_valid_bash(self) -> None:
        rendered = render_template(
            "scripts/xray-geodata-update.sh.j2",
            BLOCK_TRIM_ENV,
            BASE_DIR="/usr/local/share/xray",
            GEO_REPO="Loyalsoldier/v2ray-rules-dat",
            GEO_FILES=("geoip.dat", "geosite.dat"),
            CURL_OPTS=runtime_curl_opts(),
        )
        assert rendered.startswith("#!/usr/bin/env bash\n")
        bash = shutil.which("bash") or "bash"
        subprocess.run([bash, "-n"], input=rendered, text=True, check=True)  # noqa: S603

"""Typed systemd timer deployment and removal helpers."""

from collections.abc import Mapping
from typing import Any, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pyinfra.api.operation import OperationMeta
from pyinfra.operations import files, systemd
from pyinfra.operations.util import any_changed

from nullforge.templates import BLOCK_TRIM_ENV, get_template_path


SYSTEMD_DIR = "/etc/systemd/system"
DEFAULT_TIMER_TEMPLATE = "systemd/timer.j2"


class TimerOps(NamedTuple):
    """Rendered service and timer unit operations."""

    service: OperationMeta
    timer: OperationMeta


class TimerSchedule(BaseModel):
    """Systemd timer schedule settings."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    on_calendar: str = Field(min_length=1)
    randomized_delay_sec: str | None = None
    persistent: bool = True

    def template_context(self) -> dict[str, Any]:
        return {
            "ON_CALENDAR": self.on_calendar,
            "RANDOMIZED_DELAY_SEC": self.randomized_delay_sec,
            "PERSISTENT": self.persistent,
        }


class TimerAsset(BaseModel):
    """Companion templated file deployed and removed with timer."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    template: str = Field(min_length=1)
    dest: str = Field(min_length=1)
    context: Mapping[str, Any] = Field(default_factory=dict)
    mode: str = "0755"
    user: str = "root"
    group: str = "root"

    def deploy(self) -> OperationMeta:
        """Render asset template to destination path."""

        return files.template(
            name=f"Deploy {self.dest}",
            src=get_template_path(self.template),
            dest=self.dest,
            user=self.user,
            group=self.group,
            mode=self.mode,
            jinja_env_kwargs=BLOCK_TRIM_ENV,
            _sudo=True,
            **self.context,
        )

    def remove(self) -> OperationMeta:
        """Remove asset file from destination path."""

        return files.file(
            name=f"Remove {self.dest}",
            path=self.dest,
            present=False,
            _sudo=True,
        )


class TimerSpec(BaseModel):
    """Declarative systemd service/timer unit pair."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1)
    description: str
    schedule: TimerSchedule
    service_template: str
    service_context: Mapping[str, Any] = Field(default_factory=dict)
    timer_template: str = DEFAULT_TIMER_TEMPLATE
    timer_context: Mapping[str, Any] = Field(default_factory=dict)
    assets: tuple[TimerAsset, ...] = ()

    @field_validator("name")
    @classmethod
    def _normalize_name(cls, v: str) -> str:
        normalized = v.strip().removesuffix(".timer").removesuffix(".service")
        if not normalized or "/" in normalized or any(ch.isspace() for ch in normalized):
            raise ValueError(f"invalid systemd unit name: {v!r}")
        return normalized

    @property
    def service_unit(self) -> str:
        return f"{self.name}.service"

    @property
    def timer_unit(self) -> str:
        return f"{self.name}.timer"

    @property
    def service_path(self) -> str:
        return f"{SYSTEMD_DIR}/{self.service_unit}"

    @property
    def timer_path(self) -> str:
        return f"{SYSTEMD_DIR}/{self.timer_unit}"

    def deploy(self) -> TimerOps:
        """Deploy, enable, and start assets and service/timer pair."""

        for asset in self.assets:
            asset.deploy()

        service_op = files.template(
            name=f"Deploy {self.name} systemd service",
            src=get_template_path(self.service_template),
            dest=self.service_path,
            mode="0644",
            jinja_env_kwargs=BLOCK_TRIM_ENV,
            _sudo=True,
            **self.service_context,
        )

        timer_data: dict[str, Any] = {
            "DESCRIPTION": self.description,
            **self.schedule.template_context(),
            **self.timer_context,
        }
        timer_op = files.template(
            name=f"Deploy {self.name} systemd timer",
            src=get_template_path(self.timer_template),
            dest=self.timer_path,
            mode="0644",
            jinja_env_kwargs=BLOCK_TRIM_ENV,
            _sudo=True,
            **timer_data,
        )

        systemd.daemon_reload(
            name=f"Reload systemd daemon for {self.name}",
            _sudo=True,
            _if=any_changed(service_op, timer_op),
        )

        systemd.service(
            name=f"Restart {self.timer_unit} on change",
            service=self.timer_unit,
            restarted=True,
            _sudo=True,
            _if=timer_op.did_change,
        )

        systemd.service(
            name=f"Ensure {self.timer_unit} is running and enabled",
            service=self.timer_unit,
            running=True,
            enabled=True,
            _sudo=True,
        )

        return TimerOps(service=service_op, timer=timer_op)

    def remove(self) -> None:
        """Stop, disable, and delete service/timer pair and assets."""

        systemd.service(
            name=f"Stop and disable {self.timer_unit}",
            service=self.timer_unit,
            running=False,
            enabled=False,
            _sudo=True,
        )

        systemd.service(
            name=f"Stop {self.service_unit}",
            service=self.service_unit,
            running=False,
            _sudo=True,
        )

        timer_rm = files.file(
            name=f"Remove {self.timer_unit} unit",
            path=self.timer_path,
            present=False,
            _sudo=True,
        )

        service_rm = files.file(
            name=f"Remove {self.service_unit} unit",
            path=self.service_path,
            present=False,
            _sudo=True,
        )

        for asset in self.assets:
            asset.remove()

        systemd.daemon_reload(
            name=f"Reload systemd daemon after removing {self.name}",
            _sudo=True,
            _if=any_changed(timer_rm, service_rm),
        )

    def sync(self, *, enabled: bool) -> TimerOps | None:
        """Deploy timer pair when enabled, otherwise remove it."""

        if enabled:
            return self.deploy()
        self.remove()
        return None

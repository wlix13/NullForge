"""Xray-core configuration mold."""

from pydantic import Field

from .base_mold import BaseMold, UserRefs


class XrayCoreMold(BaseMold):
    install: bool = Field(
        default=False,
        description="Whether to install Xray core",
    )
    acl_users: UserRefs = Field(
        default_factory=list,
        description="Non-admin users granted ACL access to Xray directories",
    )
    geodata_update: bool = Field(
        default=False,
        description="Enable weekly systemd timer to update geoip.dat and geosite.dat",
    )

    @property
    def is_active(self) -> bool:
        return self.install

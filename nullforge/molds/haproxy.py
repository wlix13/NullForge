"""HAProxy configuration mold."""

from pydantic import Field

from .base_mold import BaseMold, UserRefs


class HaproxyMold(BaseMold):
    install: bool = Field(
        default=False,
        description="Whether to install HAProxy proxy server",
    )
    version: str = Field(
        default="3.2",
        description=(
            "HAProxy version to install from `haproxy.debian.net` (Debian) or `vbernat PPA` (Ubuntu). "
            "Ignored on RHEL-based distros, which only offer version shipped by distro."
        ),
    )
    acl_users: UserRefs = Field(
        default_factory=list,
        description="Non-admin users granted ACL access to HAProxy directories",
    )

    @property
    def is_active(self) -> bool:
        return self.install

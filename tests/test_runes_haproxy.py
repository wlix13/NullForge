from unittest.mock import MagicMock, call, patch

from nullforge.models.users import UserRole
from nullforge.molds import FeaturesMold, HaproxyMold, UserMold, UsersMold
from nullforge.runes import haproxy


class TestDeployHaproxyAclGating:
    def test_syncs_acls_for_haproxy_and_pki_dirs(self) -> None:
        features = FeaturesMold(
            users=UsersMold(
                users=[
                    UserMold(name="ops", role=UserRole.ADMIN),
                    UserMold(
                        name="acme",
                        role=UserRole.DEPLOY,
                        sudo_commands=["/usr/bin/systemctl reload haproxy"],
                    ),
                    UserMold(name="viewer", role=UserRole.NONE),
                ]
            ),
            haproxy=HaproxyMold(install=True, acl_users=["acme"]),
        )
        ns = MagicMock()
        ns.host.data.features = features

        with (
            patch.object(haproxy, "host", ns.host),
            patch.object(haproxy, "_install_haproxy"),
            patch.object(haproxy, "_ensure_pki_dir"),
            patch.object(haproxy, "sync_acl_access", ns.sync),
        ):
            haproxy.deploy_haproxy()

        assert ns.sync.call_args_list == [
            call(
                features.users,
                haproxy.HAPROXY_DIR,
                [f"{haproxy.HAPROXY_DIR}/haproxy.cfg"],
                extra_users=["acme"],
            ),
            call(features.users, haproxy.PKI_DIR, extra_users=["acme"]),
        ]

from unittest.mock import MagicMock, patch

from nullforge.models.users import UserRole
from nullforge.molds import UserMold, UsersMold
from nullforge.smithy import admin


def _acl(
    access: dict[str, str] | None = None,
    default: dict[str, str] | None = None,
    tree_access: set[str] | None = None,
    tree_default: set[str] | None = None,
) -> admin.AclTree:
    a = dict(access or {})
    d = dict(default or {})
    return {
        "access": a,
        "default": d,
        "tree_access": set(a) if tree_access is None else set(tree_access),
        "tree_default": set(d) if tree_default is None else set(tree_default),
    }


def _wire_admin(acl_by_path: dict[str, admin.AclTree | None]) -> MagicMock:
    ns = MagicMock()
    ns.host.get_fact.side_effect = lambda fact, path="", _sudo=False: acl_by_path.get(path)
    return ns


class TestFileAcl:
    def test_metadata_and_command(self) -> None:
        fact = admin.FileAcl()
        assert fact.default() is None
        assert fact.requires_command("/etc/xray") == "getfacl"
        assert fact.command("/etc/xray").get_raw_value() == "getfacl -pPR /etc/xray 2>/dev/null || true"

    def test_process_parses_root_and_descendant_entries(self) -> None:
        output = [
            "# file: /etc/xray",
            "# owner: root",
            "# group: root",
            "user::rwx",
            "user:ops:rwx",
            "user:ro:rwx\t#effective:r--",
            "group::r-x",
            "mask::rwx",
            "other::r-x",
            "default:user::rwx",
            "default:user:ops:rwx",
            "default:user:ci:r-x\t#effective:r--",
            "",
            "# file: /etc/xray/sub",
            "# owner: root",
            "# group: root",
            "user::rwx",
            "user:stale:rwx",
            "default:user::rwx",
            "default:user:stale_d:rwx",
            "",
        ]
        assert admin.FileAcl().process(output) == {
            "access": {"ops": "rwx", "ro": "r--"},
            "default": {"ops": "rwx", "ci": "r--"},
            "tree_access": {"ops", "ro", "stale"},
            "tree_default": {"ops", "ci", "stale_d"},
        }

    def test_process_empty_output_returns_none(self) -> None:
        assert admin.FileAcl().process([]) is None

    def test_process_existing_dir_without_user_acls_returns_empty_tree(self) -> None:
        output = [
            "# file: /etc/xray",
            "# owner: root",
            "# group: root",
            "user::rwx",
            "group::r-x",
            "other::r-x",
        ]
        assert admin.FileAcl().process(output) == _acl()


class TestEnsureAclAccess:
    def test_grants_dir_default_and_file_acls_when_absent(self) -> None:
        ns = _wire_admin({})
        with patch.object(admin, "host", ns.host), patch.object(admin, "server", ns.server):
            admin.ensure_acl_access("ops", "/etc/xray", ["/etc/xray/config.json"])

        ns.server.shell.assert_called_once()
        assert ns.server.shell.call_args.kwargs == {
            "name": "Set ACLs on /etc/xray",
            "commands": [
                "[ -L /etc/xray ] || setfacl -PR -m u:ops:rwX /etc/xray",
                "[ -L /etc/xray ] || find /etc/xray -type d -exec setfacl -P -d -m u:ops:rwx {} +",
                "[ -L /etc/xray/config.json ] || [ ! -f /etc/xray/config.json ]"
                " || setfacl -P -m u:ops:rw /etc/xray/config.json",
            ],
            "_sudo": True,
        }

    def test_reapplies_when_effective_perms_masked_down(self) -> None:
        ns = _wire_admin(
            {
                "/etc/xray": _acl(access={"ops": "r--"}, default={"ops": "rwx"}),
                "/etc/xray/config.json": _acl(access={"ops": "r--"}),
            }
        )
        with patch.object(admin, "host", ns.host), patch.object(admin, "server", ns.server):
            admin.ensure_acl_access("ops", "/etc/xray", ["/etc/xray/config.json"])

        assert ns.server.shell.call_args.kwargs["commands"] == [
            "[ -L /etc/xray ] || setfacl -PR -m u:ops:rwX /etc/xray",
            "[ -L /etc/xray/config.json ] || [ ! -f /etc/xray/config.json ]"
            " || setfacl -P -m u:ops:rw /etc/xray/config.json",
        ]

    def test_skips_when_all_entries_present(self) -> None:
        ns = _wire_admin(
            {
                "/etc/xray/config.json": _acl(access={"ops": "rw-"}),
                "/etc/xray": _acl(access={"ops": "rwx"}, default={"ops": "rwx"}),
            }
        )
        with patch.object(admin, "host", ns.host), patch.object(admin, "server", ns.server):
            admin.ensure_acl_access("ops", "/etc/xray", ["/etc/xray/config.json"])

        ns.server.shell.assert_not_called()


class TestRevokeAclAccess:
    def test_revokes_dir_default_and_file_acls(self) -> None:
        ns = _wire_admin(
            {
                "/etc/xray": _acl(access={"ci": "rwx"}, default={"ci": "rwx"}),
                "/etc/xray/config.json": _acl(access={"ci": "rw-"}),
            }
        )
        with patch.object(admin, "host", ns.host), patch.object(admin, "server", ns.server):
            admin.revoke_acl_access("ci", "/etc/xray", ["/etc/xray/config.json"])

        ns.server.shell.assert_called_once()
        assert ns.server.shell.call_args.kwargs == {
            "name": "Revoke ACLs on /etc/xray",
            "commands": [
                "[ -L /etc/xray ] || [ ! -d /etc/xray ] || setfacl -PRn -x u:ci /etc/xray",
                "[ -L /etc/xray ] || [ ! -d /etc/xray ] || find /etc/xray -type d -exec setfacl -Pn -d -x u:ci {} +",
                "[ -L /etc/xray/config.json ] || [ ! -f /etc/xray/config.json ]"
                " || setfacl -Pn -x u:ci /etc/xray/config.json",
            ],
            "_sudo": True,
        }

    def test_revokes_descendant_only_acls_when_root_has_none(self) -> None:
        ns = _wire_admin(
            {
                "/etc/xray": _acl(tree_access={"ci"}, tree_default={"ci"}),
                "/etc/xray/config.json": _acl(),
            }
        )
        with patch.object(admin, "host", ns.host), patch.object(admin, "server", ns.server):
            admin.revoke_acl_access("ci", "/etc/xray", ["/etc/xray/config.json"])

        assert ns.server.shell.call_args.kwargs["commands"] == [
            "[ -L /etc/xray ] || [ ! -d /etc/xray ] || setfacl -PRn -x u:ci /etc/xray",
            "[ -L /etc/xray ] || [ ! -d /etc/xray ] || find /etc/xray -type d -exec setfacl -Pn -d -x u:ci {} +",
        ]

    def test_queues_guarded_revocation_when_paths_absent_at_prepare_time(self) -> None:
        ns = _wire_admin({})
        with patch.object(admin, "host", ns.host), patch.object(admin, "server", ns.server):
            admin.revoke_acl_access("ci", "/etc/haproxy", ["/etc/haproxy/haproxy.cfg"])

        assert ns.server.shell.call_args.kwargs["commands"] == [
            "[ -L /etc/haproxy ] || [ ! -d /etc/haproxy ] || setfacl -PRn -x u:ci /etc/haproxy",
            "[ -L /etc/haproxy ] || [ ! -d /etc/haproxy ]"
            " || find /etc/haproxy -type d -exec setfacl -Pn -d -x u:ci {} +",
            "[ -L /etc/haproxy/haproxy.cfg ] || [ ! -f /etc/haproxy/haproxy.cfg ]"
            " || setfacl -Pn -x u:ci /etc/haproxy/haproxy.cfg",
        ]

    def test_skips_when_user_has_no_acl_entries(self) -> None:
        ns = _wire_admin(
            {
                "/etc/xray/config.json": _acl(access={"ops": "rw-"}),
                "/etc/xray": _acl(access={"ops": "rwx"}, default={"ops": "rwx"}),
            }
        )
        with patch.object(admin, "host", ns.host), patch.object(admin, "server", ns.server):
            admin.revoke_acl_access("ci", "/etc/xray", ["/etc/xray/config.json"])

        ns.server.shell.assert_not_called()


class TestSyncAclAccess:
    def test_queries_facts_once_and_batches_grants_and_revokes(self) -> None:
        users = UsersMold(
            users=[
                UserMold(name="ops", role=UserRole.ADMIN),
                UserMold(name="ci-opt", role=UserRole.DEPLOY, sudo_commands=["/usr/bin/systemctl reload xray"]),
                UserMold(name="ci-no", role=UserRole.DEPLOY, sudo_commands=["/usr/bin/systemctl status xray"]),
                UserMold(name="viewer", role=UserRole.NONE),
            ]
        )
        ns = _wire_admin(
            {
                "/etc/xray": _acl(access={"ci-no": "rwx"}, default={"ci-no": "rwx"}),
                "/etc/xray/config.json": _acl(access={"ci-no": "rw-"}),
            }
        )
        with patch.object(admin, "host", ns.host), patch.object(admin, "server", ns.server):
            admin.sync_acl_access(users, "/etc/xray", ["/etc/xray/config.json"], extra_users=["ci-opt"])

        assert ns.host.get_fact.call_count == 2
        ns.server.shell.assert_called_once()
        cmds = ns.server.shell.call_args.kwargs["commands"]
        assert "[ -L /etc/xray ] || setfacl -PR -m u:ops:rwX /etc/xray" in cmds
        assert "[ -L /etc/xray ] || setfacl -PR -m u:ci-opt:rwX /etc/xray" in cmds
        assert "[ -L /etc/xray ] || [ ! -d /etc/xray ] || setfacl -PRn -x u:ci-no /etc/xray" in cmds
        assert (
            "[ -L /etc/xray ] || [ ! -d /etc/xray ] || find /etc/xray -type d -exec setfacl -Pn -d -x u:ci-no {} +"
            in cmds
        )
        assert not any("u:viewer" in cmd for cmd in cmds)

    def test_noop_for_empty_users(self) -> None:
        ns = _wire_admin({})
        with patch.object(admin, "host", ns.host), patch.object(admin, "server", ns.server):
            admin.sync_acl_access(UsersMold(), "/etc/xray")

        ns.host.get_fact.assert_not_called()
        ns.server.shell.assert_not_called()

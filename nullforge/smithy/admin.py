"""Admin utilities for NullForge."""

import shlex
from collections.abc import Collection, Iterable, Sequence
from typing import TypedDict, override

from pyinfra.api.command import QuoteString, StringCommand, make_formatted_string_command
from pyinfra.api.facts import FactBase
from pyinfra.context import host
from pyinfra.facts.server import User
from pyinfra.operations import server

from nullforge.models.users import UserRole
from nullforge.molds.user import UsersMold


class AclTree(TypedDict):
    access: dict[str, str]
    default: dict[str, str]
    tree_access: set[str]
    tree_default: set[str]


class FileAcl(FactBase[AclTree | None]):
    """Parse POSIX user ACL entries recursively into root and tree sets."""

    @staticmethod
    @override
    def default() -> AclTree | None:
        return None

    @override
    def requires_command(self, path: str) -> str:
        return "getfacl"

    @override
    def command(self, path: str) -> StringCommand:
        return make_formatted_string_command("getfacl -pPR {0} 2>/dev/null || true", QuoteString(path))

    @override
    def process(self, output: list[str]) -> AclTree | None:
        if not any(line.strip() for line in output):
            return None

        acl: AclTree = {
            "access": {},
            "default": {},
            "tree_access": set(),
            "tree_default": set(),
        }
        stanza = 0
        for raw_line in output:
            if raw_line.startswith("# file:"):
                stanza += 1
                continue
            entry, _, comment = raw_line.partition("#")
            effective = comment.removeprefix("effective:").strip() if comment.startswith("effective:") else ""
            match entry.strip().split(":"):
                case ["user", user, perms] if user:
                    acl["tree_access"].add(user)
                    if stanza <= 1:
                        acl["access"][user] = effective or perms
                case ["default", "user", user, perms] if user:
                    acl["tree_default"].add(user)
                    if stanza <= 1:
                        acl["default"][user] = effective or perms
        return acl


def is_root() -> bool:
    cache_key = "_nullforge_is_root"
    if hasattr(host.data, cache_key):
        return getattr(host.data, cache_key)

    result = host.get_fact(User) == "root"

    setattr(host.data, cache_key, result)
    return result


def _get_acl(path: str) -> AclTree | None:
    acl = host.get_fact(FileAcl, path=path, _sudo=True)
    return acl if isinstance(acl, dict) else None


def _grant_acl_cmds(
    username: str,
    directory: str,
    dir_acl: AclTree | None,
    file_acls: dict[str, AclTree | None],
) -> list[str]:
    cmds: list[str] = []
    q_rwx = shlex.quote(f"u:{username}:rwx")
    q_rw_upper_x = shlex.quote(f"u:{username}:rwX")
    q_dir = shlex.quote(directory)
    dir_guard = f"[ -L {q_dir} ] ||"

    if dir_acl is None or dir_acl["access"].get(username) != "rwx":
        cmds.append(f"{dir_guard} setfacl -PR -m {q_rw_upper_x} {q_dir}")

    if dir_acl is None or dir_acl["default"].get(username) != "rwx":
        cmds.append(f"{dir_guard} find {q_dir} -type d -exec setfacl -P -d -m {q_rwx} {{}} +")

    q_rw = shlex.quote(f"u:{username}:rw")
    for f, file_acl in file_acls.items():
        if file_acl is None or not set("rw").issubset(file_acl["access"].get(username, "")):
            q_f = shlex.quote(f)
            cmds.append(f"[ -L {q_f} ] || [ ! -f {q_f} ] || setfacl -P -m {q_rw} {q_f}")

    return cmds


def _revoke_acl_cmds(
    username: str,
    directory: str,
    dir_acl: AclTree | None,
    file_acls: dict[str, AclTree | None],
) -> list[str]:
    cmds: list[str] = []
    q_user = shlex.quote(f"u:{username}")
    q_dir = shlex.quote(directory)
    dir_guard = f"[ -L {q_dir} ] || [ ! -d {q_dir} ] ||"

    if dir_acl is None or username in dir_acl["tree_access"]:
        cmds.append(f"{dir_guard} setfacl -PRn -x {q_user} {q_dir}")

    if dir_acl is None or username in dir_acl["tree_default"]:
        cmds.append(f"{dir_guard} find {q_dir} -type d -exec setfacl -Pn -d -x {q_user} {{}} +")

    for f, file_acl in file_acls.items():
        if file_acl is None or username in file_acl["access"]:
            q_f = shlex.quote(f)
            cmds.append(f"[ -L {q_f} ] || [ ! -f {q_f} ] || setfacl -Pn -x {q_user} {q_f}")

    return cmds


def _apply_acls(
    name: str,
    directory: str,
    rw_files: Sequence[str],
    grant: Iterable[str],
    revoke: Iterable[str],
) -> None:
    dir_acl = _get_acl(directory)
    file_acls = {f: _get_acl(f) for f in rw_files}
    cmds = [
        *(cmd for user in grant for cmd in _grant_acl_cmds(user, directory, dir_acl, file_acls)),
        *(cmd for user in revoke for cmd in _revoke_acl_cmds(user, directory, dir_acl, file_acls)),
    ]
    if cmds:
        server.shell(name=name, commands=cmds, _sudo=True)


def ensure_acl_access(username: str, directory: str, rw_files: Sequence[str] = ()) -> None:
    """Grant user rwx ACL access on directory and optional rw on specific files."""

    _apply_acls(f"Set ACLs on {directory}", directory, rw_files, [username], ())


def revoke_acl_access(username: str, directory: str, rw_files: Sequence[str] = ()) -> None:
    """Remove user ACL entries from directory and specific files when present."""

    _apply_acls(f"Revoke ACLs on {directory}", directory, rw_files, (), [username])


def sync_acl_access(
    users: UsersMold,
    directory: str,
    rw_files: Sequence[str] = (),
    *,
    extra_users: Collection[str] = (),
) -> None:
    """Grant ACLs to admins and extra_users, revoke from other managed users."""

    if not users:
        return

    allowed = {u.name for u in users if u.role is UserRole.ADMIN} | set(extra_users)
    grant = [u.name for u in users if u.name in allowed]
    revoke = [u.name for u in users if u.name not in allowed]
    _apply_acls(f"Sync ACLs on {directory}", directory, rw_files, grant, revoke)

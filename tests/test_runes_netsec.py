import io
from unittest.mock import patch

import pytest

from nullforge.models.netsec import (
    CLASSICAL_KEX_ALGORITHMS,
    PQ_KEX_ALGORITHMS,
    WEAK_KEX_PATTERNS,
    WEAK_MAC_PATTERNS,
    SshHostKeyType,
)
from nullforge.molds import FeaturesMold, FirewallRule, NetSecMold, SshMold, WarpMold
from nullforge.runes import netsec as netsec_rune
from nullforge.runes.netsec import (
    _build_firewalld_commands,
    _build_sshd_dropin,
    _build_ufw_command,
    _ipv6_path,
    _resolve_conntrack_sysctls,
    _rules_checksum,
    _supported_algorithms,
    _supported_kex_algorithms,
    _ufw_ipv6_rules,
)
from nullforge.smithy.network import conntrack_max_for


class TestBuildUfwCommand:
    def _rule(self, **kwargs) -> FirewallRule:
        return FirewallRule(**kwargs)

    def test_basic_allow(self) -> None:
        cmd = _build_ufw_command(self._rule(port=22, action="allow"))
        assert "ufw allow" in cmd
        assert "port 22" in cmd

    def test_deny_with_proto(self) -> None:
        cmd = _build_ufw_command(self._rule(port=80, action="deny", proto="tcp"))
        assert "deny" in cmd
        assert "proto tcp" in cmd

    def test_from_ip(self) -> None:
        cmd = _build_ufw_command(self._rule(from_ip="10.0.0.0/8", action="allow"))
        assert "from 10.0.0.0/8" in cmd

    def test_any_proto_omitted(self) -> None:
        cmd = _build_ufw_command(self._rule(port=22, proto="any"))
        assert "proto" not in cmd

    def test_comment_included(self) -> None:
        cmd = _build_ufw_command(self._rule(port=22, comment="SSH"))
        assert '"SSH"' in cmd

    def test_interface_included(self) -> None:
        cmd = _build_ufw_command(self._rule(port=443, interface="eth0"))
        assert "on eth0" in cmd


class TestBuildFirewalldCommands:
    def _rule(self, **kwargs) -> FirewallRule:
        return FirewallRule(**kwargs)

    def test_simple_allow_port_tcp(self) -> None:
        cmds = _build_firewalld_commands(self._rule(port=80, proto="tcp", action="allow"))
        assert len(cmds) == 1
        assert "--add-port=80/tcp" in cmds[0]

    def test_simple_allow_port_any_generates_two(self) -> None:
        cmds = _build_firewalld_commands(self._rule(port=443, proto="any", action="allow"))
        assert len(cmds) == 2
        assert any("tcp" in c for c in cmds)
        assert any("udp" in c for c in cmds)

    def test_rich_rule_with_source(self) -> None:
        cmds = _build_firewalld_commands(self._rule(port=22, proto="tcp", from_ip="10.0.0.0/8", action="allow"))
        assert len(cmds) == 1
        assert "add-rich-rule" in cmds[0]
        assert "source" in cmds[0]

    def test_deny_action(self) -> None:
        cmds = _build_firewalld_commands(self._rule(port=22, action="deny", from_ip="1.2.3.4"))
        assert "drop" in cmds[0]

    def test_out_direction_raises(self) -> None:
        with pytest.raises(ValueError, match="direction='out'"):
            _build_firewalld_commands(self._rule(port=22, direction="out"))

    def test_limit_action_raises(self) -> None:
        with pytest.raises(ValueError, match="action='limit'"):
            _build_firewalld_commands(self._rule(port=22, action="limit"))

    def test_no_port_no_proto_in_rich_rule(self) -> None:
        cmds = _build_firewalld_commands(self._rule(from_ip="10.0.0.0/8", action="deny"))
        assert "port" not in cmds[0]


class TestResolveConntrackSysctls:
    MAX_KEY = "net.netfilter.nf_conntrack_max"
    TOTAL_MEMORY = 2048

    def test_none_passes_through(self) -> None:
        assert _resolve_conntrack_sysctls(None) is None

    def test_empty_passes_through(self) -> None:
        assert _resolve_conntrack_sysctls({}) == {}

    def test_skipped_when_module_not_loaded(self) -> None:
        with patch("nullforge.runes.netsec.module_loaded", return_value=False):
            assert _resolve_conntrack_sysctls({"net.netfilter.nf_conntrack_udp_timeout": 30}) is None

    def test_injects_ram_derived_sizing(self) -> None:
        with (
            patch("nullforge.runes.netsec.module_loaded", return_value=True),
            patch("nullforge.runes.netsec.get_total_memory", return_value=self.TOTAL_MEMORY),
        ):
            result = _resolve_conntrack_sysctls({"net.netfilter.nf_conntrack_udp_timeout": 30})

        ct_max_target = conntrack_max_for(self.TOTAL_MEMORY)
        ct_buckets = max(4096, (ct_max_target + 3) // 4)
        assert result is not None
        assert result[self.MAX_KEY] == ct_buckets * 4
        assert ct_max_target <= result[self.MAX_KEY] <= ct_max_target + 3
        # configured timeouts are preserved alongside the injected sizing
        assert result["net.netfilter.nf_conntrack_udp_timeout"] == 30

    def test_explicit_max_overrides_runtime_value(self) -> None:
        with (
            patch("nullforge.runes.netsec.module_loaded", return_value=True),
            patch("nullforge.runes.netsec.get_total_memory", return_value=self.TOTAL_MEMORY),
        ):
            result = _resolve_conntrack_sysctls({self.MAX_KEY: 99})

        assert result is not None
        assert result[self.MAX_KEY] == 99


class TestBuildSshdDropin:
    ALL_SUPPORTED = frozenset(PQ_KEX_ALGORITHMS + CLASSICAL_KEX_ALGORITHMS)

    def test_everything_off_renders_nothing(self) -> None:
        mold = SshMold(pq_kex_priority=False, strip_weak_algorithms=False)
        assert _build_sshd_dropin(mold, self.ALL_SUPPORTED, None) == ""

    def test_pq_only_filters_unsupported_algorithms(self) -> None:
        supported = frozenset({"sntrup761x25519-sha512@openssh.com", "curve25519-sha256"})
        content = _build_sshd_dropin(SshMold(strip_weak_algorithms=False), supported, None)
        assert "KexAlgorithms ^sntrup761x25519-sha512@openssh.com" in content
        assert "mlkem768" not in content

    def test_pq_only_without_support_renders_nothing(self) -> None:
        assert _build_sshd_dropin(SshMold(strip_weak_algorithms=False), frozenset(), None) == ""

    def test_strip_allowlist_filters_unsupported(self) -> None:
        supported = frozenset({"mlkem768x25519-sha256", "curve25519-sha256"})
        content = _build_sshd_dropin(SshMold(), supported, None)
        assert "KexAlgorithms mlkem768x25519-sha256,curve25519-sha256\n" in content

    def test_strip_without_pq_support_falls_back_to_removal_patterns(self) -> None:
        content = _build_sshd_dropin(SshMold(), frozenset(), None)
        assert f"KexAlgorithms -{WEAK_KEX_PATTERNS}" in content

    def test_strip_with_pq_disabled_uses_classical_allowlist(self) -> None:
        content = _build_sshd_dropin(SshMold(pq_kex_priority=False), self.ALL_SUPPORTED, None)
        assert "KexAlgorithms curve25519-sha256,curve25519-sha256@libssh.org" in content
        assert "mlkem768" not in content
        assert "sntrup761" not in content

    def test_strip_adds_mac_and_ca_directives(self) -> None:
        content = _build_sshd_dropin(SshMold(), self.ALL_SUPPORTED, None)
        assert f"MACs -{WEAK_MAC_PATTERNS}" in content
        assert "CASignatureAlgorithms -ssh-rsa" in content

    def test_no_strip_omits_mac_and_ca_directives(self) -> None:
        content = _build_sshd_dropin(SshMold(strip_weak_algorithms=False), self.ALL_SUPPORTED, None)
        assert "MACs" not in content
        assert "CASignatureAlgorithms" not in content

    def test_host_keys_render_hostkey_lines_and_explicit_algorithms(self) -> None:
        mold = SshMold(
            host_keys=[SshHostKeyType.ED25519, SshHostKeyType.RSA],
            pq_kex_priority=False,
            strip_weak_algorithms=False,
        )
        content = _build_sshd_dropin(mold, frozenset(), ["ed25519", "rsa"])
        assert content.splitlines()[1:] == [
            "HostKey /etc/ssh/ssh_host_ed25519_key",
            "HostKey /etc/ssh/ssh_host_rsa_key",
            "HostKeyAlgorithms ssh-ed25519,rsa-sha2-512,rsa-sha2-256",
        ]
        assert "ecdsa" not in content

    def test_host_keys_pq_first_with_ed25519_fallback_renders_algorithms(self) -> None:
        mold = SshMold(
            host_keys=[SshHostKeyType.MLDSA44_ED25519, SshHostKeyType.ED25519],
            pq_kex_priority=False,
            strip_weak_algorithms=False,
        )
        content = _build_sshd_dropin(mold, frozenset(), ["mldsa44-ed25519", "ed25519"])
        lines = content.splitlines()
        assert "HostKey /etc/ssh/ssh_host_mldsa44-ed25519_key" in lines
        assert "HostKey /etc/ssh/ssh_host_ed25519_key" in lines
        assert "HostKeyAlgorithms ssh-mldsa44-ed25519,ssh-ed25519" in lines


class TestFilterDhModuli:
    def test_skips_when_no_weak_moduli(self) -> None:
        with patch.object(netsec_rune.host, "get_fact", return_value=""):
            assert netsec_rune._filter_dh_moduli() is None

    def test_filters_when_weak_moduli_present(self) -> None:
        with patch.object(netsec_rune.host, "get_fact", return_value="20250101 2 6 100 2047 2 c0ffee"):
            assert netsec_rune._filter_dh_moduli() is not None


class TestSupportedKexAlgorithms:
    def test_parses_and_strips_command_output(self) -> None:
        with patch.object(netsec_rune.host, "get_fact", return_value="curve25519-sha256\n mlkem768x25519-sha256 \n\n"):
            assert _supported_kex_algorithms() == frozenset({"curve25519-sha256", "mlkem768x25519-sha256"})

    def test_empty_output_yields_empty_set(self) -> None:
        with patch.object(netsec_rune.host, "get_fact", return_value=""):
            assert _supported_kex_algorithms() == frozenset()


class TestSupportedAlgorithms:
    def test_parses_key_algorithms(self) -> None:
        with patch.object(netsec_rune.host, "get_fact", return_value="ssh-ed25519\n ssh-mldsa44-ed25519 \n\n"):
            assert _supported_algorithms("key") == frozenset({"ssh-ed25519", "ssh-mldsa44-ed25519"})

    def test_empty_output_yields_empty_set(self) -> None:
        with patch.object(netsec_rune.host, "get_fact", return_value=""):
            assert _supported_algorithms("key") == frozenset()


class TestConfigureSshdDropin:
    def _mock_get_fact(
        self,
        supported_keys: frozenset[str],
        supported_kex: frozenset[str],
        file_fact,
        file_contents: list[str],
    ):
        """Return side_effect that dispatches on fact class and command string."""

        def _side_effect(*a, **kw):
            if not a:
                return ""
            fact_cls = a[0]
            if fact_cls is netsec_rune.Command:
                cmd = a[1] if len(a) > 1 else ""
                if "ssh -Q key" in cmd:
                    return "\n".join(supported_keys) + "\n"
                if "ssh -Q kex" in cmd:
                    return "\n".join(supported_kex) + "\n"
                return ""
            if fact_cls is netsec_rune.File:
                return file_fact
            if fact_cls is netsec_rune.FileContents:
                return file_contents
            return ""

        return _side_effect

    def test_host_key_filtering_drops_unsupported_pq_keeps_ed25519(self) -> None:
        """supported_keys has only ed25519; PQ key filtered out, ed25519 kept."""
        side_effect = self._mock_get_fact(
            supported_keys=frozenset({"ssh-ed25519"}),
            supported_kex=frozenset({"curve25519-sha256"}),
            file_fact={"size": 1234},
            file_contents=["Include /etc/ssh/sshd_config.d/*.conf\n"],
        )
        with patch.object(netsec_rune.host, "get_fact", side_effect=side_effect):
            with patch("nullforge.runes.netsec.server.shell"):
                ssh_opts = SshMold(host_keys=[SshHostKeyType.MLDSA44_ED25519, SshHostKeyType.ED25519])
                config_ops = netsec_rune._configure_sshd_dropin(ssh_opts)
                for op in config_ops:
                    if getattr(op, "name", "") == "Configure sshd drop-in":
                        content = getattr(op, "src", io.StringIO()).getvalue()
                        assert "ssh_host_mldsa44-ed25519_key" not in content
                        assert "ssh_host_ed25519_key" in content
                        assert "HostKeyAlgorithms ssh-ed25519" in content
                        break

    def test_empty_after_filter_falls_back_to_ed25519(self) -> None:
        """supported_keys empty; PQ key filtered out, fallback to ed25519."""
        side_effect = self._mock_get_fact(
            supported_keys=frozenset(),
            supported_kex=frozenset({"curve25519-sha256"}),
            file_fact={"size": 1234},
            file_contents=["Include /etc/ssh/sshd_config.d/*.conf\n"],
        )
        with patch.object(netsec_rune.host, "get_fact", side_effect=side_effect):
            with patch("nullforge.runes.netsec.server.shell"):
                ssh_opts = SshMold(host_keys=[SshHostKeyType.MLDSA44_ED25519])
                config_ops = netsec_rune._configure_sshd_dropin(ssh_opts)
                for op in config_ops:
                    if getattr(op, "name", "") == "Configure sshd drop-in":
                        content = getattr(op, "src", io.StringIO()).getvalue()
                        assert "ssh_host_ed25519_key" in content
                        assert "HostKeyAlgorithms ssh-ed25519" in content
                        break

    def test_host_key_both_pq_and_ed25519_supported_renders_both(self) -> None:
        """supported_keys has both mldsa44-ed25519 and ed25519; both rendered in order."""
        side_effect = self._mock_get_fact(
            supported_keys=frozenset({"ssh-mldsa44-ed25519", "ssh-ed25519"}),
            supported_kex=frozenset({"curve25519-sha256"}),
            file_fact={"size": 1234},
            file_contents=["Include /etc/ssh/sshd_config.d/*.conf\n"],
        )
        with patch.object(netsec_rune.host, "get_fact", side_effect=side_effect):
            with patch("nullforge.runes.netsec.server.shell"):
                ssh_opts = SshMold(host_keys=[SshHostKeyType.MLDSA44_ED25519, SshHostKeyType.ED25519])
                config_ops = netsec_rune._configure_sshd_dropin(ssh_opts)
                for op in config_ops:
                    if getattr(op, "name", "") == "Configure sshd drop-in":
                        content = getattr(op, "src", io.StringIO()).getvalue()
                        lines = content.splitlines()
                        assert "HostKey /etc/ssh/ssh_host_mldsa44-ed25519_key" in lines
                        assert "HostKey /etc/ssh/ssh_host_ed25519_key" in lines
                        assert "HostKeyAlgorithms ssh-mldsa44-ed25519,ssh-ed25519" in lines
                        break

    def test_key_generation_skipped_when_file_exists_with_size(self) -> None:
        """File fact returns size dict; no generate shell call."""
        side_effect = self._mock_get_fact(
            supported_keys=frozenset({"ssh-ed25519"}),
            supported_kex=frozenset({"curve25519-sha256"}),
            file_fact={"size": 1234},
            file_contents=["Include /etc/ssh/sshd_config.d/*.conf\n"],
        )
        with patch.object(netsec_rune.host, "get_fact", side_effect=side_effect):
            with patch("nullforge.runes.netsec.server.shell") as mock_shell:
                ssh_opts = SshMold(host_keys=[SshHostKeyType.ED25519])
                netsec_rune._configure_sshd_dropin(ssh_opts)
                generate_calls = [c for c in mock_shell.call_args_list if "Generate" in str(c)]
                assert len(generate_calls) == 0

    def test_key_generation_when_fact_is_none(self) -> None:
        """File fact returns None; generate shell called once."""
        side_effect = self._mock_get_fact(
            supported_keys=frozenset({"ssh-ed25519"}),
            supported_kex=frozenset({"curve25519-sha256"}),
            file_fact=None,
            file_contents=["Include /etc/ssh/sshd_config.d/*.conf\n"],
        )
        with patch.object(netsec_rune.host, "get_fact", side_effect=side_effect):
            with patch("nullforge.runes.netsec.server.shell") as mock_shell:
                ssh_opts = SshMold(host_keys=[SshHostKeyType.ED25519])
                netsec_rune._configure_sshd_dropin(ssh_opts)
                generate_calls = [c for c in mock_shell.call_args_list if "Generate ed25519 host key" in str(c)]
                assert len(generate_calls) == 1

    def test_include_detection_active_no_op(self) -> None:
        """FileContents has active Include; no uncomment/prepend ops."""
        side_effect = self._mock_get_fact(
            supported_keys=frozenset({"ssh-ed25519"}),
            supported_kex=frozenset({"curve25519-sha256"}),
            file_fact={"size": 1234},
            file_contents=["Include /etc/ssh/sshd_config.d/*.conf\n"],
        )
        with patch.object(netsec_rune.host, "get_fact", side_effect=side_effect):
            with (
                patch("nullforge.runes.netsec.server.shell") as mock_shell,
                patch("nullforge.runes.netsec.files.line") as mock_line,
                patch("nullforge.runes.netsec.files.put"),
            ):
                ssh_opts = SshMold(host_keys=[SshHostKeyType.ED25519])
                netsec_rune._configure_sshd_dropin(ssh_opts)
                uncomment_calls = [
                    c for c in mock_line.call_args_list if c.kwargs.get("name", "").startswith("Uncomment")
                ]
                prepend_line_calls = [
                    c for c in mock_line.call_args_list if c.kwargs.get("name", "").startswith("Prepend")
                ]
                prepend_shell_calls = [
                    c for c in mock_shell.call_args_list if c.kwargs.get("name", "").startswith("Prepend")
                ]
                assert len(uncomment_calls) == 0
                assert len(prepend_line_calls) == 0
                assert len(prepend_shell_calls) == 0

    def test_include_detection_commented_uncomments(self) -> None:
        """FileContents has commented Include; uncomment op generated."""
        side_effect = self._mock_get_fact(
            supported_keys=frozenset({"ssh-ed25519"}),
            supported_kex=frozenset({"curve25519-sha256"}),
            file_fact={"size": 1234},
            file_contents=["#Include /etc/ssh/sshd_config.d/*.conf\n"],
        )
        with patch.object(netsec_rune.host, "get_fact", side_effect=side_effect):
            with (
                patch("nullforge.runes.netsec.server.shell"),
                patch("nullforge.runes.netsec.files.line") as mock_line,
                patch("nullforge.runes.netsec.files.put"),
            ):
                ssh_opts = SshMold(host_keys=[SshHostKeyType.ED25519])
                netsec_rune._configure_sshd_dropin(ssh_opts)
                uncomment_calls = [
                    c for c in mock_line.call_args_list if c.kwargs.get("name", "").startswith("Uncomment")
                ]
                assert len(uncomment_calls) == 1
                assert uncomment_calls[0].kwargs.get("name") == "Uncomment sshd_config.d Include"

    def test_include_detection_absent_prepends(self) -> None:
        """FileContents has no Include; prepend shell op generated."""
        side_effect = self._mock_get_fact(
            supported_keys=frozenset({"ssh-ed25519"}),
            supported_kex=frozenset({"curve25519-sha256"}),
            file_fact={"size": 1234},
            file_contents=["# some comment\n"],
        )
        with patch.object(netsec_rune.host, "get_fact", side_effect=side_effect):
            with (
                patch("nullforge.runes.netsec.server.shell") as mock_shell,
                patch("nullforge.runes.netsec.files.line"),
                patch("nullforge.runes.netsec.files.put"),
            ):
                ssh_opts = SshMold(host_keys=[SshHostKeyType.ED25519])
                netsec_rune._configure_sshd_dropin(ssh_opts)
                prepend_shell_calls = [
                    c for c in mock_shell.call_args_list if c.kwargs.get("name", "").startswith("Prepend")
                ]
                assert len(prepend_shell_calls) == 1
                assert prepend_shell_calls[0].kwargs.get("name") == "Prepend sshd_config.d Include at top"


class TestKexDirective:
    def test_strip_weak_with_pq_priority_false_yields_classical_allowlist(self) -> None:
        supported = frozenset({"mlkem768x25519-sha256", "curve25519-sha256", "diffie-hellman-group16-sha512"})
        mold = SshMold(pq_kex_priority=False, strip_weak_algorithms=True)
        kex = netsec_rune._kex_directive(mold, supported)
        assert kex == "curve25519-sha256,diffie-hellman-group16-sha512"

    def test_strip_weak_no_supported_yields_removal_patterns(self) -> None:
        mold = SshMold(pq_kex_priority=False, strip_weak_algorithms=True)
        kex = netsec_rune._kex_directive(mold, frozenset())
        assert kex == f"-{WEAK_KEX_PATTERNS}"


class TestIpv6Path:
    def _features(self, warp_install: bool, warp_iface: str = "warp") -> FeaturesMold:
        return FeaturesMold(warp=WarpMold(install=warp_install, iface=warp_iface))

    def test_native_ipv6_true(self) -> None:
        with patch("nullforge.runes.netsec.has_ipv6", return_value=True):
            assert _ipv6_path(self._features(warp_install=False)) is True

    def test_warp_installed_no_native_true(self) -> None:
        with patch("nullforge.runes.netsec.has_ipv6", return_value=False):
            assert _ipv6_path(self._features(warp_install=True)) is True

    def test_neither_false(self) -> None:
        with patch("nullforge.runes.netsec.has_ipv6", return_value=False):
            assert _ipv6_path(self._features(warp_install=False)) is False


class TestUfwIpv6Rules:
    def _netsec_opts(self, firewall_rules: list[FirewallRule] | None = None) -> NetSecMold:
        return NetSecMold(firewall_rules=firewall_rules or [])

    def _features(self, warp_install: bool, warp_iface: str = "warp") -> FeaturesMold:
        return FeaturesMold(warp=WarpMold(install=warp_install, iface=warp_iface))

    def _ipv6_rule(self) -> FirewallRule:
        return FirewallRule(from_ip="2001:db8::/32", action="allow", comment="IPv6 rule")

    def _ipv4_rule(self) -> FirewallRule:
        return FirewallRule(from_ip="10.0.0.0/8", action="allow", comment="IPv4 rule")

    def test_warp_only_manage_true_rules_retained(self) -> None:
        opts = self._netsec_opts([self._ipv6_rule(), self._ipv4_rule()])
        feats = self._features(warp_install=True)
        with patch("nullforge.runes.netsec.has_ipv6", return_value=False):
            manage, rules = _ufw_ipv6_rules(opts, feats)
        assert manage is True
        assert len(rules) == 2
        assert rules[0].comment == "IPv6 rule"
        assert rules[1].comment == "IPv4 rule"

    def test_native_ipv6_no_warp_manage_true_rules_unchanged(self) -> None:
        opts = self._netsec_opts([self._ipv6_rule(), self._ipv4_rule()])
        feats = self._features(warp_install=False)
        with patch("nullforge.runes.netsec.has_ipv6", return_value=True):
            manage, rules = _ufw_ipv6_rules(opts, feats)
        assert manage is True
        assert len(rules) == 2
        assert rules[0].comment == "IPv6 rule"
        assert rules[1].comment == "IPv4 rule"

    def test_neither_manage_false_ipv6_rules_dropped(self) -> None:
        opts = self._netsec_opts([self._ipv6_rule(), self._ipv4_rule()])
        feats = self._features(warp_install=False)
        with patch("nullforge.runes.netsec.has_ipv6", return_value=False):
            manage, rules = _ufw_ipv6_rules(opts, feats)
        assert manage is False
        assert len(rules) == 1
        assert rules[0].comment == "IPv4 rule"

    def test_native_ipv6_plus_warp_manage_true_no_warp_rules(self) -> None:
        opts = self._netsec_opts([self._ipv6_rule(), self._ipv4_rule()])
        feats = self._features(warp_install=True)
        with patch("nullforge.runes.netsec.has_ipv6", return_value=True):
            manage, rules = _ufw_ipv6_rules(opts, feats)
        assert manage is True
        assert len(rules) == 2
        assert rules[0].comment == "IPv6 rule"
        assert rules[1].comment == "IPv4 rule"


class TestRulesChecksum:
    def _rule(self, **kwargs) -> FirewallRule:
        return FirewallRule(**kwargs)

    def test_stable_for_identical_inputs(self) -> None:
        rules = [self._rule(port=22, action="allow"), self._rule(port=443, action="allow")]
        h1 = _rules_checksum(rules, True)
        h2 = _rules_checksum(rules, True)
        assert h1 == h2

    def test_differs_when_ipv6_flag_differs(self) -> None:
        rules = [self._rule(port=22, action="allow")]
        h1 = _rules_checksum(rules, True)
        h2 = _rules_checksum(rules, False)
        assert h1 != h2

    def test_differs_when_rules_differ(self) -> None:
        rules1 = [self._rule(port=22, action="allow")]
        rules2 = [self._rule(port=443, action="allow")]
        h1 = _rules_checksum(rules1, True)
        h2 = _rules_checksum(rules2, True)
        assert h1 != h2

    def test_order_independent(self) -> None:
        rules1 = [self._rule(port=22, action="allow"), self._rule(port=443, action="allow")]
        rules2 = [self._rule(port=443, action="allow"), self._rule(port=22, action="allow")]
        h1 = _rules_checksum(rules1, True)
        h2 = _rules_checksum(rules2, True)
        assert h1 == h2

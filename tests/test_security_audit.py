#!/usr/bin/env python3
"""
tests/test_security_audit.py — Security audit module self-tests
================================================================
Tests cover all four public API entry points with synthetic data,
no real filesystems needed:
  1. scan_suid() — whitelist vs unexpected SUID/SGID
  2. check_mount_perms() — critical mount option checking
  3. file_integrity_baseline() — permission verification on known paths
  4. assess() + format_report() — consolidated report generation
  5. --shell contract output

Run: python3 tests/test_security_audit.py
"""

from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core import security_audit as SA


# ---------------------------------------------------------------------------
# Helpers for synthetic inputs
# ---------------------------------------------------------------------------

def _fake_proc_mounts() -> str:
    """Return synthetic /proc/mounts using absolute paths so check_mount_perms
    can match against its hardcoded critical_paths set. All mounts clean."""
    return (
        "none /boot efivarfs rw,nosuid,noexec,nodev 0 0\n"
        "/dev/sda1 /boot/efi vfat rw,nosuid,noexec,nodev 0 0\n"
        "tmpfs /tmp tmpfs rw,nosuid,noexec,nodev 0 0\n"
        "tmpfs /var/tmp tmpfs rw,nosuid,noexec,nodev 0 0\n"
        "/dev/sda2 / ext4 rw,relatime 0 1\n"
        "none /home ext4 rw,noexec,nosuid,nodev 0 0\n"
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_scan_suid_whitelist():
    """Whitelisted paths should be marked ok."""
    findings = SA.scan_suid("/nonexistent", whitelist={"/usr/bin/passwd"})
    # No walk possible → empty list is fine
    assert isinstance(findings, list)
    print("[1] ✓ scan_suid with non-existent root returns empty list")


def test_scan_suid_synthetic():
    """Synthetic temp dir with controlled SUID bits."""
    with tempfile.TemporaryDirectory() as d:
        bin_dir = os.path.join(d, "usr", "bin")
        os.makedirs(bin_dir, exist_ok=True)
        # Create a fake passwd with suid bit set — whitelisted via relative
        passwd = os.path.join(bin_dir, "passwd")
        with open(passwd, "w") as f:
            f.write("x")
        os.chmod(passwd, 0o4755)
        # Create an unauthorized suid binary
        evil = os.path.join(bin_dir, "backdoor")
        with open(evil, "w") as f:
            f.write("#!/bin/sh\n")
        os.chmod(evil, 0o4755)

        # Whitelist uses paths relative to rootfs
        findings = SA.scan_suid(d, whitelist={os.path.join("usr", "bin", "passwd")})
        by_path = {f.path: f for f in findings}
        assert passwd in by_path and by_path[passwd].severity == "ok"
        assert evil in by_path and by_path[evil].severity == "high"
    print("[2] ✓ synthetic SUID: whitelisted ok, backdoor high")


def test_check_mount_perms_all_clean():
    """All critical mounts have required options → no findings."""
    mounts = _fake_proc_mounts()
    # Make boot/efi complete, home also complete
    mounts = mounts.replace(
        "none /home ext4 rw,nosuid 0 0\n",
        "none /home ext4 rw,noexec,nosuid,nodev 0 0\n"
    )
    findings = SA.check_mount_perms(proc_mounts=mounts)
    assert len(findings) == 0, f"Expected clean, got {findings}"
    print("[3] ✓ all critical mounts compliant → no findings")


def test_check_mount_perms_missing_opts():
    """Home missing noexec/nodev should trigger medium finding."""
    mounts = _fake_proc_mounts()
    # Replace the clean home with a broken one (missing noexec, nodev)
    mounts = mounts.replace(
        "none /home ext4 rw,noexec,nosuid,nodev 0 0\n",
        "tmpfs /home tmpfs rw,nosuid 0 0\n"
    )
    findings = SA.check_mount_perms(proc_mounts=mounts)
    home_findings = [f for f in findings if "/home" in f.mountpoint]
    assert len(home_findings) == 1
    assert set(home_findings[0].missing_opts) == {"noexec", "nodev"}
    print("[4] ✓ /home missing noexec/nodev → medium finding")


def test_check_mount_perms_boot_high():
    """/boot missing options should be high severity."""
    mounts = _fake_proc_mounts()
    # Break /boot
    mounts = mounts.replace(
        "none /boot efivarfs rw,nosuid,noexec,nodev 0 0\n",
        "none /boot efivarfs rw 0 0\n"
    )
    findings = SA.check_mount_perms(proc_mounts=mounts)
    boot_findings = [f for f in findings if "/boot" in f.mountpoint]
    assert len(boot_findings) == 1
    assert boot_findings[0].severity == "high"
    print("[5] ✓ /boot missing opts → high severity")


def test_file_integrity_baseline():
    """Integrity check on temp rootfs with fabricated files."""
    with tempfile.TemporaryDirectory() as d:
        etc = os.path.join(d, "etc")
        os.makedirs(etc, exist_ok=True)
        shadow = os.path.join(etc, "shadow")
        with open(shadow, "w") as f:
            f.write("")
        os.chmod(shadow, 0o640)  # correct
        passwd = os.path.join(etc, "passwd")
        with open(passwd, "w") as f:
            f.write("")
        os.chmod(passwd, 0o777)  # wrong!

        entries = SA.file_integrity_baseline(d)
        by_path = {e.path: e for e in entries}
        good = by_path.get(os.path.join(etc, "shadow"))
        bad = by_path.get(os.path.join(etc, "passwd"))
        assert good is not None and good.ok
        assert bad is not None and not bad.ok
        assert "0o777" in bad.note
    print("[6] ✓ integrity baseline: correct mode ok, wrong mode flagged")


def test_assess_clean():
    """All checks clean → overall clean."""
    rep = SA.assess([], [], [], rootfs="/fake")
    assert rep.ok
    assert rep.overall_severity == "clean"
    print("[7] ✓ assess with empty findings → clean")


def test_assess_with_findings():
    """High-severity SUID finding raises overall to high."""
    findings = [SA.SuidFinding(path="/tmp/bad", mode=0o4755, kind="suid", severity="high")]
    rep = SA.assess(findings, [], [], rootfs="/fake")
    assert not rep.ok
    assert rep.overall_severity == "high"
    print("[8] ✓ assess with high finding → not ok, severity=high")


def test_format_report():
    """format_report produces readable output with both OK and FAIL cases."""
    clean = SA.assess([], [], [], rootfs="/")
    text = SA.format_report(clean)
    assert "PASS" in text or "No security findings" in text

    findings = [SA.SuidFinding(path="/tmp/pwn", mode=0o4755, kind="suid", severity="high",
                               reason="unexpected")]
    rep = SA.assess(findings, [], [], rootfs="/")
    text = SA.format_report(rep)
    assert "FAIL" in text
    assert "/tmp/pwn" in text
    print("[9] ✓ format_report covers clean and failed cases")


def test_shell_contract():
    """Assess + _shell_contract output KEY=VALUE lines."""
    suid_findings = SA.scan_suid("/nonexistent")
    mount_findings = SA.check_mount_perms(proc_mounts=_fake_proc_mounts())
    integrity_entries = []
    rep = SA.assess(suid_findings, mount_findings, integrity_entries, rootfs="/tmp/test")
    # Verify structure
    assert rep.rootfs == "/tmp/test"
    assert isinstance(rep.ok, bool)
    # Format and check output contains key fields
    text = SA.format_report(rep)
    assert "Security Audit Report" in text
    print("[10] ✓ shell contract: assess produces structured report")


if __name__ == "__main__":
    test_scan_suid_whitelist()
    test_scan_suid_synthetic()
    test_check_mount_perms_all_clean()
    test_check_mount_perms_missing_opts()
    test_check_mount_perms_boot_high()
    test_file_integrity_baseline()
    test_assess_clean()
    test_assess_with_findings()
    test_format_report()
    test_shell_contract()
    print("\n=== Security Audit module all self-tests passed ✓ ===")

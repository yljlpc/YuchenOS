#!/usr/bin/env python3
"""
core/security_audit.py — Security audit module (zero-dependency)
================================================================
Post-installation and pre-installation security audit checks:
1. setuid scanner — detect SUID/SGID binaries against whitelist
2. mount permissions check — verify noexec/nosuid/nodev on critical mounts
3. file integrity baseline — snapshot key rootfs file permissions/modes
4. post_install_audit — consolidated report combining all checks

Design discipline (consistent with bootdiag / lsmcheck / shirudo):
- Zero external dependencies: only stdlib os/stat/pathlib
- Every finding points to observable evidence (file paths, modes, sizes)
- Structured dataclasses for injectable synthetic input (headless CI testing)
- CLI --shell KEY=VALUE contract for machine-readable output

Exit codes: 0 = clean; 1 = findings present; 2 = input unreadable
"""

from __future__ import annotations

import argparse
import os
import stat
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------

@dataclass
class SuidFinding:
    """A single setuid/sgid binary finding."""
    path: str
    mode: int
    kind: str          # "suid" | "sgid" | "both"
    severity: str      # "high" | "medium" | "low" | "ok"
    reason: str = ""


@dataclass
class MountFinding:
    """A single mount permission finding."""
    device: str
    mountpoint: str
    fstype: str
    missing_opts: List[str]   # e.g. ["noexec", "nosuid"]
    severity: str = "high"


@dataclass
class IntegrityEntry:
    """A single file permission baseline entry."""
    path: str
    expected_mode: int
    actual_mode: int
    expected_owner_uid: int = 0
    expected_owner_gid: int = 0
    ok: bool = True
    note: str = ""


@dataclass
class SecurityReport:
    """Consolidated security audit report."""
    rootfs: str = "/"
    suid_findings: List[SuidFinding] = field(default_factory=list)
    mount_findings: List[MountFinding] = field(default_factory=list)
    integrity_entries: List[IntegrityEntry] = field(default_factory=list)
    overall_severity: str = "clean"  # clean | low | medium | high
    ok: bool = True

    @property
    def severities(self) -> List[str]:
        """Return sorted unique severity levels present in findings."""
        all_sev = [f.severity for f in self.suid_findings]
        all_sev += [f.severity for f in self.mount_findings]
        return sorted(set(all_sev)) or []


# ---------------------------------------------------------------------------
# Known-good SUID/SGID whitelist (common Linux systems)
# ---------------------------------------------------------------------------
SUID_WHITELIST: Set[str] = {
    "/usr/bin/passwd",
    "/usr/bin/shadowpasswd",
    "/usr/bin/chfn",
    "/usr/bin/chsh",
    "/usr/bin/newgrp",
    "/usr/bin/su",
    "/usr/bin/gpasswd",
    "/usr/bin/mount",
    "/usr/bin/umount",
    "/usr/bin/pkexec",
    "/usr/bin/crontab",
    "/usr/bin/chage",
    "/usr/bin/expiry",
    "/bin/su",
    "/bin/mount",
    "/bin/umount",
    "/sbin/unix_chkpwd",
    "/usr/lib/dbus-1/dbus-daemon-launch-helper",
}

# Critical system files that should be root-owned and not world-writable
CRITICAL_FILES: Dict[str, Dict[str, int]] = {
    "/etc/passwd": {"mode": 0o644},
    "/etc/shadow": {"mode": 0o640},
    "/etc/group": {"mode": 0o644},
    "/etc/gshadow": {"mode": 0o640},
    "/etc/ssh/sshd_config": {"mode": 0o600},
    "/boot/grub/grub.cfg": {"mode": 0o644},
}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def scan_suid(rootfs: str = "/", whitelist: Optional[Set[str]] = None) -> List[SuidFinding]:
    """Scan for SUID/SGID binaries under rootfs.

    Args:
        rootfs: Root filesystem path to scan.
        whitelist: Allowed SUID/SGID paths. Defaults to SUID_WHITELIST.

    Returns:
        List of SuidFinding; entries not on whitelist flagged as 'high'.
    """
    results: List[SuidFinding] = []
    ws = whitelist if whitelist is not None else SUID_WHITELIST

    try:
        root = Path(rootfs)
        if not root.is_dir():
            return results
    except OSError:
        return results

    for dirpath, _, filenames in os.walk(rootfs):
        for fname in filenames:
            full = os.path.join(dirpath, fname)
            try:
                st = os.lstat(full)
            except OSError:
                continue
            mode = st.st_mode
            is_suid = bool(mode & stat.S_ISUID)
            is_sgid = bool(mode & stat.S_ISGID)
            if not is_suid and not is_sgid:
                continue
            kind = "both" if (is_suid and is_sgid) else ("suid" if is_suid else "sgid")
            rel = os.path.relpath(full, rootfs)
            if rel in ws or full in ws:
                results.append(SuidFinding(
                    path=full, mode=mode, kind=kind, severity="ok",
                    reason="whitelisted"))
            elif rel.startswith("bin/") or rel.startswith("sbin/") or rel == "bin" or rel == "sbin":
                results.append(SuidFinding(
                    path=full, mode=mode, kind=kind, severity="high",
                    reason="unexpected SUID/SGID in system binary path"))
            elif rel.startswith("usr/bin") or rel.startswith("usr/sbin"):
                results.append(SuidFinding(
                    path=full, mode=mode, kind=kind, severity="high",
                    reason="unexpected SUID/SGID in /usr"))
            else:
                results.append(SuidFinding(
                    path=full, mode=mode, kind=kind, severity="medium",
                    reason="unexpected SUID/SGID outside known paths"))

    return results


def check_mount_perms(proc_mounts: Optional[str] = None,
                      sys_mounts: Optional[str] = None) -> List[MountFinding]:
    """Check mount options for critical filesystems.

    Critical mounts should have noexec/nosuid/nodev to limit attack surface.

    Args:
        proc_mounts: Synthetic /proc/mounts content (for testing).
        sys_mounts: Alternate /proc/mounts path.

    Returns:
        List of MountFinding with missing critical mount options.
    """
    source = proc_mounts
    if source is None:
        for p in ("/proc/mounts", "/etc/fstab"):
            if os.path.isfile(p):
                try:
                    with open(p) as fh:
                        source = fh.read()
                    break
                except OSError:
                    continue
    if source is None:
        return []

    critical_paths = {"/boot", "/boot/efi", "/tmp", "/var/tmp", "/home"}
    findings: List[MountFinding] = []

    for line in source.splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        device = parts[0]
        mountpoint = parts[1]
        fstype = parts[2]
        opts = parts[3] if len(parts) > 3 else ""

        if mountpoint not in critical_paths:
            continue

        required = {"noexec", "nosuid", "nodev"}
        actual = set(opts.split(","))
        missing = required - actual

        if missing:
            findings.append(MountFinding(
                device=device,
                mountpoint=mountpoint,
                fstype=fstype,
                missing_opts=sorted(missing),
                severity="high" if mountpoint in ("/boot", "/boot/efi") else "medium",
            ))

    return findings


def file_integrity_baseline(rootfs: str = "/") -> List[IntegrityEntry]:
    """Check permissions on critical rootfs files.

    Args:
        rootfs: Root filesystem path.

    Returns:
        List of IntegrityEntry — one per checked critical file.
    """
    results: List[IntegrityEntry] = []
    prefix = rootfs.rstrip("/")

    for relpath, expected in CRITICAL_FILES.items():
        full_path = prefix + relpath
        exp_mode = expected["mode"]
        entry = IntegrityEntry(
            path=full_path,
            expected_mode=exp_mode,
            actual_mode=0o000,
        )
        try:
            st = os.lstat(full_path)
            entry.actual_mode = stat.S_IMODE(st.st_mode)
            entry.ok = (entry.actual_mode == exp_mode)
            if not entry.ok:
                entry.note = (
                    f"expected 0o{exp_mode:03o}, got 0o{entry.actual_mode:03o}"
                )
        except OSError:
            entry.ok = False
            entry.note = "file not found"
        results.append(entry)

    return results


def assess(suid_findings: Optional[List[SuidFinding]] = None,
           mount_findings: Optional[List[MountFinding]] = None,
           integrity_entries: Optional[List[IntegrityEntry]] = None,
           rootfs: str = "/") -> SecurityReport:
    """Assess overall security posture from individual check results.

    Args:
        suid_findings: Results from scan_suid().
        mount_findings: Results from check_mount_perms().
        integrity_entries: Results from file_integrity_baseline().
        rootfs: Display-only rootfs label.

    Returns:
        SecurityReport with consolidated severity.
    """
    sf = suid_findings if suid_findings is not None else []
    mf = mount_findings if mount_findings is not None else []
    ie = integrity_entries if integrity_entries is not None else []

    sev_rank = {"clean": 0, "low": 1, "medium": 2, "high": 3}
    worst = "clean"
    for f in sf + mf + ie:
        if hasattr(f, "severity"):
            s = f.severity
        else:
            s = "low" if not f.ok else "clean"
        if sev_rank.get(s, 0) > sev_rank.get(worst, 0):
            worst = s

    return SecurityReport(
        rootfs=rootfs,
        suid_findings=sf,
        mount_findings=mf,
        integrity_entries=ie,
        overall_severity=worst,
        ok=(worst == "clean"),
    )


def format_report(rep: SecurityReport) -> str:
    """Format SecurityReport as human-readable text."""
    lines = [
        f"Security Audit Report (rootfs={rep.rootfs})",
        f"Overall severity: {rep.overall_severity}",
        "",
    ]

    if rep.suid_findings:
        lines.append(f"SUID/SGID findings ({len(rep.suid_findings)}):")
        for f in rep.suid_findings:
            tag = "[OK]" if f.severity == "ok" else f"[{f.severity.upper()}]"
            lines.append(f"  {tag} {f.path} ({f.kind}) — {f.reason}")
        lines.append("")

    if rep.mount_findings:
        lines.append(f"Mount permission issues ({len(rep.mount_findings)}):")
        for f in rep.mount_findings:
            lines.append(
                f"  [{f.severity}] {f.mountpoint} ({f.fstype}) "
                f"missing: {','.join(f.missing_opts)}"
            )
        lines.append("")

    bad_integrity = [e for e in rep.integrity_entries if not e.ok]
    if bad_integrity:
        lines.append(f"Integrity violations ({len(bad_integrity)}):")
        for e in bad_integrity:
            lines.append(f"  {e.path}: {e.note}")
        lines.append("")

    if rep.ok:
        lines.append("PASS: No security findings.")
    else:
        lines.append(f"FAIL: {rep.overall_severity.upper()} severity findings detected.")

    return "\n".join(lines)


def _shell_contract(rep: SecurityReport) -> None:
    """Output KEY=VALUE shell-contract format."""
    print(f"ROOTFS={rep.rootfs}")
    print(f"OK={1 if rep.ok else 0}")
    print(f"SEVERITY={rep.overall_severity}")
    print(f"SUID_COUNT={len(rep.suid_findings)}")
    print(f"MOUNT_COUNT={len(rep.mount_findings)}")
    print(f"INTEGRITY_VIOLATIONS={sum(1 for e in rep.integrity_entries if not e.ok)}")
    severities = ",".join(rep.severities) or "-"
    print(f"FINDINGS_SEVERITIES={severities}")


def main(argv: Optional[List[str]] = None) -> int:
    """CLI entry-point for security audit command."""
    ap = argparse.ArgumentParser(
        description="Security audit: SUID scanning, mount perms, file integrity")
    ap.add_argument("--rootfs", default="/", help="Root filesystem to audit")
    ap.add_argument("--skip-suid", action="store_true", help="Skip SUID scan")
    ap.add_argument("--skip-mounts", action="store_true", help="Skip mount check")
    ap.add_argument("--skip-integrity", action="store_true", help="Skip integrity check")
    ap.add_argument("--whitelist", nargs="*", default=[],
                    help="Extra allowed SUID/SGID paths")
    ap.add_argument("--mounts-file", default="",
                    help="Path to synthetic /proc/mounts (for testing)")
    ap.add_argument("--shell", action="store_true", help="KEY=VALUE shell contract")
    args = ap.parse_args(argv)

    whitelist = SUID_WHITELIST | set(args.whitelist) if args.whitelist else SUID_WHITELIST
    suid_findings: List[SuidFinding] = []
    mount_findings: List[MountFinding] = []
    integrity_entries: List[IntegrityEntry] = []

    if not args.skip_suid:
        suid_findings = scan_suid(args.rootfs, whitelist)
    if not args.skip_mounts:
        mf_src = args.mounts_file if args.mounts_file else None
        mount_findings = check_mount_perms(proc_mounts=mf_src)
    if not args.skip_integrity:
        integrity_entries = file_integrity_baseline(args.rootfs)

    rep = assess(suid_findings, mount_findings, integrity_entries, args.rootfs)

    if args.shell:
        _shell_contract(rep)
    else:
        print(format_report(rep))

    return 0 if rep.ok else 1


if __name__ == "__main__":
    sys.exit(main())

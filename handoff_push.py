#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""handoff_push.py - one-shot push for a TEMPORARY cross-device pickup. (v7.2.0+)

Why this exists
---------------
The default cadence is a scheduled weekly backup (e.g. Friday 18:00). When you
must hand off to the other PC BEFORE that job runs (you need to continue at home
tonight), run this once. It performs two SAFE steps, in order:

  1) sync_identity.py push
     Local workspace memory + HANDOFF -> transit dir. force=push is WRITE-ONLY
     toward the transit dir; it never writes back into local workspaces.
  2) a weekly backup script, in APPLY mode
     Transit dir + changed files -> WPS cloud, WRITE-ONLY, never reads back.

Machine-specific paths are NEVER hardcoded here. The weekly backup script is
supplied with --backup-script (+ --backup-args), via env WORKBUDDY_WEEKLY_BACKUP,
or discovered as weekly_wps_backup.py next to this file / in the sync dir.

All console output is ASCII-only on purpose (Windows codepage safe). Chinese
walkthrough lives in SKILL.md, not in the shipped script.

Usage
-----
    python handoff_push.py --dry-run
    python handoff_push.py
    python handoff_push.py --backup-script "D:\\path\\weekly_wps_backup.py" --backup-args --apply
    python handoff_push.py --no-backup        # transit only; other PC still CANNOT see it
"""
import os
import shlex
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_SYNC = Path(r"C:\WorkBuddy\_sync")  # documented junction convention, not a user path
ENV_BACKUP = "WORKBUDDY_WEEKLY_BACKUP"


def say(s=""):
    print(s, flush=True)


def banner(title):
    say("=" * 62)
    say("  " + title)
    say("=" * 62)


def resolve_sync_script(explicit):
    if explicit:
        p = Path(explicit)
        return p if p.is_file() else None
    # Prefer the LIVE sync dir: it holds the copy actually run by the weekly
    # automation (and any local fixes). Fall back to the bundled copy.
    for base in (DEFAULT_SYNC, HERE):
        p = base / "sync_identity.py"
        if p.is_file():
            return p
    return None


def resolve_backup(explicit, backup_args):
    """Return (cmd_list, description) on success, or (None, reason) on failure."""
    if explicit:
        p = Path(explicit)
        if not p.is_file():
            return None, "backup script not found: " + str(p)
        return [sys.executable, "-S", str(p)] + backup_args, str(p) + " (args: " + " ".join(backup_args) + ")"

    env = os.environ.get(ENV_BACKUP, "").strip()
    if env:
        parts = shlex.split(env, posix=False)
        if not parts or not Path(parts[0]).is_file():
            return None, "env " + ENV_BACKUP + " points to a missing script"
        return [sys.executable, "-S"] + parts, env

    for base in (DEFAULT_SYNC, HERE):
        p = base / "weekly_wps_backup.py"
        if p.is_file():
            return [sys.executable, "-S", str(p), "--apply"], str(p) + " (auto-discovered, --apply)"

    generic = HERE / "weekly_backup.py"
    if generic.is_file():
        return None, ("found generic weekly_backup.py but it requires --src/--dst; "
                      "pass --backup-script with your machine's backup command")
    return None, ("no backup script found; pass --backup-script or set " + ENV_BACKUP)


def run(cmd, cwd=None):
    say("[>] " + " ".join(str(x) for x in cmd))
    try:
        return subprocess.call([str(x) for x in cmd], cwd=cwd)
    except OSError as exc:
        say("[x] could not run: " + str(exc))
        return 1


def main(argv):
    args = argv[1:]
    dry = "--dry-run" in args
    no_backup = "--no-backup" in args
    sync_script = None
    backup_script = None
    backup_args = []

    i = 0
    while i < len(args):
        a = args[i]
        if a in ("--dry-run", "--no-backup"):
            i += 1
            continue
        if a in ("--sync-script", "--backup-script") and i + 1 < len(args):
            if a == "--sync-script":
                sync_script = args[i + 1]
            else:
                backup_script = args[i + 1]
            i += 2
            continue
        if a == "--backup-args" and i + 1 < len(args):
            backup_args = shlex.split(args[i + 1], posix=False)
            i += 2
            continue
        say("[x] unknown or incomplete option: " + a)
        return 2

    banner("HANDOFF PUSH - temporary cross-device pickup")
    say("machine : " + (os.environ.get("COMPUTERNAME") or os.environ.get("HOSTNAME") or "?"))
    say("mode    : " + ("DRY RUN (nothing will be written)" if dry else "LIVE"))

    si = resolve_sync_script(sync_script)
    if not si:
        say("[x] sync_identity.py not found; pass --sync-script PATH")
        return 2
    say("identity: " + str(si))

    if dry:
        say("[dry-run] step 1: " + " ".join([sys.executable, "-S", str(si), "push"]))
        bcmd, why = resolve_backup(backup_script, backup_args)
        if no_backup:
            say("[dry-run] step 2: SKIPPED (--no-backup) - other PC will NOT see this")
        elif bcmd:
            say("[dry-run] step 2: " + " ".join(str(x) for x in bcmd))
        else:
            say("[dry-run] step 2: UNAVAILABLE - " + why)
        say("[dry-run] done. Re-run without --dry-run to execute.")
        return 0

    failed = []
    say("")
    say("[1/2] pushing local memory to transit dir (write-only, no workspace changed)")
    rc = run([sys.executable, "-S", str(si), "push"], cwd=str(si.parent))
    if rc != 0:
        failed.append("identity push")

    say("")
    if no_backup:
        say("[2/2] SKIPPED (--no-backup). Transit updated, WPS cloud NOT updated.")
        say("      The other PC will NOT see your work until a weekly backup runs.")
    else:
        bcmd, why = resolve_backup(backup_script, backup_args)
        if not bcmd:
            say("[2/2] FAILED - " + why)
            failed.append("cloud backup not configured")
        else:
            say("[2/2] advancing transit + changed files into WPS cloud")
            rc = run(bcmd, cwd=str(HERE))
            if rc != 0:
                failed.append("cloud backup")

    banner("RESULT")
    if failed:
        say("[!] finished with problems: " + ", ".join(failed))
        say("    Nothing was deleted. Fix the above and run again.")
        return 1
    say("[+] push complete. On the OTHER PC:")
    say("    1. let WPS cloud finish syncing (open client, wait)")
    say("    2. python sync_cli.py pull")
    say("    Then read HANDOFF.md first.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except KeyboardInterrupt:
        say("\n[=] interrupted")
        sys.exit(130)

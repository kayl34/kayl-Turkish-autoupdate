"""Which backups are certainly unchanged since this tool made them.

A backup's own record cannot prove that: whoever could write to the folder could change files and record together. So the
record's SHA-256 is also kept outside the backup, next to Hermes itself, in a folder that only this user, SYSTEM and the
Administrators can open. The record names the SHA-256 of every file. A backup without an entry is never restored; that
includes all backups of versions before 1.2.1, some of which lay in folders that other accounts could write to.
"""
import os
from pathlib import Path

from .common import KtaError, load_json, private_dir, sha256, strangers, write_json


def _file(ctx):
    return ctx.home / "kayl-turkish" / "trusted-backups.json"


def _name(backup):
    return os.path.normcase(os.path.abspath(backup))


def close(ctx):
    """Close this tool's folders to other accounts, or stop. A list that lay in an open folder proves nothing and is dropped."""
    file = _file(ctx)
    was_open = file.parent.exists() and strangers(file.parent)
    private_dir(file.parent)
    if file.exists() and (was_open or strangers(file)):
        file.unlink()
    private_dir(ctx.state_dir)


def _entries(ctx):
    file = _file(ctx)
    if not file.exists() or strangers(file.parent) or strangers(file):
        return {}
    try:
        found = load_json(file)
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def add(ctx, backup):
    close(ctx)
    write_json(_file(ctx), {**{b: h for b, h in _entries(ctx).items() if Path(b).exists()}, _name(backup): sha256(backup / "backup.json")})
    if not proves(ctx, backup):
        raise KtaError("Yedeğin kaydı güvenli biçimde saklanamadı. Hiçbir şey değiştirilmedi.")


def proves(ctx, backup):
    record = Path(backup) / "backup.json"
    return record.is_file() and _entries(ctx).get(_name(backup)) == sha256(record)

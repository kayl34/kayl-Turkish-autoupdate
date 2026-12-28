"""What the user owns in a Hermes home (plugins, skills, scheduled jobs) and whether an update changed any of it."""
import hashlib
import json
import os
import re
from pathlib import Path

from .common import git, is_link, load_json, sha256

# Files that plugins and skills write while they work, or that tools produce again: a change is expected, no alarm.
VOLATILE_DIRS = {"__pycache__", "node_modules", ".git", ".venv", "venv", "cache", ".cache", "logs", "tmp", ".pytest_cache"}
VOLATILE = re.compile(r"\.(?:pyc|pyo|log(?:\.\d+)?|tmp|lock|pid|sock)$|(?:-wal|-shm|-journal)$|^(?:\.DS_Store|Thumbs\.db|desktop\.ini)$", re.I)
# Data they collect: must still be there afterwards, may have another content.
DATA_DIRS = {"data", "state"}
DATA = re.compile(r"\.(?:db|sqlite3?)$", re.I)
PRESENT = "var"


def files(root):
    """{relative path: sha256, or `var` for collected data, or the target of a link} of everything below `root`."""
    found = {}
    if is_link(root):  # a plugin kept elsewhere: its files count too
        found["."] = "bağlantı: " + os.readlink(root)
    for folder, dirs, names in os.walk(root):
        rel = Path(folder).relative_to(root)
        for d in list(dirs):
            if d in VOLATILE_DIRS:
                dirs.remove(d)
            elif is_link(Path(folder, d)):
                dirs.remove(d)
                found[(rel / d).as_posix()] = "bağlantı: " + os.readlink(Path(folder, d))
        for n in names:
            if VOLATILE.search(n):
                continue
            p = Path(folder, n)
            data = DATA.search(n) or DATA_DIRS & set(rel.parts)
            found[(rel / n).as_posix()] = PRESENT if data else "bağlantı: " + os.readlink(p) if is_link(p) else sha256(p)
    return found


def official_plugins(plugins):
    """{plugin: revision} of the ones Hermes installs and renews itself from its own catalog."""
    try:
        known = load_json(plugins / ".install-metadata.json")
        return {n: str(d.get("revision")) for n, d in known.items() if (d.get("catalog") or {}).get("tier") == "official"}
    except (OSError, ValueError, AttributeError):
        return {}


def untouched_skill(folder, origins):
    """Is this shipped skill still as Hermes installed it? Same md5 as Hermes' own record (.bundled_manifest)."""
    h = hashlib.md5(usedforsecurity=False)
    for p in sorted(folder.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc":
            h.update(str(p.relative_to(folder)).encode())
            h.update(p.read_bytes())
    return h.hexdigest() in origins


def own_skills(skills, shipped):
    """{skill: folder}: the user's own skills, and shipped ones the user has changed."""
    record = skills / ".bundled_manifest"
    origins = {ln.rpartition(":")[2].strip() for ln in record.read_text(encoding="utf-8-sig").splitlines()} if record.exists() else None
    own = {}
    for p in skills.rglob("SKILL.md"):
        name = p.parent.relative_to(skills).as_posix()
        if name.startswith("."):
            continue  # Hermes' own store (.hub, .archive...)
        if name not in shipped or origins is not None and not untouched_skill(p.parent, origins):
            own[name] = p.parent
    return own


def jobs(path):
    data = load_json(path)
    data = data.get("jobs", []) if isinstance(data, dict) else data
    data = list(data.values()) if isinstance(data, dict) else data
    return {str(j.get("id")): json.dumps([j.get("schedule"), j.get("enabled")], sort_keys=True) for j in data}


def inventory(ctx):
    """{kind: {name: ...}} for this Hermes home and every profile in it."""
    # Hermes may renew, rename or drop skills it ships itself; the user's own ones must stay as they are.
    shipped = set()
    if (ctx.checkout / ".git").exists():
        listed = git(ctx.checkout, "ls-tree", "-r", "-z", "--name-only", "HEAD", "skills", "optional-skills", check=False)[1]
        shipped = {f.split("/", 1)[1].rsplit("/", 1)[0] for f in listed.split("\0") if f.endswith("/SKILL.md")}
    inv = {}
    for base in [ctx.home, *sorted((ctx.home / "profiles").glob("*/"))]:
        name = "" if base == ctx.home else base.name + ":"
        plugins, skills = base / "plugins", base / "skills"
        inv[name + "eklenti"] = {p.name: files(p) for p in plugins.glob("*/") if p.name not in VOLATILE_DIRS} if plugins.exists() else {}
        inv[name + "resmî eklenti sürümü"] = official_plugins(plugins)
        inv[name + "beceri"] = {n: files(p) for n, p in own_skills(skills, shipped).items()} if skills.exists() else {}
        if (base / "cron/jobs.json").exists():
            inv[name + "zamanlanmış görev"] = jobs(base / "cron/jobs.json")
    return inv


def lost(before, after):
    """What is gone or different, in words. New things are fine."""
    problems = []
    for kind, items in before.items():
        if kind.endswith("resmî eklenti sürümü"):
            continue
        now = after.get(kind, {})
        revision = kind.removesuffix("eklenti") + "resmî eklenti sürümü"
        for name, old in items.items():
            if name not in now:
                problems.append(f"{kind} kayboldu: {name}")
            elif not isinstance(old, dict):
                if old != now[name]:
                    problems.append(f"{kind} değişti: {name}")
            elif kind.endswith("eklenti") and name in before.get(revision, {}) \
                    and before[revision][name] != after.get(revision, {}).get(name, before[revision][name]):
                continue  # Hermes renewed its own catalog plugin and says so
            else:
                problems += [f"{kind} {name}: {f} " + ("değişti" if f in now[name] else "silindi")
                             for f, h in old.items() if now[name].get(f) != h]
    return problems

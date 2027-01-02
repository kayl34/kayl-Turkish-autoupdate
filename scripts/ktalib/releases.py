"""Official release monitoring and Desktop-change detection."""
import json
import re
import time
import urllib.request

from .common import STABLE, KtaError, git, load_json, private_dir, version_key

# Only these paths can change what Hermes Desktop shows or how it is built.
DESKTOP_PATHS = ["apps/desktop", "apps/shared", "locales/_keys.desktop.json", "package.json", "pnpm-lock.yaml",
                 "pnpm-workspace.yaml", "agent/i18n.py", "agent/i18n_layers.py"]
NOT_SHIPPED = re.compile(r"\.test\.[a-z]+$|/e2e/|/__tests__/|\.md$")


def fetch_releases(source):
    if not source.startswith("https://"):
        return load_json(source)  # a saved copy: offline use and tests
    req = urllib.request.Request(source, headers={"Accept": "application/vnd.github+json",
                                                  "User-Agent": "kayl-turkish-autoupdate"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except (OSError, ValueError) as e:
        raise KtaError(f"GitHub sürümleri okunamadı: {e}") from None


_seen = {}  # (list, tag): (commit, time) - one preparation asks for the same release several times


def published_commit(ctx, tag):
    """The exact commit GitHub names for a published stable release (a saved release list has it as "commit", or None)."""
    source = ctx.cfg["releases"]
    if source.startswith("https://"):
        commit, at = _seen.get((source, tag), (None, 0))
        if commit and time.monotonic() - at < 600:
            return commit
        base = source.split("/releases", 1)[0]
        release, commit = fetch_releases(f"{base}/releases/tags/{tag}"), fetch_releases(f"{base}/commits/{tag}").get("sha")
    else:
        release = next((r for r in fetch_releases(source) if r["tag_name"] == tag), {})
        commit = release.get("commit")
    if release.get("tag_name") != tag or release.get("prerelease") or release.get("draft") or not STABLE.match(tag):
        raise KtaError(f"{tag} yayımlanmış kararlı bir sürüm değil.")
    if source.startswith("https://") and commit:
        _seen[source, tag] = commit, time.monotonic()
    return commit


def official(ctx, tag, *commits):
    """The release's commit, after proof that GitHub and every given commit (cached tag, package manifest, checkout) agree.
    Nothing of a release's source may run before this."""
    published = published_commit(ctx, tag)
    if not re.fullmatch(r"[0-9a-f]{40}", str(published)):
        raise KtaError(f"{tag} sürümünün resmî commit'i doğrulanamadı. Kaynak kodu çalıştırılmadı.")
    for c in commits:
        if c != published:
            raise KtaError(f"{tag} kaynağı resmî sürümle eşleşmiyor ({str(c)[:12]} ≠ {published[:12]}). İşlem durduruldu; kaynak kodu "
                           "çalıştırılmadı ve hiçbir şey kurulmadı.")
    return published


def latest_stable(releases):
    """Newest published stable release. Prereleases, drafts and canary/beta/rc tags never qualify."""
    good = [r for r in releases if not r.get("prerelease") and not r.get("draft") and STABLE.match(r["tag_name"])]
    if not good:
        raise KtaError("Yayımlanmış kararlı sürüm bulunamadı.")
    return max(good, key=lambda r: version_key(r["tag_name"]))


def newest_plugin(ctx):
    """The newest published version of this plugin ("" when its list is switched off in the settings)."""
    source = ctx.cfg["plugin_releases"]
    return latest_stable(fetch_releases(source))["tag_name"] if source else ""


def ensure_repo(ctx, tags):
    """A private, blob-less cache clone with the requested tags ({tag: commit in its package, or None}); the user's checkout
    is never touched. Returns only if every tag is the official release's commit."""
    repo = ctx.state_dir / "cache" / "repo"
    if not (repo / ".git").exists():
        private_dir(repo)
        git(repo, "init", "-q")
        for k, v in {"core.autocrlf": "false", "core.longpaths": "true", "remote.origin.url": ctx.cfg["repository"],
                     "remote.origin.promisor": "true", "remote.origin.partialclonefilter": "blob:none",
                     "user.name": "kta", "user.email": "kta@localhost", "gc.auto": "0"}.items():
            git(repo, "config", k, v)
    for tag, expected in tags.items():
        version_key(tag)
        if git(repo, "rev-parse", "-q", "--verify", f"refs/tags/{tag}^{{commit}}", check=False)[0]:
            git(repo, "fetch", "-q", "--depth", "1", "--no-tags", "--filter=blob:none", "origin",
                f"refs/tags/{tag}:refs/tags/{tag}")
        official(ctx, tag, commit_of(repo, tag), *([expected] if expected else []))
    return repo


def commit_of(repo, tag):
    return git(repo, "rev-parse", f"refs/tags/{tag}^{{commit}}")[1].strip()


def classify(repo, old, new):
    """Split the changed files between two tags into Desktop-relevant and other (CLI/Gateway/tests/docs)."""
    everything = git(repo, "diff", "--no-renames", "--name-only", old, new)[1].splitlines()
    desktop = git(repo, "diff", "--no-renames", "--name-only", old, new, "--", *DESKTOP_PATHS)[1].splitlines()
    desktop = [f for f in desktop if not NOT_SHIPPED.search(f)]
    return {"desktop": desktop, "other": len(everything) - len(desktop)}

"""Safe installation: plan -> explicit approval -> backup -> install -> verify -> automatic rollback.

Modes
  pack      only <HermesHome>/locales/tr.desktop.yaml (ready-made Desktop, or a remote/VPS backend)
  desktop   pack + source patches + Desktop build in the user's Hermes checkout
  update    first moves Hermes to exactly the approved release (never "the newest"), then everything `desktop` does

If another guard owns Hermes core updates (for example Kayl UpdateGuard), mode `update` is refused and only the
package is handed over (`export`): there is never a second update mechanism.
"""
import hashlib
import os
import re
import shutil
import sqlite3
import tempfile
import time
from pathlib import Path

from . import approval, ledger
from .builder import hermes_loader, now, packages, prepare_electron, read_pack, verify_files
from .common import (STABLE, KtaError, git, inside, is_link, load_json, move, private_dir, remove_tree, run, sha256, version_key,
                     write_json, write_text, strangers)
from .ownfiles import inventory, lost
from .releases import fetch_releases, latest_stable, official, published_commit

RELEASE = "apps/desktop/release/win-unpacked"
RETRY_WAIT = 15
MODES = ("pack", "desktop", "update")
SPARE = 1 << 30  # bytes that must stay free beyond the estimate
KINDS = {"pack": "yalnızca Türkçe dil paketi", "desktop": "Türkçe paket ve Desktop derlemesi", "update": "Hermes güncellemesi ve Türkçe paket"}


# ── reading the current installation ──────────────────────────────────────────

def installed_version(ctx):
    if (ctx.checkout / ".git").exists():
        tags = [t for t in git(ctx.checkout, "tag", "--points-at", "HEAD")[1].split() if STABLE.match(t)]
        if tags:
            return max(tags, key=version_key)
    m = re.search(r"\b(v\d+\.\d+\.\d+)\b", run([hermes_exe(ctx), "--version"], env=ctx.hermes_env(), check=False, timeout=90)[1])
    if not m:
        raise KtaError("Kurulu Hermes sürümü okunamadı.")
    return m[1]


def hermes_exe(ctx):
    return next((p for p in (ctx.home / "bin/hermes.exe", ctx.home / "bin/hermes") if p.exists()), "hermes")


def pack_fits(ctx, current):
    """Is an unchanged Turkish pack made for the installed Hermes version in place? The file itself is compared, not a note
    about what was installed once."""
    if not ctx.locale_file.exists():
        return False
    known, compatible, installed = packages(ctx), ctx.state.get("compatible", {}), sha256(ctx.locale_file)
    texts = None
    for t in known:
        if t != current and current not in compatible.get(t, []):
            continue
        source = known[t] / "pack/tr.desktop.yaml"
        wanted = load_json(known[t] / "manifest.json")["files"]["pack/tr.desktop.yaml"]
        if sha256(source) != wanted:
            continue  # the package is damaged: it proves nothing
        if installed == wanted:
            return True
        try:
            texts = texts or read_pack(ctx.locale_file)
        except KtaError:
            return False
        if texts == read_pack(source):  # other line ends or comments
            return True
    return False


def pack_changes(ctx, pkg):
    """How many installed texts an installation of `pkg` would replace although the package they came from has them otherwise."""
    if not ctx.locale_file.exists():
        return 0
    try:
        here = read_pack(ctx.locale_file)
    except KtaError:
        return -1
    texts = {t: read_pack(p / "pack/tr.desktop.yaml") for t, p in packages(ctx).items()}
    new, recorded = read_pack(pkg / "pack/tr.desktop.yaml"), (ctx.state.get("installed") or {}).get("tag")
    ref = texts.get(recorded) or min(texts.values(), key=lambda t: sum(t.get(k) != v for k, v in here.items()))
    return sum(ref.get(k) != v and new.get(k) != v for k, v in here.items())


def core_owner(ctx):
    owner = ctx.cfg.get("core_update_owner", "auto")
    if owner != "auto":
        return owner
    return "updateguard" if any(ctx.home.glob("*/bin/updateguard.sh")) else "hermes"


def package_applied(ctx, pkg):
    """Which of the package's patches are in the checkout now."""
    return [p for p in sorted((pkg / "patches").glob("*.patch"))
            if git(ctx.checkout, "apply", "--check", "--reverse", p, check=False)[0] == 0]


def foreign_changes(ctx, known):
    """Local source changes that are not one of our patches. Uses a throwaway index and object store."""
    tmp = ctx.state_dir / "work" / "foreign"
    remove_tree(tmp)
    (tmp / "objects").mkdir(parents=True)
    objects = git(ctx.checkout, "rev-parse", "--path-format=absolute", "--git-path", "objects")[1].strip()
    env = {"GIT_INDEX_FILE": str(tmp / "index"), "GIT_OBJECT_DIRECTORY": str(tmp / "objects"),
           "GIT_ALTERNATE_OBJECT_DIRECTORIES": objects}
    # Start from Hermes' own index: it knows which files are unchanged, so not all of them have to be read again.
    index = Path(git(ctx.checkout, "rev-parse", "--path-format=absolute", "--git-path", "index")[1].strip())
    if index.exists():
        shutil.copy2(index, tmp / "index")
    git(ctx.checkout, "read-tree", "--reset", "HEAD", env=env)
    for p in known:
        git(ctx.checkout, "apply", "--cached", "--whitespace=nowarn", p, env=env)
    files = names(ctx.checkout, "diff", "--name-only", env=env) + names(ctx.checkout, "ls-files", "--others", "--exclude-standard", env=env)
    remove_tree(tmp)
    return sorted(set(files))


def names(repo, command, *options, env=None):
    """File names from Git as they are (without -z Git writes Turkish letters as \\303\\274). Warnings go before the first name."""
    out = git(repo, command, "-z", *options, env=env)[1]
    return [re.sub(r"(?s)^(?:warning:[^\n]*\n)+", "", f) for f in out.split("\0") if f]


def desktop_running(ctx):
    exe = ctx.checkout / RELEASE / "Hermes.exe"
    if not exe.exists():
        return False
    try:
        with open(exe, "r+b"):  # Windows refuses to open a running program for writing
            return False
    except PermissionError:
        return True


def hermes_running(ctx):
    """Process ids of any Hermes (gateway, terminal, backend) running from this Hermes home."""
    if os.name == "nt":
        cmd = ["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath } | "
               "ForEach-Object { \"$($_.ProcessId) $($_.ExecutablePath)\" }"]
    else:
        cmd = ["ps", "-eo", "pid=,args="]
    code, out = run(cmd, check=False, timeout=60)
    if code:
        raise KtaError("Çalışan programlar okunamadı; Hermes'in kapalı olduğu doğrulanamadı.")
    home = os.path.normcase(str(ctx.home.resolve())) + os.sep
    found = []
    for line in out.splitlines():
        pid, _, path = line.strip().partition(" ")
        path = os.path.normcase(path)
        if path.startswith(home) and re.search(r"[\\/](python|hermes)[\w.]*(\s|$)", path) and int(pid) != os.getpid():
            found.append(int(pid))
    return found


def redirected(folder):
    """True inside a packaged Windows app: Windows then redirects new folders in AppData, and package installs in the
    real Hermes folder fail there with "os error 32"."""
    if os.name != "nt":
        return False
    probe = tempfile.mkdtemp(prefix="kta-probe-", dir=folder)
    try:
        real = os.path.normcase(os.path.realpath(probe))
    finally:
        os.rmdir(probe)
    return "\\packages\\" in real and "\\localcache\\" in real


# ── plan and approval ─────────────────────────────────────────────────────────

def some(tests, what):
    """All are counted; the names of the first two keep the approval box readable. The whole list is in full-test.json."""
    more = f"; ve {len(tests) - 2} tane daha (full-test.json)" if len(tests) > 2 else ""
    return f"{len(tests)} {what}: " + "; ".join(tests[:2]) + more


def plan(ctx, tag, mode, will_close=False):
    """What an installation would do, what prevents it, and a one-time approval code for exactly this. `will_close`: the
    caller closes Hermes before it installs, so a running Hermes is not an obstacle yet (`install` checks again)."""
    p = examine(ctx, tag, mode, will_close)
    return {**p, "approval_code": None if p["blocked"] else approval.offer(ctx, "install", p["facts"])}


def examine(ctx, tag, mode, will_close=False):
    if mode not in MODES:
        raise KtaError(f"Bilinmeyen kurulum türü: {mode}")
    pkg = packages(ctx).get(tag)
    if not pkg:
        raise KtaError(f"{tag} için hazır paket yok; önce 'prepare' çalıştırın.")
    verify_files(pkg)
    current = installed_version(ctx)
    compatible = [tag, *ctx.state.get("compatible", {}).get(tag, [])]
    stop, notes, info = [], [], []
    commit = load_json(pkg / "manifest.json")["hermes"]["commit"]
    if ctx.state.get("pending"):
        stop.append(f"Önceki bir kurulum yarım kaldı. Önce geri dönün (yedek: {ctx.state['pending']['backup']}).")
    if mode != "pack" and published_commit(ctx, tag) != commit:
        stop.append(f"GitHub'daki {tag} commit'i paketin hazırlandığı commit değil.")
    if mode == "update":
        owner = core_owner(ctx)
        if owner != "hermes":
            stop.append(f"Hermes çekirdek güncellemeleri '{owner}' tarafından yönetiliyor. Çekirdeği onunla güncelleyin, "
                        "paketi 'export' ile ona verin.")
        if version_key(current) > version_key(tag):
            stop.append(f"Kurulu sürüm ({current}) paketten yeni.")
        info.append(f"Yalnızca {tag} kurulur (commit {commit[:12]}).")
        newest = latest_stable(fetch_releases(ctx.cfg["releases"]))
        if version_key(newest["tag_name"]) > version_key(tag):  # remembered, never installed by this approval
            info.append(f"Daha yeni bir sürüm var: {newest['tag_name']}. Kurulmaz; sonraki güncelleme adayı olarak kaydedildi.")
            ctx.save_state(next_candidate={"tag": newest["tag_name"], "published": newest.get("published_at"), "seen": now()})
        if not will_close and hermes_running(ctx):
            stop.append("Hermes arka planda çalışıyor (gateway veya terminal). Önce kapatın.")
        if redirected(ctx.home.parent):
            stop.append("Bu komut, Windows'un AppData dosyalarını yönlendirdiği bir uygulamanın içinde çalışıyor (örneğin "
                        "Claude masaüstü). Kurulum orada tamamlanamaz; komutu normal bir PowerShell penceresinde çalıştırın.")
    elif current not in compatible:
        stop.append(f"Kurulu Hermes {current}; bu paket {', '.join(compatible)} için.")
    if mode != "pack":
        if not (ctx.checkout / ".git").exists():
            stop.append(f"Kaynak kurulum bulunamadı: {ctx.checkout}. 'pack' türünü kullanın.")
        else:
            applied = known_patches(ctx, tag)
            foreign = sorted(set(foreign_changes(ctx, applied)) - set(leftovers(ctx)))
            if foreign:
                notes.append("Türkçe yamalara ait olmayan yerel kaynak değişiklikleri (yedeklenir; 'update' bunları git "
                             "stash'e kaldırır, geri uygulamaz): " + ", ".join(foreign[:12]))
        test = ctx.work(tag) / "full-test.json"
        t = load_json(test) if test.exists() else {}
        if t.get("package") != sha256(pkg / "manifest.json") or \
                any(t.get(k) != "ok" for k in ("typecheck", "tests", "build")):
            stop.append("Bu paket yalıtılmış ortamda henüz başarıyla derlenmedi; önce 'test --full' çalıştırın.")
        if t.get("flaky"):
            notes.append(some(t["flaky"], "sınama ilk koşuda başarısız oldu, tek başına art arda üç kez geçti"))
        if t.get("upstream_failures"):
            notes.append(some(t["upstream_failures"], "sınama Hermes'in değiştirilmemiş sürümünde de başarısız"))
        left_out = load_json(pkg / "manifest.json").get("left_out")
        if left_out:
            notes.append(f"Hermes {len(left_out)} dosyasını çok değiştirdiği için bu dosyalardaki bazı sabit metinler İngilizce kalır: "
                         + ", ".join(f.rsplit("/", 1)[-1] for f in left_out))
        if not will_close and desktop_running(ctx):
            stop.append("Hermes Desktop açık; kurulumdan önce kapatın.")
    own = pack_changes(ctx, pkg)
    if own:
        notes.append("Kurulu Türkçe dosya bozuk veya başka biçimde; paketin dosyasıyla değiştirilir (yedeklenir)." if own < 0 else
                     f"Kurulu dil dosyasında elle değiştirilmiş {own} metin var; paketin metinleriyle değiştirilir (yedeklenir).")
    # The approval belongs to all of this. Any change needs a new one.
    facts = {"package": sha256(pkg / "manifest.json"), "tag": tag, "mode": mode, "commit": commit, "installed": current,
             "notes": sorted(notes), "home": str(ctx.home), "checkout": str(ctx.checkout), "settings": ctx.cfg}
    return {"tag": tag, "mode": mode, "installed": current, "package": str(pkg), "blocked": stop, "notes": notes, "info": info,
            "commit": commit, "facts": facts}


def authorize(ctx, p, code):
    """The user's answer to exactly the plan `p`."""
    change = f"{p['installed']} → {p['tag']}" if p["mode"] == "update" else p["tag"]
    notes = "".join(f"\n\nDikkat: {n[:400]}" for n in p["notes"])
    return approval.authorize(ctx, "install", p["facts"], f"Bu bilgisayardaki Hermes için kurulum isteniyor.\n\n{change}\n"
                              f"Tür: {KINDS[p['mode']]}\nCommit: {p['commit'][:12]}{notes}\n\nÖnce yedek alınır. Kurulsun mu?", code)


def still_approved(ctx, consent, tag, mode):
    """Right before Hermes is closed: the plan is exactly the approved one and could be carried out now."""
    p = examine(ctx, tag, mode, will_close=True)
    if p["blocked"]:
        raise KtaError("Kurulum yapılamaz:\n- " + "\n- ".join(p["blocked"]))
    consent.fits("install", p["facts"])
    check_room(ctx, mode)


def patch_sets(ctx):
    """Every package, and the patches installed earlier: a later plugin version may bring a corrected package for the same Hermes."""
    return [p for _, p in sorted(packages(ctx).items(), key=lambda x: version_key(x[0]))] + sorted((ctx.state_dir / "applied").glob("*/"))


def remember_patches(ctx, pkg):
    dest = private_dir(ctx.state_dir / "applied") / sha256(pkg / "manifest.json")[:16]
    if not dest.exists():
        tmp = dest.with_suffix(".tmp")
        remove_tree(tmp)
        shutil.copytree(pkg / "patches", tmp / "patches")
        tmp.rename(dest)


def known_patches(ctx, tag):
    """The patch set (of any package) that is applied in the checkout now: the best match wins."""
    sets = [package_applied(ctx, p) for p in patch_sets(ctx)]
    return max(sets, key=len, default=[])


def sources_english(ctx, tag):
    """There is a package for this Hermes whose source patches are not (all) in the checkout."""
    pkg = packages(ctx).get(tag)
    return bool(pkg) and len(package_applied(ctx, pkg)) < len(list((pkg / "patches").glob("*.patch")))


def leftovers(ctx):
    """Files only our patches create that Hermes' own updater left behind: exactly such a file, or it is the user's."""
    ours = {}
    for pkg in patch_sets(ctx):
        for p in (pkg / "patches").glob("*.patch"):
            for f, blob in re.findall(r"^diff --git a/(\S+) b/\S+\nnew file mode \d+\nindex 0+\.\.([0-9a-f]{40})", p.read_text(encoding="utf-8"), re.M):
                ours.setdefault(f, set()).add(blob)
    found = []
    for f in names(ctx.checkout, "ls-files", "--others", "--exclude-standard"):
        path = ctx.checkout / f
        if f in ours and path.is_file() and not is_link(path):
            data = path.read_bytes().replace(b"\r\n", b"\n")
            if hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() in ours[f]:
                found.append(f)
    return found


# ── backup and rollback ───────────────────────────────────────────────────────

def size(path):
    return sum(os.lstat(os.path.join(d, f)).st_size for d, _, names_ in os.walk(path) for f in names_) if Path(path).is_dir() else \
        Path(path).stat().st_size if Path(path).exists() else 0


def environments(ctx):
    """[(install folder, facts.json, its Python environment)]; only an environment inside the Hermes home is ours to restore."""
    found = []
    for facts in (ctx.home / "installs").glob("*/facts.json"):
        env = environment(ctx, facts)
        found.append((facts.parent.name, facts, env if env and env.exists() else None))
    return found


def environment(ctx, facts):
    root = ctx.home / "installs"
    try:
        env = Path(os.path.normpath(load_json(facts)["packages"]["venv"]["environment"]))
        return inside(root, env.relative_to(root).as_posix())
    except (KeyError, TypeError, ValueError, KtaError):
        return None


def check_room(ctx, mode):
    """Enough space for the backup and for the installation, before anything is touched."""
    release, env = size(ctx.checkout / RELEASE), sum(size(e) for _, _, e in environments(ctx) if e)
    saved, build = 10 << 20, 10 << 20
    if mode != "pack":
        saved, build = saved + release, 2 * release + SPARE
    if mode == "update":
        for base in homes(ctx):
            saved += sum(size(base / d) for d in ("plugins", "skills", "cron")) + sum(size(db) for db in base.glob("*.db"))
        saved, build = saved + env + SPARE, build + 2 * env + SPARE
    need_room([(ctx.state_dir, saved), (ctx.checkout, build)], "Hiçbir şey değiştirilmedi.")


def need_room(wanted, otherwise):
    drives = {}
    for path, n in wanted:
        while not path.exists():
            path = path.parent
        total, place = drives.get(os.stat(path).st_dev, (0, path))
        drives[os.stat(path).st_dev] = total + n, place
    for n, place in drives.values():
        free = shutil.disk_usage(place).free
        if free < n:
            raise KtaError(f"Disk alanı yetersiz ({place.anchor or place}: gereken yaklaşık {n / 1e9:.1f} GB, boş {free / 1e9:.1f} GB). {otherwise}")


def homes(ctx):
    """The Hermes home and its profiles. A profile that is a link is refused: what it leads to is not ours to change."""
    found = [ctx.home, *(ctx.home / "profiles").glob("*/")]
    linked = [str(b) for b in found[1:] if is_link(b)] + ([str(ctx.home / "profiles")] if is_link(ctx.home / "profiles") else [])
    if linked:
        raise KtaError(f"Bağlantı olan profil klasörü desteklenmiyor: {linked[0]}. Hiçbir şey değiştirilmedi.")
    return found


UNFINISHED = "YARIM-YEDEK"


def backup(ctx, mode, tag):
    """A complete, private copy of everything the installation may change. An unfinished one is removed again."""
    ledger.close(ctx)
    root = private_dir(ctx.state_dir / "backups")
    dest = new_dir(root, f"{time.strftime('%Y%m%dT%H%M%S')}-{mode}-{tag}")
    try:
        private_dir(dest)
        write_text(dest / UNFINISHED, "Bu yedek tamamlanmadı ve kullanılmaz.\n")
        copy_everything(ctx, mode, tag, dest)
        ledger.add(ctx, dest)
        (dest / UNFINISHED).unlink()
    except BaseException as e:
        remove_tree(dest)
        if isinstance(e, OSError):
            raise KtaError(f"Yedek alınamadı: {e}. Hiçbir şey değiştirilmedi.") from e
        raise
    return dest


def copy_everything(ctx, mode, tag, dest):
    info = {"format": 2, "mode": mode, "target": tag, "from": installed_version(ctx), "at": now(), "checkout": str(ctx.checkout),
            "had_pack": ctx.locale_file.exists(), "installed": ctx.state.get("installed"), "untracked": [], "release": False}
    if info["had_pack"]:
        shutil.copy2(ctx.locale_file, dest / "tr.desktop.yaml")
    if mode != "pack":
        info["head"] = git(ctx.checkout, "rev-parse", "HEAD")[1].strip()
        run(["git", "-C", ctx.checkout, "diff", "--binary", "--full-index", f"--output={dest / 'source.patch'}", "HEAD"])
        for f in names(ctx.checkout, "ls-files", "--others", "--exclude-standard"):
            if (ctx.checkout / f).is_file() and not is_link(ctx.checkout / f):
                (dest / "untracked" / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ctx.checkout / f, dest / "untracked" / f)
                info["untracked"].append(f)
        if (ctx.checkout / RELEASE).exists():
            shutil.copytree(ctx.checkout / RELEASE, dest / "release", symlinks=True)
            info["release"] = True
    if mode == "update":
        home = dest / "home"
        home.mkdir()
        for base in homes(ctx):
            out = home / base.relative_to(ctx.home)
            out.mkdir(parents=True, exist_ok=True)
            for f in ("config.yaml", ".env"):  # copied as they are, never read or printed
                if (base / f).exists():
                    shutil.copy2(base / f, out / f)
            for d in ("plugins", "skills", "cron"):
                if (base / d).exists():
                    shutil.copytree(base / d, out / d, symlinks=True, ignore=shutil.ignore_patterns("__pycache__"))
            for db in base.glob("*.db"):
                source, target = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True), sqlite3.connect(out / db.name)
                with target:
                    source.backup(target)
                source.close()
                target.close()
        for name, facts, env in environments(ctx):
            keep = dest / "installs" / name
            keep.mkdir(parents=True)
            shutil.copy2(facts, keep / "facts.json")
            if env:  # real copies: a hard link would change together with the file it is meant to preserve
                shutil.copytree(env, keep / "env", symlinks=True)
    info["links"] = {n: os.readlink(p) for n, p in contents(dest) if is_link(p)}
    info["files"] = {n: sha256(p) for n, p in contents(dest) if not is_link(p) and n != UNFINISHED}
    for n in info["files"]:
        if not REBUILT.match(n):
            flush(dest / n)
    write_json(dest / "backup.json", info)
    if exposed(dest):
        raise KtaError(f"Yedekteki dosyalar diğer hesaplara açık kaldı ({exposed(dest)[0]}). Hiçbir şey değiştirilmedi.")


def exposed(root):
    """What other accounts can open in `root`. (Elsewhere than on Windows the closed folder above is enough.)"""
    found = []
    for folder, dirs, files in os.walk(root) if os.name == "nt" else ():
        dirs[:] = [d for d in dirs if not is_link(Path(folder, d))]
        found += [p for p in [Path(folder), *(Path(folder, f) for f in files)] if not is_link(p) and strangers(p)]
    return found if root.is_dir() or os.name != "nt" else [root] * bool(strangers(root))


REBUILT = re.compile(r"installs/[^/]+/env/")  # Hermes makes its Python environment again when it is missing


def contents(root):
    """(name, path) of every file and link below `root`; links are not followed."""
    for folder, dirs, files in os.walk(root):
        for d in list(dirs):
            if is_link(Path(folder, d)):
                dirs.remove(d)
                files.append(d)
        for f in sorted(files):
            p = Path(folder, f)
            yield p.relative_to(root).as_posix(), p


def flush(path):
    """Wait until the file is really on the disk, so that a power failure right after the backup cannot damage it."""
    try:
        with open(path, "r+b") as fh:
            os.fsync(fh.fileno())
    except PermissionError:
        pass  # read-only file; its hash is checked before it is used


def new_dir(parent, name):
    """Create a directory that did not exist: name, name-2, name-3..."""
    parent.mkdir(parents=True, exist_ok=True)
    for n in range(1, 1000):
        path = parent / (name if n == 1 else f"{name}-{n}")
        try:
            path.mkdir()
            return path
        except FileExistsError:
            continue
    raise KtaError(f"Klasör oluşturulamadı: {parent / name}")


def read_backup(ctx, dest):
    """backup.json after proof that it can only lead to this Hermes: every path in it, every link and every file."""
    root, dest = ctx.state_dir / "backups", Path(os.path.abspath(dest))
    if os.path.normcase(dest.parent) != os.path.normcase(root) or is_link(dest) or not (dest / "backup.json").is_file():
        raise KtaError(f"Bu klasör bu Hermes'in yedeklerinden biri değil: {dest}")
    if not ledger.proves(ctx, dest):
        raise KtaError(f"Bu yedeğin alındıktan sonra değiştirilmediği kanıtlanamıyor; geri yüklenmedi: {dest.name}. 1.2.1'den önceki "
                       "sürümlerin yedekleri böyledir. Yedeğe dokunulmadı.")
    info = load_json(dest / "backup.json")

    def refuse(why):
        raise KtaError(f"Yedek kaydı güvenli değil, geri dönüş yapılmadı: {why}")
    try:
        shape = info["mode"] in MODES and isinstance(info["files"], dict) and isinstance(info["untracked"], list) \
            and all(re.fullmatch(r"[0-9a-f]{64}", h) for h in info["files"].values()) and re.fullmatch(r"v[\d.]+", info["from"]) \
            and isinstance(info["links"], dict) and (info["mode"] == "pack" or re.fullmatch(r"[0-9a-f]{40}", info["head"]))
    except (KeyError, TypeError, AttributeError):
        shape = False
    if not shape:
        refuse("biçimi tanınmıyor")
    if info["mode"] != "pack" and os.path.normcase(str(info["checkout"])) != os.path.normcase(str(ctx.checkout)):
        refuse("başka bir Hermes kaynağını gösteriyor")
    for f in info["files"]:
        inside(dest, f)
    for f in info["untracked"]:
        inside(ctx.checkout, f)
        if f"untracked/{f}" not in info["files"]:
            refuse(f"listede olmayan dosya: {f}")
    needed = [n for n, there in (("tr.desktop.yaml", info["had_pack"]), ("source.patch", info["mode"] != "pack")) if there]
    if [n for n in needed if n not in info["files"]]:
        refuse("gerekli dosyalar listede yok")
    for part in ("home", "untracked", "release", "installs"):
        if not (dest / part).exists():
            continue
        if is_link(dest / part):
            refuse(f"bağlantı: {part}")
        for n, p in contents(dest / part):
            n = f"{part}/{n}"
            if re.fullmatch(r"home/(?:profiles/[^/]+/)?[^/]+\.db-(?:shm|wal)", n) and not is_link(p):
                continue  # left by someone who looked into the saved database; never copied back
            if is_link(p):
                # The user's own links in plugins and skills are put back as links; nothing is ever written through one.
                if not re.match(r"home/(?:profiles/[^/]+/)?(?:plugins|skills)/|release/|installs/[^/]+/env/", n) \
                        or info["links"].get(n) != os.readlink(p):
                    refuse(f"beklenmeyen bağlantı: {n}")
            elif n not in info["files"]:
                refuse(f"listede olmayan dosya: {n}")
    return info


def intact(dest, info):
    """Stop unless the backup is closed to other accounts and complete. Returns the Python environments Hermes must make again."""
    private_dir(dest.parent)
    private_dir(dest)
    if exposed(dest):
        raise KtaError(f"Yedek diğer hesaplara açık, geri dönüş yapılmadı: {exposed(dest)[0]}")
    bad = [f for f, h in info["files"].items() if not (dest / f).is_file() or sha256(dest / f) != h]
    if [f for f in bad if not REBUILT.match(f)]:
        raise KtaError(f"Yedek bozuk, geri dönüş yapılmadı: {bad[:5]}")
    return {f.split("/")[1] for f in bad}


def current_version(ctx):
    try:
        return installed_version(ctx)
    except KtaError:
        return "okunamadı"  # exactly then going back must still be possible


def rollback_plan(ctx, dest, restore_db=False):
    """What going back would do, and a one-time approval code for exactly this."""
    p = examine_rollback(ctx, dest, restore_db)
    return {**p, "approval_code": approval.offer(ctx, "rollback", p["facts"])}


def examine_rollback(ctx, dest, restore_db=False):
    info, dest = read_backup(ctx, dest), Path(os.path.abspath(dest))
    current = current_version(ctx)
    return {"from": current, "to": info["from"], "mode": info["mode"], "at": info["at"], "backup": str(dest), "restore_db": bool(restore_db),
            "facts": {"backup": str(dest), "record": sha256(dest / "backup.json"), "installed": current, "restore_db": bool(restore_db)}}


def still_approved_rollback(ctx, consent, dest):
    consent.fits("rollback", examine_rollback(ctx, dest)["facts"])
    intact(Path(os.path.abspath(dest)), read_backup(ctx, dest))


def authorize_rollback(ctx, p, code=None):
    """The user's answer to exactly the return `p`. Without a code (command line) only the question itself counts."""
    question = (f"Bu bilgisayardaki Hermes için geri dönüş isteniyor.\n\n{p['from']} → {p['to']}\nTür: {KINDS[p['mode']]}\n"
                f"Yedek: {Path(p['backup']).name}\n" + ("SOHBETLER DE yedekteki hallerine döner; sonrakiler geri dönüş klasöründe kalır."
                                                          if p["restore_db"] else "Sohbetler ve hafıza korunur.") + "\n\nGeri dönülsün mü?")
    if code is not None:
        return approval.authorize(ctx, "rollback", p["facts"], question, code)
    approval.confirm(question)
    return approval.Approved("rollback", p["facts"])


def rollback(ctx, dest, restore_db=False, automatic=False, approved=None):
    """Return to a backup. What it replaces is kept inside the backup (failed-*), never deleted.

    Chats and memory written after the update stay: databases come back only with restore_db. It copies out of the backup and
    never moves, so one that was cut off can simply be started again. `automatic`: part of an installation that failed.
    """
    dest = Path(os.path.abspath(dest))
    info = read_backup(ctx, dest)
    if not automatic:
        p = examine_rollback(ctx, dest, restore_db)
        (approved or authorize_rollback(ctx, p)).use("rollback", p["facts"])
    bad_env = intact(dest, info)
    if info["mode"] != "pack" and desktop_running(ctx):
        raise KtaError("Hermes Desktop açık; geri dönüş için kapatın.")
    bases = homes(ctx) if info["mode"] == "update" else []
    need_room([(ctx.checkout, sum(size(dest / d) for d in ("release", "home", "untracked"))), (dest, 10 << 20)],
              f"Geri dönüş başlatılmadı. Yer açıp yeniden deneyin; yedek yerinde: {dest}")
    ctx.save_state(pending={**(ctx.state.get("pending") or {"tag": info["target"], "at": now()}), "backup": str(dest)})
    aside = private_dir(new_dir(dest, f"failed-{time.strftime('%Y%m%dT%H%M%S')}"))
    if info["mode"] != "pack":
        co = ctx.checkout
        git(co, "add", "-AN", ".", check=False)
        run(["git", "-C", co, "diff", "--binary", f"--output={aside / 'source.patch'}", "HEAD"])
        new = names(co, "diff", "--name-only", "--diff-filter=A", "HEAD")
        git(co, "reset", "-q", "--hard", info["head"], timeout=1800)
        for f in new:  # files the failed version added (saved in failed-*/source.patch)
            if (co / f).is_file():
                inside(co, f).unlink()
        if (dest / "source.patch").stat().st_size:
            git(co, "apply", "--index", "--whitespace=nowarn", dest / "source.patch")
        for f in info["untracked"]:
            inside(co, f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dest / "untracked" / f, inside(co, f))
            same(info, f"untracked/{f}", co / f)
        if info["release"]:
            inside(co, RELEASE)
            replace(co / RELEASE, dest / "release", aside / "release")
            same(info, "release", co / RELEASE)
    if info["mode"] == "update":
        for saved in [dest / "home", *(dest / "home/profiles").glob("*/")]:
            place = saved.relative_to(dest / "home")
            base = ctx.home / place
            if base not in bases:  # a profile that is gone comes back; `inside` refuses a link in its place
                inside(ctx.home, place.as_posix()).mkdir(parents=True, exist_ok=True)
            # Cron jobs come back only in the automatic rollback: later the user may have added new ones.
            for name in ["config.yaml", ".env", "plugins", "skills", *(["cron"] if automatic else [])]:
                if (saved / name).exists():
                    replace(base / name, saved / name, aside / "home" / place / name)
                    same(info, (saved / name).relative_to(dest).as_posix(), base / name)
            if restore_db:
                for db in saved.glob("*.db"):
                    for suffix in ("-wal", "-shm"):
                        if Path(f"{base / db.name}{suffix}").exists():
                            put_aside(Path(f"{base / db.name}{suffix}"), aside / "home" / place / f"{db.name}{suffix}")
                    replace(base / db.name, db, aside / "home" / place / db.name)
        for keep in (dest / "installs").glob("*/"):
            target = inside(ctx.home / "installs", keep.name)
            target.mkdir(parents=True, exist_ok=True)
            env = environment(ctx, keep / "facts.json")
            if env and not env.exists() and (keep / "env").exists() and keep.name not in bad_env:
                shutil.copytree(keep / "env", env, symlinks=True)
            shutil.copy2(keep / "facts.json", inside(target, "facts.json"))
    if info["had_pack"]:
        ctx.locale_file.parent.mkdir(parents=True, exist_ok=True)
        replace(ctx.locale_file, dest / "tr.desktop.yaml", aside / "tr.desktop.yaml")
        same(info, "tr.desktop.yaml", ctx.locale_file)
    elif ctx.locale_file.exists():
        put_aside(ctx.locale_file, aside / "tr.desktop.yaml")
    if info["mode"] != "pack" and git(co, "rev-parse", "HEAD")[1].strip() != info["head"]:
        raise KtaError("Geri dönüş doğrulanamadı: kaynak sürümü farklı.")
    ctx.save_state(installed=info["installed"], pending=None)
    result = {"restored": info["from"], "previous_files": str(aside)}
    if info["mode"] == "update" and not ctx.cfg["commands"]["core_update"]:
        # Hermes' tools, terminal and web builds still belong to the failed version: rebuild them now, not at the next start.
        try:
            finish_core(ctx, hermes_exe(ctx), aside / "hermes-finish.log")
            result["runtime"] = "ok"
        except KtaError as e:
            result["runtime"] = f"Hermes bunu ilk açılışta tamamlayacak (yaklaşık 10 dakika): {str(e)[-300:]}"
    return result


def same(info, name, restored):
    """Proof that what was put back is what the backup's record says."""
    for f, h in info["files"].items():
        if f == name or f.startswith(name + "/"):
            there = Path(f"{restored}{f[len(name):]}")
            if not there.is_file() or sha256(there) != h:
                raise KtaError(f"Geri dönüş doğrulanamadı: {there}")


def put_aside(target, aside):
    aside.parent.mkdir(parents=True, exist_ok=True)
    move(target, aside)
    if os.name == "nt" and not is_link(aside):  # a move keeps the permissions of the old place
        from . import winacl
        try:
            winacl.inherit(aside)
            for p in exposed(aside):
                winacl.inherit(p)
            left = [str(p) for p in exposed(aside)]
        except OSError as e:
            left = [str(e)]
        if left:
            move(aside, target)
            raise KtaError(f"Kenara alınan dosya diğer hesaplara kapatılamadı; yerine geri kondu ve işlem durduruldu: {target} ({left[0]})")


def replace(target, source, aside):
    """Put a copy of `source` at `target`. The copy is complete before the present one is moved away."""
    fresh = target.with_name(f".{target.name}.kta-new")
    if fresh.is_dir() and not is_link(fresh):
        remove_tree(fresh)
    elif fresh.exists() or is_link(fresh):
        fresh.unlink()
    if source.is_dir():
        shutil.copytree(source, fresh, symlinks=True)
    else:
        shutil.copy2(source, fresh)
        flush(fresh)
    if target.exists() or is_link(target):
        put_aside(target, aside)
    move(fresh, target)


# ── install ───────────────────────────────────────────────────────────────────

def install(ctx, tag, mode, consent, log=print):
    """`consent`: the approval code of `plan` (then the user is asked here), or what `authorize` returned for it."""
    p = examine(ctx, tag, mode)
    if p["blocked"]:
        raise KtaError("Kurulum yapılamaz:\n- " + "\n- ".join(p["blocked"]))
    (consent if isinstance(consent, approval.Approved) else authorize(ctx, p, consent)).use("install", p["facts"])
    pkg = Path(p["package"])
    if mode == "update" and p["installed"] != tag:
        fetch_pinned(ctx, tag, p["commit"])
    check_room(ctx, mode)
    before = inventory(ctx)
    old_patches = known_patches(ctx, tag) if mode != "pack" else []
    log("Yedek alınıyor...")
    saved = backup(ctx, mode, tag)
    ctx.save_state(pending={"backup": str(saved), "tag": tag, "at": now()})  # until the end or a complete way back
    try:
        if mode == "update" and p["installed"] != tag:
            log(f"Hermes {tag} sürümüne geçiriliyor (yalnızca onaylanan commit)...")
            move_core(ctx, hermes_exe(ctx), tag, p["commit"], saved / "hermes-update.log")
            old_patches = []
        if mode != "pack":
            source_steps(ctx, pkg, tag, old_patches, log)
        log("Türkçe dil paketi kuruluyor...")
        ctx.locale_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = ctx.locale_file.with_name("tr.desktop.yaml.tmp")
        shutil.copyfile(pkg / "pack/tr.desktop.yaml", tmp)
        os.replace(tmp, ctx.locale_file)
        log("Kurulum doğrulanıyor...")
        checks = verify_installed(ctx, pkg, tag, mode, before)
    except (Exception, KeyboardInterrupt) as e:
        log(f"Kurulum başarısız: {e}\nÖnceki duruma dönülüyor...")
        try:
            rollback(ctx, saved, automatic=True)
        except Exception as e2:
            raise KtaError(f"Kurulum başarısız ({e}) VE otomatik geri dönüş tamamlanamadı ({e2}). Yedek: {saved}") from e
        raise KtaError(f"Kurulum başarısız oldu, önceki çalışan sürüm geri yüklendi. Neden: {e}\nYedek: {saved}") from e
    ctx.save_state(installed={"tag": tag, "mode": mode, "at": now(), "pack_sha256": sha256(ctx.locale_file), "backup": str(saved)}, pending=None)
    prune_backups(ctx)
    return {"installed": tag, "mode": mode, "checks": checks, "backup": str(saved)}


def fetch_pinned(ctx, tag, commit):
    """Bring the approved commit into the checkout's object store. Neither files nor HEAD change.

    Git checks every received object against its hash, so the approved commit id also proves the content, whichever
    source it came from. `source_mirror` (optional, a local Git copy) is asked first; the official repository supplies the rest.
    """
    ref, error = f"refs/tags/{tag}", ""

    def local():
        code, out = git(ctx.checkout, "rev-parse", "-q", "--verify", ref + "^{commit}", check=False)
        return out.strip() if code == 0 else ""

    for source in (ctx.cfg.get("source_mirror"), "origin"):
        if local():
            break
        if not source:
            continue
        code, out = git(ctx.checkout, "-c", "http.lowSpeedLimit=1", "-c", "http.lowSpeedTime=20", "fetch", "-q", "--no-tags",
                        source, f"{ref}:{ref}", check=False, timeout=1200)
        error = out.strip()[-300:] if code else ""
    if not local():
        raise KtaError(f"Hermes kaynak deposundan {tag} alınamadı. Hiçbir şey değiştirilmedi; biraz sonra "
                       f"yeniden deneyin. {error}")
    if local() != commit:
        raise KtaError(f"{tag} etiketi onaylanan commit'i göstermiyor ({local()[:12]} ≠ {commit[:12]}). Hiçbir şey değiştirilmedi.")
    # Hermes checkouts are partial clones: ask for the missing files in one request, not one by one as Git would.
    for source in (ctx.cfg.get("source_mirror"), "origin", None):
        absent = missing_objects(ctx.checkout, commit)
        if not absent:
            return
        if source:
            wanted = ctx.state_dir / "work" / "wanted.txt"
            write_text(wanted, "\n".join(absent) + "\n")
            run(["git", "-C", ctx.checkout, "-c", "http.lowSpeedLimit=1", "-c", "http.lowSpeedTime=20", "-c",
                 "fetch.negotiationAlgorithm=noop", "fetch", "-q", "--no-tags", "--no-write-fetch-head", "--no-auto-maintenance",
                 "--recurse-submodules=no", "--filter=blob:none", "--stdin", source],
                check=False, timeout=1200, stdin=wanted)
    raise KtaError(f"{tag} kaynağı eksik ({len(absent)} dosya alınamadı). Hiçbir şey değiştirilmedi.")


def missing_objects(repo, commit):
    out = git(repo, "rev-list", "--objects", "--missing=print", "--no-walk", commit, env={"GIT_NO_LAZY_FETCH": "1"})[1]
    return [line[1:].split()[0] for line in out.splitlines() if line.startswith("?")]


def finish_core(ctx, exe, log_file, retry=True):
    """Any ordinary Hermes command first completes a moved checkout; a quiet one shows that nothing is owed any more.

    A rollback tries again after an error such as a file in use; an installation (retry=False) stops at the first one.
    """
    env, whole = ctx.hermes_env(), ""
    for attempt in range(4):
        if attempt == 2:  # Hermes itself now waits 15 minutes between tries; an explicit install does not
            whole += run([exe, "pm", "install"], cwd=ctx.home, env=env, check=False, timeout=3600)[1]
        code, out = run([exe, "config", "path"], cwd=ctx.home, env=env, check=False, timeout=3600)
        whole += out
        write_text(log_file, whole)
        if code == 0 and "hermes:" not in out and "out of sync" not in out:
            return
        if "failed" in out:
            if not retry:
                break
            time.sleep(RETRY_WAIT)
    raise KtaError(f"Hermes güncellemeyi tamamlayamadı: {out.strip()[-500:]}")


def move_core(ctx, exe, tag, commit, log_file):
    """Switch the source to exactly `commit`; Hermes itself then finishes the update.

    `hermes update` is not used: it always installs the newest release, not the approved one. Hermes completes a moved
    checkout on its next command (dependencies, builds, skills, config migration).
    """
    if git(ctx.checkout, "status", "--porcelain")[1].strip():
        git(ctx.checkout, "add", "-A")  # git cannot stash intent-to-add entries
        git(ctx.checkout, "stash", "push", "-q", "-m", f"kayl-turkish-autoupdate before {tag}")
    git(ctx.checkout, "checkout", "-q", "--detach", commit)
    custom = ctx.cfg["commands"]["core_update"]
    if custom:
        run(custom, cwd=ctx.home, env=ctx.hermes_env(), timeout=3600, log=log_file)
    else:
        finish_core(ctx, exe, log_file, retry=False)
    if git(ctx.checkout, "rev-parse", "HEAD")[1].strip() != commit:
        raise KtaError("Hermes onaylanan commit'te değil.")


def source_steps(ctx, pkg, tag, old_patches, log):
    head = git(ctx.checkout, "tag", "--points-at", "HEAD")[1].split()
    if tag not in head:
        raise KtaError(f"Kaynak {tag} sürümünde değil.")
    official(ctx, tag, git(ctx.checkout, "rev-parse", "HEAD")[1].strip(), load_json(pkg / "manifest.json")["hermes"]["commit"])
    new = sorted((pkg / "patches").glob("*.patch"))
    pending = [p for p in new if git(ctx.checkout, "apply", "--check", "--reverse", p, check=False)[0]]
    if pending:
        for p in reversed(old_patches):
            git(ctx.checkout, "apply", "--reverse", "--whitespace=nowarn", p)
        for f in leftovers(ctx):  # in the backup too
            (ctx.checkout / f).unlink()
        for p in new:
            git(ctx.checkout, "apply", "--whitespace=nowarn", p)
    remember_patches(ctx, pkg)
    log("Hermes Desktop derleniyor...")
    prepare_electron(ctx, ctx.checkout)
    cmd = ctx.cfg["commands"]["desktop_build"] or [ctx.tool("pnpm"), "run", "pack"]
    run(cmd, cwd=ctx.checkout / "apps/desktop", env=ctx.tool_env(), timeout=3600)


def verify_installed(ctx, pkg, tag, mode, before):
    if sha256(ctx.locale_file) != load_json(pkg / "manifest.json")["files"]["pack/tr.desktop.yaml"]:
        raise KtaError("kurulan dil paketi beklenen dosya değil")
    checks = {"pack": "ok", "hermes_loader": hermes_loader(ctx, ctx.locale_file, len(read_pack(ctx.locale_file)))}
    gone = lost(before, inventory(ctx))
    if gone:
        raise KtaError("kullanıcı eklentileri, becerileri veya görevleri kayboldu veya değişti: " + "; ".join(gone[:5]))
    checks["integrations"] = "ok"
    if mode != "pack":
        if installed_version(ctx) != tag:
            raise KtaError("Hermes sürümü beklenen sürüm değil")
        if len(package_applied(ctx, pkg)) != len(list((pkg / "patches").glob("*.patch"))):
            raise KtaError("Türkçe yamaların tümü yerinde değil")
        stamp = ctx.checkout / RELEASE / "resources/install-stamp.json"
        if os.name == "nt" and (not stamp.exists() or load_json(stamp)["commit"] != git(ctx.checkout, "rev-parse", "HEAD")[1].strip()):
            raise KtaError("derlenen Desktop bu sürüme ait değil")
        checks["desktop"] = "ok"
    return checks


def prune_work(ctx, tag):
    """Remove the build folders (several GB each) of versions up to `tag`; reports, logs and packages stay."""
    for d in (ctx.state_dir / "work").glob("v*/full"):
        if STABLE.match(d.parent.name) and version_key(d.parent.name) <= version_key(tag):
            git(ctx.state_dir / "cache" / "repo", "worktree", "remove", "--force", d.resolve(), check=False)
            remove_tree(d)


def prune_backups(ctx):
    """Keep the newest N backups made by this tool, and always the one in use. Unfinished ones (power failure) go too."""
    root, state = ctx.state_dir / "backups", ctx.state
    use = {(state.get(k) or {}).get("backup") for k in ("installed", "pending")}
    done = sorted(p.parent for p in root.glob("*/backup.json"))
    old = done[:-max(int(ctx.cfg["keep_backups"]), 1)] + [p.parent for p in root.glob(f"*/{UNFINISHED}") if p.parent not in done]
    for d in old:
        if str(d) not in use:
            remove_tree(d)


# ── hand-over to an existing guard ────────────────────────────────────────────

def export(ctx, tag, dest):
    """Copy a verified package to a new folder, for a guard/VPS or for sharing. Never overwrites."""
    pkg = packages(ctx).get(tag)
    if not pkg:
        raise KtaError(f"{tag} için hazır paket yok.")
    verify_files(pkg)
    dest = Path(dest)
    if dest.exists():
        raise KtaError(f"Hedef zaten var, üzerine yazılmayacak: {dest}")
    shutil.copytree(pkg, dest)
    verify_files(dest)
    return {"exported": str(dest)}

"""Builder: turns an official Hermes release into a verified, versioned Turkish package.

A package directory (packages/<tag>) is also the base of the next incremental update:
  manifest.json            versions, statistics, sha256 of every file
  pack/tr.desktop.yaml     the language pack Hermes loads
  source/en.json           the English it was translated from (redesign wording included)
  source/keys.json         official key list; source/extra.json: pack-only keys; source/blocked.json: stays English
  patches/*.patch          Desktop source patches, regenerated for exactly this version
"""
import datetime
import json
import os
import re
import shutil
import sys
from pathlib import Path

from . import adapt, catalog
from .common import (SKILL, KtaError, git, load_json, private_dir, read_pack, remove_tree, run, sha256, version_key, write_json,
                     write_text)
from .releases import classify, commit_of, ensure_repo

CREDIT_KEY = "redesign.settingsPages.intro.about"  # Settings > About carries the pack version and the credit
BUNDLED = SKILL / "data" / "packages"


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ── packages ──────────────────────────────────────────────────────────────────

def packages(ctx):
    """{tag: directory}: packages built here win over the ones shipped with the skill."""
    found = {}
    for root in (BUNDLED, ctx.state_dir / "packages"):
        for m in root.glob("v*/manifest.json"):
            found[m.parent.name] = m.parent
    return found


def base_for(ctx, tag):
    older = [t for t in packages(ctx) if version_key(t) < version_key(tag)]
    if not older:
        raise KtaError(f"{tag} için temel alınacak daha eski bir Türkçe paket yok.")
    best = max(older, key=version_key)
    return best, packages(ctx)[best]


def verify_files(pkg):
    """Integrity: every listed file matches its sha256 and nothing unlisted is present."""
    pkg = Path(pkg)
    manifest = load_json(pkg / "manifest.json")
    listed = manifest["files"]
    present = {p.relative_to(pkg).as_posix() for p in pkg.rglob("*") if p.is_file()} - {"manifest.json"}
    problems = [f"eksik dosya: {f}" for f in sorted(set(listed) - present)]
    problems += [f"listede olmayan dosya: {f}" for f in sorted(present - set(listed))]
    problems += [f"içeriği değişmiş: {f}" for f in sorted(set(listed) & present) if sha256(pkg / f) != listed[f]]
    if problems:
        raise KtaError(f"Paket bütünlüğü bozuk ({pkg.name}): " + "; ".join(problems[:5]))
    return manifest


def verified_repo(ctx, *tags):
    """The source cache, after GitHub, the cached tag and (if there is one) the package named the same commit for each tag."""
    known = packages(ctx)
    return ensure_repo(ctx, {t: load_json(known[t] / "manifest.json")["hermes"]["commit"] if t in known else None for t in tags})


# ── candidate source tree ─────────────────────────────────────────────────────

def checkout(repo, tag, dest, full=False):
    """A new tree of the verified commit of `tag` in the work directory. Only the Desktop folders unless `full`.
    An earlier tree is never used again: its code and installed dependencies would run without having been checked."""
    commit = commit_of(repo, tag)
    remove_tree(dest)
    git(repo, "worktree", "prune")
    git(repo, "worktree", "add", "-q", "--no-checkout", "--detach", dest, commit)
    if not full:
        git(dest, "sparse-checkout", "set", "--cone", "apps/desktop", "apps/shared", "locales", "scripts")
    git(dest, "checkout", "-q")
    if git(dest, "rev-parse", "HEAD")[1].strip() != commit or git(dest, "status", "--porcelain")[1].strip():
        raise KtaError(f"{tag} kaynağı doğrulanan commit ile aynı değil. Kaynak kodu çalıştırılmadı.")


def patch_files(patch):
    return re.findall(r"^diff --git a/.+? b/(.+)$", Path(patch).read_text(encoding="utf-8"), re.M)


TEXTS = "0002-localizable-strings.patch"  # makes fixed English texts translatable, one file independent of the other
MACHINE = "0008-machine-label.patch"  # shows "This device" translated, one view independent of the other
# except what those views build on (the catalog of the texts, the two helpers): without it none of them works
CATALOG = re.compile(r"/i18n/|^locales/|/lib/shown-machine-label\.ts$|/hermes-bots/labels\.ts$")


def optional_files(patch):
    """Files of which the release's own version may stay: then only the texts in them are not translatable."""
    return [f for f in patch_files(patch) if not CATALOG.search(f)] if patch.name in (TEXTS, MACHINE) else []


def apply_patches(tree, patches, folder=None, check=None):
    """Apply in order. Returns {"patches": {name: clean|merged|adapted|upstream|conflict: ...}, "files": {name: [paths now]},
    "left_out": [optional files that do not fit], "superseded": {file: [texts]}}.

    Each patch: as it is, else Git's three-way merge, else piece by piece (adapt.py). A change that fits nowhere is never forced:
    an optional file keeps the release's version and is reported, anything else is a conflict and stops the preparation."""
    folder = Path(folder or Path(tree).parent / "adapt")
    r = {"patches": {}, "files": {}, "left_out": [], "superseded": {}}
    for p in patches:
        r["files"][p.name] = patch_files(p)
        if git(tree, "apply", "--check", "--index", p, check=False)[0] == 0:
            git(tree, "apply", "--index", p)
            r["patches"][p.name] = "clean"
        elif git(tree, "apply", "--check", "--reverse", "--index", p, check=False)[0] == 0:
            r["patches"][p.name] = "upstream"  # Hermes has this change now
        elif not merge(tree, p):
            r["patches"][p.name] = "merged"
        else:
            a = adapt.adapt(tree, p, folder, optional_files(p))
            if a["conflicts"]:
                r["patches"][p.name] = "conflict: " + ", ".join(a["conflicts"])
                continue
            for path, text in a["write"].items():
                write_text(Path(tree) / path, text)
            if a["write"]:
                git(tree, "add", "--", *a["write"])
            r["patches"][p.name] = "adapted"
            r["files"][p.name] = sorted(a["write"])
            r["left_out"] += a["left_out"]
            r["superseded"].update(a["superseded"])
    problems = adapt.code_problems(Path(tree), sorted({f for fs in r["files"].values() for f in fs}), folder, check) if check else {}
    for p in patches:
        wrong = [f for f in r["files"][p.name] if f in problems]
        needed = [f for f in wrong if f not in optional_files(p)]
        if needed:
            r["patches"][p.name] = "conflict: " + ", ".join(f"{f} ({problems[f][0]})" for f in needed)
        elif wrong:
            git(tree, "checkout", "-q", "HEAD", "--", *wrong)
            r["left_out"] += wrong
        lost = set(r["left_out"]) & set(optional_files(p))
        if len(lost) > len(optional_files(p)) // 3:  # no longer a detail: someone has to look at it
            r["patches"][p.name] = "conflict: " + ", ".join(sorted(lost))
    r["left_out"].sort()
    return r


def code_check(ctx, tag):
    """Runs scripts/check-code.mjs with the TypeScript of an installed Desktop."""
    def check(listed, result):
        run([ctx.tool("node"), SKILL / "scripts" / "check-code.mjs", listed, result],
            env={**ctx.tool_env(), "KTA_DEPS": str(deps_checkout(ctx, tag))}, timeout=300)
    return check


def merge(tree, patch):
    """Three-way merge of one patch. Returns the conflicts (empty: applied); with conflicts the tree is unchanged."""
    before = git(tree, "write-tree")[1].strip()
    code, out = git(tree, "apply", "--3way", patch, check=False)
    unmerged = sorted({ln.split("\t")[1] for ln in git(tree, "ls-files", "-u")[1].splitlines()})
    if code == 0 and not unmerged:
        return []
    git(tree, "read-tree", "-u", "--reset", before)
    return unmerged or [ln for ln in out.splitlines() if ln.startswith("error:")][:3] or ["?"]


def deps_checkout(ctx, tag):
    """An existing checkout whose node_modules can be read by the English dumper (nothing is written there)."""
    for c in (ctx.cfg.get("deps_checkout"), ctx.work(tag) / "full", ctx.checkout):
        if c and (Path(c) / "apps/desktop/node_modules/esbuild").exists():
            return Path(c)
    raise KtaError("Desktop bağımlılıkları (node_modules) bulunamadı. config.json içinde deps_checkout belirtin "
                   "ya da Hermes kaynak klasöründe 'pnpm install --filter hermes...' çalıştırın.")


def dump_english(ctx, tag, tree, out, redesign):
    cmd = ctx.cfg["commands"]["dump_english"]
    env = ctx.tool_env()
    if not cmd:
        cmd = [ctx.tool("node"), SKILL / "scripts" / "dump-en.mjs"]
        env["KTA_DEPS"] = str(deps_checkout(ctx, tag))
    run([*cmd, tree, out, redesign], env=env, timeout=300)
    return catalog.effective(load_json(out), load_json(redesign))


# ── prepare: compare, reuse, list what is missing, build ──────────────────────

def local_edits(ctx, new_en):
    """Translations the user changed by hand in the installed pack (they are kept, never overwritten silently)."""
    if not ctx.locale_file.exists():
        return {}
    current = read_pack(ctx.locale_file)

    def differences(pkg):
        ref = read_pack(pkg / "pack/tr.desktop.yaml")
        return {k: v for k, v in current.items() if ref.get(k) != v and k != CREDIT_KEY}
    # Compare with the package it came from: the recorded one, or else the one it resembles most.
    known = packages(ctx).get((ctx.state.get("installed") or {}).get("tag"))
    origin = known or min(packages(ctx).values(), key=lambda p: len(differences(p)))
    ref, edits = read_pack(origin / "pack/tr.desktop.yaml"), differences(origin)
    if len(edits) > len(ref) // 5:
        raise KtaError(f"Kurulu dil paketi {origin.name} paketinden çok farklı ({len(edits)} metin). Başka bir kaynaktan "
                       "gelmiş olabilir; üzerine yazılmayacak. Önce onu yedekleyip kaldırın.")
    origin_en = load_json(origin / "source/en.json")
    return {k: v for k, v in edits.items() if k in new_en and origin_en.get(k) == new_en[k]}


def prepare(ctx, tag, log=print):
    version_key(tag)
    base_tag, base = base_for(ctx, tag)
    verify_files(base)
    work = ctx.work(tag)
    private_dir(work)
    log(f"Temel paket: {base_tag}. {tag} kaynağı hazırlanıyor (kurulu Hermes'e dokunulmaz)...")
    repo = verified_repo(ctx, base_tag, tag)
    changes = classify(repo, f"refs/tags/{base_tag}", f"refs/tags/{tag}")
    report = {"tag": tag, "base": base_tag, "commit": commit_of(repo, tag), "desktop_files": len(changes["desktop"]),
              "other_files": changes["other"], "at": now()}
    if not changes["desktop"]:
        report["status"] = "no-desktop-change"
        return finish(ctx, report)

    src = work / "src"
    checkout(repo, tag, src)
    patches = sorted((base / "patches").glob("*.patch"))
    # A three-way merge needs the old content of the patched files; this diff downloads exactly those in one go.
    touched = sorted({f for p in patches for f in patch_files(p)})
    git(repo, "diff", "--stat", f"refs/tags/{base_tag}", f"refs/tags/{tag}", "--", *touched)
    applied = apply_patches(src, patches, work / "adapt", code_check(ctx, tag))
    report.update({k: applied[k] for k in ("patches", "left_out", "superseded")})
    if any(v.startswith("conflict") for v in report["patches"].values()):
        report["status"] = "patch-conflict"
        return finish(ctx, report)

    old_en, base_tr = load_json(base / "source/en.json"), read_pack(base / "pack/tr.desktop.yaml")
    extra, blocked = load_json(base / "source/extra.json"), load_json(base / "source/blocked.json")
    new_en = dump_english(ctx, tag, src, work / "en.json", work / "en-redesign.json")
    keys = load_json(src / "locales/_keys.desktop.json")["keys"]
    leaves = {catalog.list_root(k) for k in new_en} | set(new_en)
    stray = sorted(set(keys) - leaves)
    absent = sorted(k for k in new_en if k not in set(keys) and catalog.list_root(k) not in set(keys))
    if len(stray) + len(absent) > 5:
        raise KtaError(f"Anahtar listesi İngilizce katalogla uyuşmuyor ({(stray + absent)[:5]}). Yamalar elden geçmeli.")

    diff = catalog.compare(old_en, new_en, base_tr, keys, extra, blocked)
    edits = {k: v for k, v in local_edits(ctx, new_en).items() if k in diff["reuse"]}
    unsafe = {k: e for k, v in edits.items() if (e := catalog.smuggled(new_en[k], v))}
    if unsafe:
        raise KtaError("Kurulu dil dosyasında elle eklenmiş güvenli olmayan metin var; pakete alınmadı, dosyaya dokunulmadı. Önce onu "
                       f"düzeltin: {list(unsafe.items())[:3]}")
    diff["reuse"].update(edits)
    for new, old in diff["renamed"].items():
        diff["reuse"][new] = base_tr[old]

    # Accepted translations are remembered with their English, so nothing is translated (or paid for) twice.
    memory_file = ctx.state_dir / "translations.json"
    memory = load_json(memory_file) if memory_file.exists() else {}
    done = {k: memory[k]["tr"] for k in diff["todo"] if memory.get(k, {}).get("en") == new_en[k]
            and not catalog.check(new_en[k], memory[k]["tr"])[0]}  # one accepted under older, looser rules is asked again
    todo = [k for k in diff["todo"] if k not in done]
    # What the user worded by hand stays on this computer: no example for the model, now or for later releases.
    own_before = set(load_json(base / "manifest.json").get("own", []))
    report["own"] = sorted(set(edits) | own_before & set(diff["reuse"]) | {n for n, o in diff["renamed"].items() if o in own_before})
    write_json(work / "todo.json", {
        "target": tag, "base": base_tag,
        "items": [{"key": k, "en": new_en[k], **({"old_en": old_en[k], "old_tr": base_tr.get(k, "")}
                                                 if k in old_en and k not in own_before else {})} for k in todo]})
    report["counts"] = {"reused": len(diff["reuse"]) - len(diff["renamed"]), "renamed": len(diff["renamed"]),
                        "translated": len(done), "to_translate": len(todo), "removed": len(diff["removed"]),
                        "stay_english": len(diff["blocked"]) + len(diff["lists"]), "local_edits_kept": len(edits)}
    if todo:
        report["status"] = "needs-translation"
        return finish(ctx, report)

    build(ctx, tag, base, src, report, new_en, keys, diff, done, extra, applied["files"])
    report["status"] = "ready"
    return finish(ctx, report)


def finish(ctx, report):
    write_json(ctx.work(report["tag"]) / "report.json", report)
    state = ctx.state
    state["processed"][report["tag"]] = {k: report[k] for k in ("commit", "status", "base", "at")}
    ctx.save_state(**state)
    return report


def build(ctx, tag, base, src, report, new_en, keys, diff, done, extra, files):
    """Run the original build_pack.py on the prepared inputs, then package and validate the result."""
    work = ctx.work(tag)
    inp = work / "build"
    remove_tree(inp)
    # build_pack.py reuses a base text only when both English texts match, so both sides get the new English.
    write_json(inp / "keys.json", {"surface": "desktop", "keys": keys})
    write_json(inp / "en.json", new_en)
    write_json(inp / "base.json", diff["reuse"])
    write_json(inp / "additions" / "new.json", done)
    pack_extra = {k: {**diff["reuse"], **done}.get(k, v) for k, v in extra.items()
                  if k in new_en or catalog.list_root(k) in keys}
    if CREDIT_KEY in pack_extra:
        pack_extra[CREDIT_KEY] = re.sub(r"\d+\.\d+\.\d+", tag[1:], pack_extra[CREDIT_KEY])
    write_json(inp / "extra.json", pack_extra)
    run([sys.executable, SKILL / "scripts/build_pack.py", "--keys", inp / "keys.json", "--en-new", inp / "en.json",
         "--en-old", inp / "en.json", "--base", inp / "base.json", "--additions", inp / "additions",
         "--extra", inp / "extra.json", "--out", inp / "tr.desktop.yaml", "--flat", inp / "flat.json",
         "--missing", inp / "missing.json"], env={"PYTHONIOENCODING": "utf-8"})
    pack = read_pack(inp / "tr.desktop.yaml")
    missing = set(load_json(inp / "missing.json")) - set(diff["blocked"])
    changed = [k for k, v in diff["reuse"].items() if pack.get(k) != v and k != CREDIT_KEY]
    errors, _ = catalog.check_all(new_en, {k: pack[k] for k in done}, ctx.cfg["protected_terms"])
    if missing or changed or errors:
        raise KtaError(f"Paket doğrulanamadı: eksik={sorted(missing)[:5]} değişen={changed[:5]} hatalı={list(errors)[:5]}")

    out = work / "package"
    remove_tree(out)
    for sub in ("pack", "source", "patches"):
        (out / sub).mkdir(parents=True)
    shutil.copyfile(inp / "tr.desktop.yaml", out / "pack/tr.desktop.yaml")
    write_json(out / "source/en.json", new_en, sort=True)
    write_json(out / "source/keys.json", keys)
    write_json(out / "source/extra.json", pack_extra)
    write_json(out / "source/blocked.json", sorted(diff["blocked"]))
    for p in sorted((base / "patches").glob("*.patch")):
        if report["patches"][p.name] != "upstream":
            text = git(src, "diff", "--cached", "--binary", "--full-index", f"refs/tags/{tag}", "--", *files[p.name])[1]
            if text.strip():
                write_text(out / "patches" / p.name, text)
    for name in ("LICENSE", "HERMES-AGENT-LICENSE.txt"):
        shutil.copyfile(SKILL / name, out / name)
    write_manifest(out, tag, report["commit"], len(pack), base=report["base"], counts=report["counts"], own=report["own"],
                   left_out=report["left_out"])
    verify(ctx, out, src)
    target = ctx.state_dir / "packages" / tag
    remove_tree(target)
    private_dir(target.parent)
    os.replace(out, target)


def write_manifest(out, tag, commit, keys, **more):
    write_json(out / "manifest.json", {
        "name": "kayl-turkish-hermes-desktop", "version": tag[1:], "hermes": {"tag": tag, "commit": commit},
        "language": "tr", "keys": keys, "price": "free", "license": "MIT",
        "developer": "İlkay Engin · Firstmoon Projects", "built_at": now(), **more,
        "files": {p.relative_to(out).as_posix(): sha256(p) for p in sorted(out.rglob("*")) if p.is_file()}})


def import_translations(ctx, tag, path):
    """Take the model's answer {key: Turkish}. Valid entries are stored; the rest is reported and asked again."""
    todo_file = ctx.work(tag) / "todo.json"
    if not todo_file.exists():
        raise KtaError(f"{tag} için çeviri listesi yok; önce 'prepare' çalıştırın.")
    want = {i["key"]: i["en"] for i in load_json(todo_file)["items"]}
    try:
        answer = load_json(path)
    except ValueError as e:
        raise KtaError(f"Çeviri dosyası geçerli JSON değil: {e}") from None
    if not isinstance(answer, dict):
        raise KtaError('Çeviri dosyası {"anahtar": "Türkçe metin"} biçiminde olmalı.')
    errors, warnings = catalog.check_all(want, answer, ctx.cfg["protected_terms"])
    memory_file = ctx.state_dir / "translations.json"
    memory = load_json(memory_file) if memory_file.exists() else {}
    good = {k: v for k, v in answer.items() if k not in errors}
    memory.update({k: {"en": want[k], "tr": v} for k, v in good.items()})
    write_json(memory_file, memory, sort=True)
    return {"accepted": len(good), "rejected": errors, "warnings": warnings, "missing": sorted(set(want) - set(good))}


# ── verification ──────────────────────────────────────────────────────────────

def verify(ctx, pkg, repo=None):
    """Offline checks: integrity, structure, completeness, placeholders, patches against the clean release."""
    pkg = Path(pkg)
    m = verify_files(pkg)
    tag = m["hermes"]["tag"]
    pack, en = read_pack(pkg / "pack/tr.desktop.yaml"), load_json(pkg / "source/en.json")
    keys, blocked = set(load_json(pkg / "source/keys.json")), set(load_json(pkg / "source/blocked.json"))
    missing = sorted(k for k in keys if en.get(k, "").strip() and k not in pack and k not in blocked)
    unknown = sorted(k for k in pack if k not in en and catalog.list_root(k) not in keys)
    bad = sorted(k for k, v in pack.items() if set(catalog.PLACEHOLDER.findall(v)) - set(catalog.PLACEHOLDER.findall(en.get(k, "")))
                 and not re.search(r"laceholders\.\d+$", k))  # composer hints use {agent}, filled in by patch 0004
    # Approved packs may hold a deliberately empty sentence fragment; new translations may not (see catalog.check).
    broken = sorted(k for k, v in pack.items() if catalog.MOJIBAKE.search(v))
    unsafe = {k: e for k, v in pack.items() if (e := catalog.smuggled(en.get(k, ""), v))}
    if missing or unknown or bad or broken or unsafe or len(pack) != m["keys"]:
        raise KtaError(f"{tag} paketi hatalı: eksik={missing[:5]} bilinmeyen={unknown[:5]} yer tutucu={bad[:5]} bozuk={broken[:5]} "
                       f"güvenli değil={list(unsafe.items())[:3]}")
    checks = {"integrity": "ok", "structure": "ok", "keys": len(pack)}
    if repo:
        index = {"GIT_INDEX_FILE": str((ctx.state_dir / "work" / f"verify-{tag}.index").resolve())}
        Path(index["GIT_INDEX_FILE"]).parent.mkdir(parents=True, exist_ok=True)
        git(repo, "read-tree", f"refs/tags/{tag}", env=index)
        for p in sorted((pkg / "patches").glob("*.patch")):
            git(repo, "apply", "--cached", "--whitespace=nowarn", p.resolve(), env=index)
        Path(index["GIT_INDEX_FILE"]).unlink()
        checks["patches"] = "ok"
    checks["hermes_loader"] = hermes_loader(ctx, pkg / "pack/tr.desktop.yaml", len(pack))
    return checks


def hermes_loader(ctx, pack_file, expected):
    """Read the pack with Hermes' own locale loader when a source install is available."""
    py = ctx.hermes_python()
    if not py or not (ctx.checkout / "agent/i18n_layers.py").exists():
        return "atlandı (Hermes kaynak kurulumu yok)"
    code = ("import sys;from pathlib import Path;from agent.i18n_layers import parse_locale_file as p;"
            "print('KTA', len(p(Path(sys.argv[1]))))")
    rc, out = run([py, "-B", "-c", code, Path(pack_file).resolve()], cwd=ctx.checkout, check=False, timeout=120)
    if rc or f"KTA {expected}" not in out:
        raise KtaError(f"Hermes dil yükleyicisi paketi okuyamadı: {out.strip()[-400:]}")
    return "ok"


def prepare_electron(ctx, tree):
    """Hermes' own preparation script: fetches the lock-pinned Electron if it is not there yet."""
    script = Path(tree) / "scripts/build/electron-runtime.mjs"
    if script.exists():
        run([ctx.tool("node"), script, "--source", tree], cwd=tree, env=ctx.tool_env())


def failed_tests(output):
    """{file > test name} of every failed test in a vitest run."""
    plain = re.sub(r"\x1b\[[0-9;]*m", "", output)
    return {ln.strip() for ln in re.findall(r"^ ?FAIL +(?:\|[\w-]+\| +|[\w-]+ +(?=\S+ > |\S+\.test\.))?(\S.*)$", plain, re.M)}


def run_problems(code, output):
    """What went wrong in a vitest run besides failed tests: crashes, unhandled errors, no complete result. Never excused."""
    plain = re.sub(r"\x1b\[[0-9;]*m", "", output)
    found, failed = set(), failed_tests(output)
    unhandled = re.search(r"^ *Errors +(\d+) errors?\b", plain, re.M) or re.search(r"Unhandled (?:Errors?|Rejection)", plain)
    if unhandled:
        found.add(f"yakalanmamış hata: {unhandled[0].strip()}")
    if not re.search(r"^ *Test Files +.*\(\d+\)", plain, re.M):
        found.add(f"test aracı sonuç vermedi (çıkış kodu {code})")
    counted = re.search(r"^ *Tests +(\d+) failed", plain, re.M)
    if counted and int(counted[1]) > len(failed):
        found.add(f"{counted[1]} başarısız testin yalnızca {len(failed)} tanesi tanındı")
    if code not in (0, 1) or code == 1 and not failed and not found:
        found.add(f"beklenmeyen çıkış kodu {code}")
    return found


RETRIES = 3


def interface_tests(full, tag, patches, pnpm, env, logs):
    """Run the i18n and plugin tests. No failure is dropped: each one ends up in exactly one list.

    new_failures       fails with this package; the package is refused
    upstream_failures  fails in the same way on the untouched release
    flaky              failed in the whole suite but passed alone three times in a row; shown to the user before the approval
    """
    def vitest(name, *what):
        code, out = run([pnpm, "exec", "vitest", "run", *what], cwd=full / "apps/desktop", env=env, check=False,
                        log=logs / f"{name}.log")
        return failed_tests(out), {f"{name}: {p}" for p in run_problems(code, out)}

    first, broken = vitest("tests", "src/i18n", "src/plugins/kanban", "src/plugins/hermes-bots")
    files = sorted({f.split(" > ")[0].strip() for f in first if ".test." in f})
    broken |= {f"tests: {f}" for f in first if ".test." not in f}
    first = {f for f in first if ".test." in f}
    failed, upstream = set(), set()
    for n in range(RETRIES if files and not broken else 0):  # one file at a time, without the load of the whole suite
        again, problems = vitest(f"tests-retry-{n + 1}", "--maxWorkers=1", *files)
        failed, broken = failed | again, broken | problems
        if first <= failed:
            break  # none can turn out to be flaky any more
    if failed and not broken:
        git(full, "reset", "-q", "--hard", f"refs/tags/{tag}")
        try:
            known, problems = vitest("tests-untouched", "--maxWorkers=1", *files)
            upstream, broken = known & failed, broken | problems
        finally:
            git(full, "reset", "-q", "--hard", f"refs/tags/{tag}")
            git(full, "apply", "--index", *patches)
    new = failed - upstream | broken
    flaky = set() if broken else first - failed
    return {"tests": "failed" if new else "ok", "new_failures": sorted(new | (first if broken else set())),
            "upstream_failures": sorted(upstream), "flaky": sorted(flaky)}


FOREIGN = ("../bootstrap-installer/", "../../tests-js/", "../../tests/")


def only_foreign_type_errors(code, output):
    """The type check also covers the installer app and test tools, whose dependencies are not installed here. Errors there are
    ignored. One error in Desktop, Electron or shared code, one that names no file, or any line that is not known is a failure."""
    foreign = 0
    for ln in re.sub(r"\x1b\[[0-9;]*m", "", output).splitlines():
        m = re.match(r"(\S+?)\(\d+,\d+\): error TS\d+: ", ln)
        if m:
            if ".." in m[1].replace("../bootstrap-installer/", "", 1).replace("../../", "", 1) or not m[1].startswith(FOREIGN):
                return False
            foreign += 1
        elif ln.strip() and not (ln.startswith("  ") and foreign and not re.search(r"\berror\b|\bfatal\b", ln, re.I)
                                 or re.fullmatch(r"\[typecheck:[\w-]+\]|\$ node scripts/typecheck\.mjs|> .*"
                                                 r"|\[?\s?ELIFECYCLE\]?\s+Command failed with exit code [12]\.", ln.strip())):
            return False
    return code in (1, 2) and foreign > 0


def full_test(ctx, tag, log=print):
    """Real build of the patched Desktop in the work directory: dependencies, type check, i18n tests, app package."""
    pkg = packages(ctx).get(tag)
    if not pkg:
        raise KtaError(f"{tag} paketi hazır değil.")
    verify_files(pkg)
    repo = verified_repo(ctx, tag)
    full = ctx.work(tag) / "full"
    log("Tam kaynak indiriliyor ve yamalar uygulanıyor...")
    checkout(repo, tag, full, full=True)
    git(full, "apply", "--index", *sorted((pkg / "patches").glob("*.patch")))
    env, desktop, logs = {**ctx.tool_env(), "NO_COLOR": "1"}, full / "apps/desktop", ctx.work(tag)
    pnpm = ctx.tool("pnpm")
    log("Bağımlılıklar kuruluyor...")
    run([pnpm, "install", "--frozen-lockfile", "--filter", "hermes..."], cwd=full, env=env, log=logs / "install.log")
    log("Arayüz testleri çalışıyor...")
    result = interface_tests(full, tag, sorted((pkg / "patches").glob("*.patch")), pnpm, env, logs)
    prepare_electron(ctx, full)
    for name, cmd in {"typecheck": [pnpm, "run", "typecheck"], "build": [pnpm, "run", "pack"]}.items():
        log(f"{name} çalışıyor...")
        code, out = run(cmd, cwd=desktop, env=env, check=False, log=logs / f"{name}.log")
        result[name] = "ok" if code == 0 or (name == "typecheck" and only_foreign_type_errors(code, out)) else "failed"
    write_json(logs / "full-test.json", {"package": sha256(pkg / "manifest.json"), "at": now(), **result})
    return result


# ── Turkish summary ───────────────────────────────────────────────────────────

def summary(ctx, tag):
    report_file = ctx.work(tag) / "report.json"
    pkg = packages(ctx).get(tag)
    r = load_json(report_file) if report_file.exists() else {}
    lines = [f"Hermes Desktop {tag} için Türkçe güncelleme özeti", ""]
    status = r.get("status") or ("ready" if pkg else "unknown")
    text = {"ready": "Paket hazır ve doğrulandı. Kurulum için onayınız gerekiyor.",
            "no-desktop-change": "Bu sürüm Desktop'ı değiştirmiyor (yalnızca CLI/Gateway). Yeni Türkçe paket gerekmiyor.",
            "needs-translation": "Çevrilmesi gereken metinler var; paket henüz hazır değil.",
            "patch-conflict": "Desktop yamalarından en az biri bu sürüme uymuyor; elle uyarlanmalı. Hiçbir şey kurulmadı.",
            "unknown": "Bu sürüm henüz hazırlanmadı."}
    lines.append(text[status])
    c = r.get("counts") or (load_json(pkg / "manifest.json").get("counts") if pkg else None)
    if c:
        lines += ["", f"- Aynen korunan çeviri: {c['reused']}", f"- Yeni çevrilen: {c['translated']}",
                  f"- Anahtarı taşınan: {c['renamed']}", f"- Bekleyen: {c['to_translate']}",
                  f"- Bu sürümde kaldırılan: {c['removed']}", f"- İngilizce kalan (teknik sınır): {c['stay_english']}",
                  f"- Korunan elle düzeltmeniz: {c['local_edits_kept']}"]
    for name, state in (r.get("patches") or {}).items():
        lines.append(f"- Yama {name}: " + {"clean": "uyumlu", "merged": "yeni sürüme uyarlandı",
                                           "adapted": "yeni sürüme parça parça uyarlandı",
                                           "upstream": "Hermes'e eklenmiş, artık gerekmiyor"}.get(state, state))
    t = ctx.work(tag) / "full-test.json"
    if t.exists() and pkg:
        d = load_json(t)
        fresh = d["package"] == sha256(pkg / "manifest.json")
        lines.append("- Yalıtılmış derleme: " + (", ".join(f"{k}={d[k]}" for k in ("typecheck", "tests", "build"))
                                                 if fresh else "paket değişti, yeniden çalıştırılmalı"))
        for name, label in (("flaky", "İlk koşuda başarısız, tek başına üç kez geçen sınama"),
                            ("upstream_failures", "Değiştirilmemiş Hermes'te de başarısız olan sınama")):
            lines += [f"- {label}: {x}" for x in (d.get(name) or [] if fresh else [])]
    else:
        lines.append("- Yalıtılmış derleme: çalıştırılmadı")
    return "\n".join(lines)


def dumps(data):
    return json.dumps(data, ensure_ascii=False, indent=1)

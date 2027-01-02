"""A miniature Hermes: an upstream git repository with four releases, a user checkout and a HERMES_HOME."""
import contextlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "scripts"))
from ktalib import approval, builder  # noqa: E402
from ktalib.common import Context, remove_tree, write_json, write_text  # noqa: E402

EN = {"chat.title": "Chats", "chat.count": "{0} chats", "chat.run": "Run `hermes update` now", "menu.open": "Open", "old.name": "Rename me"}
TR = {"chat.title": "Sohbetler", "chat.count": "{0} sohbet", "chat.run": "Şimdi `hermes update` çalıştırın",
      "menu.open": "Aç", "old.name": "Beni yeniden adlandır", "patched.key": "Yamalı metin"}
VIEW = "\n".join(f"line {i}" for i in range(1, 30)) + "\n"

DUMP = """import json,sys
tree,out,rd=sys.argv[1:]
json.dump(json.load(open(tree+'/apps/desktop/en.json',encoding='utf-8')),open(out,'w',encoding='utf-8'))
json.dump({},open(rd,'w'))
"""
BUILD = """import json,os,pathlib,subprocess,sys
if pathlib.Path(__file__).with_name('KTA_TEST_FAIL_BUILD').exists(): sys.exit('build broken')
r=pathlib.Path('release/win-unpacked/resources');r.mkdir(parents=True,exist_ok=True)
head=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()
(r/'install-stamp.json').write_text(json.dumps({'commit':head}))
(r.parent/'Hermes.exe').write_text('app '+head)
"""
UPDATE = """import os,pathlib,subprocess,sys
home,tag=sys.argv[1:]
g=lambda *a:subprocess.check_call(['git','-C',home+'/hermes-agent',*a],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
g('stash','-u');g('checkout','-f',tag)
pathlib.Path(home,'config.yaml').write_text('migrated: true')
import shutil
shutil.rmtree(home+'/skills/demo')  # a skill Hermes itself shipped and dropped: not a loss
if pathlib.Path(__file__).with_name('KTA_TEST_LOSE_PLUGIN').exists():
    shutil.rmtree(home+'/plugins/my-guard')
if pathlib.Path(__file__).with_name('KTA_TEST_CHANGE_CRON').exists():
    p=pathlib.Path(home,'cron/jobs.json');p.write_text(p.read_text().replace('0 9','0 8'))
"""


def g(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, encoding="utf-8").stdout.strip()


def release(repo, tag, en, view=VIEW, extra=None):
    desk = repo / "apps/desktop"
    write_json(desk / "en.json", en)
    write_text(desk / "view.txt", view)
    write_json(repo / "locales/_keys.desktop.json", {"surface": "desktop", "keys": sorted(en)})
    for name, text in (extra or {}).items():
        write_text(repo / name, text)
    write_text(repo / ".gitignore", "release/\n")
    write_text(repo / "scripts/x.txt", "x\n")
    write_text(repo / "apps/shared/x.txt", "x\n")
    g(repo, "add", "-A")
    g(repo, "commit", "-qm", tag)
    g(repo, "tag", tag)


def make_template(root):
    up = root / "upstream"
    up.mkdir(parents=True)
    g(up, "init", "-q")
    for k, v in {"user.name": "t", "user.email": "t@localhost", "core.autocrlf": "false", "uploadpack.allowFilter": "true",
                 "uploadpack.allowAnySHA1InWant": "true"}.items():
        g(up, "config", k, v)
    release(up, "v0.5.0", EN, extra={"skills/demo/bundled/SKILL.md": "shipped by Hermes\n"})
    release(up, "v0.5.1", EN, extra={"gateway/run.py": "print(1)\n", "apps/desktop/a.test.ts": "x\n"})  # CLI/Gateway only
    new = {k: v for k, v in EN.items() if k != "old.name"}
    new.update({"new.name": "Rename me", "menu.open": "Open file", "menu.close": "Close {0}"})
    release(up, "v0.5.2", new, VIEW.replace("line 11\n", "line 11 changed\n"))  # near the patched line: needs a merge
    release(up, "v0.5.3", new, VIEW.replace("line 13\n", "line 13 rewritten upstream\n"))  # on the patched line: conflict

    g(up, "checkout", "-q", "v0.5.2")
    release(up, "v0.5.4", new, VIEW.replace("line 11\n", "line 11 changed\n") + "line 30\n")  # code only, same texts

    # The user's checkout: v0.5.0 with our Turkish patch and a built Desktop.
    home = root / "home"
    home.mkdir()
    subprocess.run(["git", "clone", "-q", "-c", "core.autocrlf=false", str(up), str(home / "hermes-agent")], check=True, capture_output=True)
    co = home / "hermes-agent"
    for k in ("user.name", "user.email"):
        g(co, "config", k, "t@localhost")
    g(co, "checkout", "-q", "v0.5.0")
    write_text(co / "apps/desktop/view.txt", VIEW.replace("line 13\n", "translated line 13\n"))
    write_text(co / "apps/desktop/tr.txt", "Türkçe\n")
    g(co, "add", "-AN")
    patch = g(co, "diff", "--binary", "--full-index", "HEAD") + "\n"
    g(co, "reset", "-q")
    app = co / "apps/desktop/release/win-unpacked"
    write_json(app / "resources/install-stamp.json", {"commit": g(co, "rev-parse", "HEAD")})
    write_text(app / "Hermes.exe", "old app")
    write_text(home / "config.yaml", "original: true\n")
    write_text(home / ".env", "TOKEN=test\n")
    write_text(home / "plugins/my-guard/plugin.yaml", "name: my-guard\n")
    write_text(home / "skills/mine/SKILL.md", "mine\n")
    write_text(home / "skills/demo/bundled/SKILL.md", "shipped by Hermes\n")
    write_json(home / "cron/jobs.json", {"jobs": [{"id": "a", "schedule": "0 9 * * *", "enabled": True}]})
    db = sqlite3.connect(home / "state.db")
    db.execute("create table chats(t)")
    db.execute("insert into chats values('hello')")
    db.commit()
    db.close()

    # Base package for v0.5.0.
    pkg = home / "kayl-turkish/packages/v0.5.0"
    base_tr = {k: v for k, v in TR.items() if k in EN}
    write_text(pkg / "pack/tr.desktop.yaml", "".join(f"{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}\n" for k, v in sorted(base_tr.items())))
    write_json(pkg / "source/en.json", EN)
    write_json(pkg / "source/keys.json", sorted(EN))
    write_json(pkg / "source/extra.json", {})
    write_json(pkg / "source/blocked.json", [])
    write_text(pkg / "patches/0001-view.patch", patch)
    builder.write_manifest(pkg, "v0.5.0", g(up, "rev-parse", "v0.5.0"), len(base_tr))
    (home / "locales").mkdir()
    shutil.copyfile(pkg / "pack/tr.desktop.yaml", home / "locales/tr.desktop.yaml")
    for name, code in (("dump.py", DUMP), ("build.py", BUILD), ("update.py", UPDATE)):
        write_text(root / name, code)


# No test may open a real question on the screen. Tests that do not concern it get a Yes; test_security.py asks for more.
real_confirm = approval.confirm
yes = mock.patch.object(approval, "confirm", lambda question: None)
yes.start()

_template = None


class Sandbox:
    def __init__(self):
        global _template
        if _template is None:
            _template = Path(tempfile.mkdtemp(prefix="kta-tpl-"))
            make_template(_template)
        self.root = Path(tempfile.mkdtemp(prefix="kta-"))
        shutil.copytree(_template, self.root, dirs_exist_ok=True)
        self.home, self.up = self.root / "home", self.root / "upstream"
        self.co, self.state = self.home / "hermes-agent", self.home / "kayl-turkish"
        self.releases("v0.5.0", "v0.5.1", "v0.5.2")
        self.configure()

    def configure(self, target="v0.5.2", **more):
        write_json(self.state / "config.json", {
            "releases": str(self.root / "releases.json"), "repository": self.up.as_uri(), "plugin_releases": "",
            "commands": {"dump_english": [sys.executable, str(self.root / "dump.py")],
                         "desktop_build": [sys.executable, str(self.root / "build.py")],
                         "core_update": [sys.executable, str(self.root / "update.py"), str(self.home), target]}, **more})
        self.ctx = Context(self.home)

    def releases(self, *tags, extra=()):
        write_json(self.root / "releases.json", [{"tag_name": t, "prerelease": False, "draft": False,
                                                  "commit": g(self.up, "rev-parse", t + "^{commit}")} for t in tags] + list(extra))

    @contextlib.contextmanager
    def fault(self, name):
        """Make the stand-in build or update misbehave. A file, because children see no unknown environment variables."""
        flag = self.root / name
        flag.touch()
        try:
            yield
        finally:
            flag.unlink()

    def translate(self, tag, answer):
        path = self.root / "answer.json"
        path.write_text(answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False), encoding="utf-8")
        return builder.import_translations(self.ctx, tag, path)

    def ready(self, tag="v0.5.2"):
        """Package for `tag`, marked as built successfully in isolation."""
        builder.prepare(self.ctx, tag, log=lambda *_: None)
        self.translate(tag, {"menu.open": "Dosya aç", "menu.close": "{0} öğesini kapat"})
        report = builder.prepare(self.ctx, tag, log=lambda *_: None)
        self.mark_tested(tag)
        return report

    def mark_tested(self, tag):
        pkg = builder.packages(self.ctx)[tag]
        write_json(self.ctx.work(tag) / "full-test.json", {"package": builder.sha256(pkg / "manifest.json"), "typecheck": "ok", "tests": "ok", "build": "ok"})

    def close(self):
        remove_tree(self.root)


def cleanup():
    global _template
    if _template:
        remove_tree(_template)
        _template = None


def snapshot(home):
    """Everything the user could lose, for before/after comparison."""
    files = {}
    for p in sorted(Path(home).rglob("*")):
        rel = p.relative_to(home).as_posix()
        if p.is_file() and not rel.startswith(("kayl-turkish/", "hermes-agent/.git/")):
            files[rel] = p.read_bytes()
    files["HEAD"] = g(Path(home) / "hermes-agent", "rev-parse", "HEAD")
    return files

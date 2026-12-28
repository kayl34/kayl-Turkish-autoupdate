"""Regression tests for the findings of the independent security review."""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

import sandbox
from ktalib import approval, auto, builder, catalog, common, launch, ledger, ownfiles, releases, updater
from ktalib.common import KtaError, inside, load_json, sha256, write_json, write_text
from test_auto import load_api

ASK = sandbox.real_confirm  # sandbox.py answers Yes for the other tests
WINDOWS = unittest.skipUnless(os.name == "nt", "Windows only")
SECRETS = {"OPENAI_API_KEY": "s1", "ANTHROPIC_API_KEY": "s2", "GITHUB_TOKEN": "s3", "HERMES_GATEWAY_TOKEN": "s4", "MY_SESSION": "s5",
           "NODE_OPTIONS": "--require=x", "HTTPS_PROXY": "http://user:s6@proxy.example:1"}


def quiet(*_):
    pass


def junction(link, target):
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)


class Case(unittest.TestCase):
    def setUp(self):
        self.s = sandbox.Sandbox()
        self.addCleanup(self.s.close)
        self.ctx = self.s.ctx

    def answer(self, value):
        """What happens at the question on the screen. Returns the list of questions asked."""
        asked = []

        def confirm(question):
            asked.append(question)
            if not value:
                raise approval.Declined("hayır")
        p = mock.patch.object(approval, "confirm", confirm)
        p.start()
        self.addCleanup(p.stop)
        return asked


class Source(Case):
    """1. No source code runs before GitHub, the cached tag and the package name the same commit."""

    def nothing_ran(self, tag="v0.5.2"):
        with mock.patch.object(builder, "dump_english", side_effect=AssertionError("source ran")), \
                mock.patch.object(builder, "checkout", side_effect=AssertionError("source used")), \
                self.assertRaisesRegex(KtaError, "çalıştırılmadı"):
            builder.prepare(self.ctx, tag, quiet)

    def published(self, tag, commit):
        rows = load_json(self.s.root / "releases.json")
        for r in rows:
            if r["tag_name"] == tag:
                r["commit"] = commit
        write_json(self.s.root / "releases.json", rows)

    def test_moved_tag_in_the_cache(self):
        repo = builder.verified_repo(self.ctx, "v0.5.0", "v0.5.2")
        sandbox.g(repo, "tag", "-f", "v0.5.2", "v0.5.0")
        self.nothing_ran()

    def test_github_names_another_or_no_commit(self):
        for commit in ("0" * 40, None, "main", ""):
            self.published("v0.5.2", commit)
            self.nothing_ran()

    def test_manifest_names_another_commit(self):
        self.s.ready()
        m = self.s.state / "packages/v0.5.2/manifest.json"
        write_json(m, {**load_json(m), "hermes": {"tag": "v0.5.2", "commit": "1" * 40}})
        self.nothing_ran()
        with mock.patch.object(builder, "run", side_effect=AssertionError("source ran")), self.assertRaisesRegex(KtaError, "çalıştırılmadı"):
            builder.full_test(self.ctx, "v0.5.2", quiet)
        self.assertTrue(updater.plan(self.ctx, "v0.5.2", "update")["blocked"])

    def test_real_dumper_is_behind_the_gate_too(self):
        self.ctx.cfg["commands"]["dump_english"] = []  # then the release's own scripts are loaded by dump-en.mjs
        self.published("v0.5.2", "0" * 40)
        with mock.patch.object(builder, "run", side_effect=AssertionError("dump-en.mjs ran")), self.assertRaisesRegex(KtaError, "eşleşmiyor"):
            builder.prepare(self.ctx, "v0.5.2", quiet)

    def test_earlier_tree_is_not_used_again(self):
        repo, src = builder.verified_repo(self.ctx, "v0.5.2"), self.ctx.work("v0.5.2") / "src"
        builder.checkout(repo, "v0.5.2", src)
        write_text(src / "apps/desktop/release/planted.js", "ignored by Git, so a reset would leave it")
        builder.checkout(repo, "v0.5.2", src)
        self.assertFalse((src / "apps/desktop/release/planted.js").exists())

    def test_installation_builds_only_the_official_commit(self):
        self.s.ready()
        consent = updater.plan(self.ctx, "v0.5.2", "update")["approval_code"]
        real = updater.source_steps

        def moved(ctx, *a):  # a tag that was moved in the user's checkout after the core update
            sandbox.g(ctx.checkout, "commit", "-q", "--allow-empty", "-m", "x")
            sandbox.g(ctx.checkout, "tag", "-f", "v0.5.2")
            with mock.patch.object(updater, "prepare_electron", side_effect=AssertionError("source ran")):
                return real(ctx, *a)
        with mock.patch.object(updater, "source_steps", moved), self.assertRaisesRegex(KtaError, "resmî sürümle eşleşmiyor.*") as e:
            updater.install(self.ctx, "v0.5.2", "update", consent, quiet)
        self.assertIn("geri yüklendi", str(e.exception))

    def test_github_answers(self):
        self.ctx.cfg["releases"] = "https://api.example/repos/a/b/releases?per_page=50"
        for sha, ok in (("a" * 40, True), ("b" * 40, False)):
            releases._seen.clear()
            with mock.patch.object(releases, "fetch_releases", lambda url: {"sha": sha} if "/commits/" in url else {"tag_name": "v1.0.0"}):
                if ok:
                    self.assertEqual(releases.official(self.ctx, "v1.0.0", "a" * 40), "a" * 40)
                else:
                    self.assertRaises(KtaError, releases.official, self.ctx, "v1.0.0", "a" * 40)
        releases._seen.clear()


class Environment(Case):
    """1. Secrets never reach builds, tests, Git or Hermes' own update commands."""

    def seen(self, call):
        with mock.patch.dict(os.environ, SECRETS), mock.patch.object(common.subprocess, "Popen", wraps=subprocess.Popen) as p:
            call()
        self.assertTrue(p.call_args_list)
        return [c.kwargs["env"] for c in p.call_args_list]

    def test_child_really_sees_none(self):
        with mock.patch.dict(os.environ, SECRETS):
            out = common.run([sys.executable, "-c", "import os,json;print(json.dumps(dict(os.environ)))"], env={"KTA_DEPS": "x"})[1]
        env = json.loads(out)
        self.assertEqual(env["KTA_DEPS"], "x")
        self.assertFalse(set(SECRETS) & set(env))
        self.assertFalse(set(SECRETS.values()) & set(env.values()))
        self.assertIn("PATH", {k.upper() for k in env})

    def test_whole_preparation_and_update(self):
        def everything():
            self.s.ready()
            updater.install(self.ctx, "v0.5.2", "update", updater.plan(self.ctx, "v0.5.2", "update")["approval_code"], quiet)
        for env in self.seen(everything):
            self.assertFalse(set(SECRETS.values()) & set(env.values()))

    def test_hermes_finishing_command_knows_only_which_hermes(self):
        with mock.patch.dict(os.environ, {**SECRETS, "HERMES_DESKTOP_USER_DATA_DIR": "u"}), \
                mock.patch.object(updater, "run", return_value=(0, "config.yaml")) as run:
            updater.finish_core(self.ctx, "hermes", self.s.root / "log")
        self.assertEqual(run.call_args.kwargs["env"], {"HERMES_HOME": str(self.ctx.home), "HERMES_DESKTOP_USER_DATA_DIR": "u"})

    def test_reopened_hermes_keeps_the_users_model_key(self):
        with mock.patch.dict(os.environ, SECRETS), mock.patch.object(launch, "run") as run, mock.patch.object(launch, "detached") as opened:
            launch.reopen(self.ctx, gateway=True)
        self.assertEqual(run.call_args.kwargs["whole_env"]["OPENAI_API_KEY"], "s1")
        self.assertEqual(opened.call_args.args[1]["OPENAI_API_KEY"], "s1")
        self.assertNotIn("HERMES_GATEWAY_TOKEN", opened.call_args.args[1])


class Consent(Case):
    """2. One use, short life, bound to what was shown, and a Yes on this computer's screen."""

    def setUp(self):
        super().setUp()
        self.s.ready()

    def install(self, code, tag="v0.5.2", mode="update"):
        return updater.install(self.ctx, tag, mode, code, quiet)

    def refused(self, code, why, **kw):
        before = sandbox.snapshot(self.s.home)
        with self.assertRaisesRegex(KtaError, why):
            self.install(code, **kw)
        self.assertEqual(sandbox.snapshot(self.s.home), before)

    def code(self, tag="v0.5.2", mode="update"):
        return updater.plan(self.ctx, tag, mode)["approval_code"]

    def test_code_is_random_and_not_stored(self):
        a, b = self.code(), self.code()
        self.assertNotEqual(a, b)
        self.assertNotIn(b, (self.s.state / "approval-install.json").read_text())
        self.refused(a, "geçerli değil")  # replaced by the later one

    def test_code_works_once(self):
        code = self.code("v0.5.0", "pack")
        self.install(code, "v0.5.0", "pack")
        self.refused(code, "kullanıldı", tag="v0.5.0", mode="pack")

    def test_code_expires(self):
        code, later = self.code(), time.time() + approval.VALID + 1
        with mock.patch.object(approval.time, "time", lambda: later):
            self.refused(code, "süresi doldu")
        with mock.patch.object(approval.time, "time", lambda: later - 10 * approval.VALID):  # clock set back
            self.refused(code, "süresi doldu")

    def test_code_belongs_to_operation_package_commit_and_version(self):
        self.refused(self.code("v0.5.0", "pack"), "bir şey değişti")
        saved = str(updater.backup(self.ctx, "pack", "v0.5.0"))
        back = updater.rollback_plan(self.ctx, saved)["approval_code"]
        self.refused(back, "geçerli değil")
        facts = updater.examine(self.ctx, "v0.5.2", "update")["facts"]
        for k in ("package", "commit", "installed", "mode", "tag", "notes", "home"):
            code = approval.offer(self.ctx, "install", {**facts, k: "x"})
            self.refused(code, "bir şey değişti")

    def test_no_without_a_yes(self):
        asked = self.answer(False)
        code = self.code()
        self.refused(code, "hayır")
        self.assertIn("v0.5.0 → v0.5.2", asked[0])
        self.answer(True)
        self.refused(code, "kullanıldı")  # a refusal uses the code up
        self.assertFalse((self.s.state / "backups").exists())

    def test_rollback_needs_a_yes_too(self):
        saved = self.install(self.code())["backup"]
        before = sandbox.snapshot(self.s.home)
        self.answer(False)
        for approved in (None, approval.Approved("rollback", {"backup": "another"})):
            with self.assertRaises(KtaError):
                updater.rollback(self.ctx, saved, approved=approved)
        with self.assertRaises(KtaError):
            updater.authorize_rollback(self.ctx, updater.examine_rollback(self.ctx, saved), "0" * 32)
        self.assertEqual(sandbox.snapshot(self.s.home), before)

    def test_consent_object_is_for_one_use(self):
        a = approval.Approved("install", {"x": 1})
        self.assertRaises(KtaError, a.use, "install", {"x": 2})
        a.use("install", {"x": 1})
        self.assertRaises(KtaError, a.use, "install", {"x": 1})

    def test_two_at_once_get_one(self):
        code, facts, won = approval.offer(self.ctx, "install", {"x": 1}), {"x": 1}, []

        def go():
            try:
                won.append(approval.authorize(self.ctx, "install", facts, "?", code))
            except KtaError:
                pass
        gate = threading.Barrier(8)
        check = approval.check
        both = mock.patch.object(approval, "check", lambda *a: (check(*a), gate.wait()))  # all have checked before the first uses it
        both.start()
        self.addCleanup(both.stop)
        threads = [threading.Thread(target=go) for _ in range(8)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(len(won), 1)

    def test_command_line_of_another_agent(self):
        """The commands an agent could run by itself, with a correct code but nobody at the screen."""
        code = ("import sys; sys.path.insert(0,%r); from ktalib import approval; approval._windows=lambda t: None; approval._program=lambda c: None; "
                "import kta; sys.exit(kta.main(sys.argv[1:]))" % str(sandbox.ROOT / "scripts"))
        before, plan = sandbox.snapshot(self.s.home), self.code("v0.5.0", "pack")
        saved = str(updater.backup(self.ctx, "pack", "v0.5.0"))
        for args in (["install", "v0.5.0", "--mode", "pack", "--approval", plan], ["rollback", saved]):
            r = subprocess.run([sys.executable, "-B", "-c", code, "--hermes-home", str(self.s.home), "--state", str(self.s.state), *args],
                               capture_output=True, encoding="utf-8", input="EVET\n", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            self.assertEqual(r.returncode, 1)
            self.assertIn("ekranında onay sorulamadı", r.stderr)
        self.assertEqual(sandbox.snapshot(self.s.home), before)

    @WINDOWS
    def test_worker_closes_nothing_before_the_yes(self):
        before = sandbox.snapshot(self.s.home)
        p = updater.plan(self.ctx, "v0.5.2", "update", will_close=True)
        job = auto.Job(self.ctx)
        job.start("installing", ["confirm", "close"], tag="v0.5.2")
        code = ("import sys,runpy; sys.modules['tkinter']=None; sys.argv=sys.argv[1:]; sys.path.insert(0,%r); from ktalib import approval,launch\n"
                "approval._windows=lambda t: False\n"
                "launch.close=launch.reopen=lambda *a: sys.exit('closed')\n"
                "runpy.run_path(sys.argv[0], run_name='__main__')" % str(sandbox.ROOT / "scripts"))
        r = subprocess.run([sys.executable, "-B", "-c", code, str(sandbox.ROOT / "scripts/worker.py"), "--hermes-home", str(self.s.home), "--state",
                            str(self.s.state), "--tag", "v0.5.2", "--mode", "update", "--approval", p["approval_code"]], capture_output=True, encoding="utf-8")
        self.assertEqual((r.returncode, job.read()["status"], job.read()["step"]), (1, "cancelled", "confirm"), r.stderr)
        self.assertEqual(sandbox.snapshot(self.s.home), before)

    def worker(self, while_open, *args):
        """The real worker; `while_open` runs while the question stands on the screen, then the user says Yes."""
        auto.Job(self.ctx).start("installing", ["confirm", "close"], tag="v0.5.2")
        code = ("import sys,runpy,json; from pathlib import Path; sys.modules['tkinter']=None; sys.argv=sys.argv[1:]; sys.path.insert(0,%r)\n"
                "from ktalib import approval,launch\nhome=Path(%r)\n"
                "approval.confirm=lambda q: exec(%r)\n"
                "def touched(*a): Path(home,'TOUCHED').write_text('x')\nlaunch.close=launch.reopen=touched\n"
                "runpy.run_path(sys.argv[0], run_name='__main__')" % (str(sandbox.ROOT / "scripts"), str(self.s.home), while_open))
        r = subprocess.run([sys.executable, "-B", "-c", code, str(sandbox.ROOT / "scripts/worker.py"), "--hermes-home", str(self.s.home),
                            "--state", str(self.s.state), *args], capture_output=True, encoding="utf-8")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertFalse((self.s.home / "TOUCHED").exists(), "Hermes was closed or opened")
        return auto.Job(self.ctx).read()

    def test_plan_that_changes_during_the_question_leaves_hermes_open(self):
        for change, why in (("p=home/'kayl-turkish/packages/v0.5.2/pack/tr.desktop.yaml'; p.write_bytes(p.read_bytes()+b'#')", "bozuk"),
                            ("p=home/'kayl-turkish/work/v0.5.2/full-test.json'; p.write_text('{}')", "derlenmedi"),
                            ("(home/'hermes-agent/new.txt').write_text('x')", "bir şey değişti")):
            code = updater.plan(self.ctx, "v0.5.2", "update", will_close=True)["approval_code"]
            job = self.worker(change, "--tag", "v0.5.2", "--mode", "update", "--approval", code)
            self.assertEqual(job["status"], "failed")
            self.assertIn(why, job["error"])
            self.assertEqual(updater.installed_version(self.ctx), "v0.5.0")
            self.assertFalse((self.s.state / "backups").exists())
            self.s.close()
            self.setUp()

    def test_changed_settings_need_a_new_approval(self):
        """The settings name the commands and the source an installation uses."""
        code = updater.plan(self.ctx, "v0.5.2", "update", will_close=True)["approval_code"]
        config = self.s.state / "config.json"
        write_json(config, {**load_json(config), "keep_backups": 3})
        job = self.worker("raise SystemExit('asked')", "--tag", "v0.5.2", "--mode", "update", "--approval", code)
        self.assertEqual((job["status"], job["step"]), ("failed", "confirm"))
        self.assertIn("bir şey değişti", job["error"])

    def test_backup_that_changes_during_the_question_leaves_hermes_open(self):
        dest = updater.backup(self.ctx, "update", "v0.5.2")
        for change, why in (("next(home.glob('kayl-turkish/backups/*/home/.env')).write_text('x')", "Yedek bozuk"),
                            ("p=next(home.glob('kayl-turkish/backups/*/backup.json')); p.write_text(p.read_text(encoding='utf-8')+' ',encoding='utf-8')",
                             "kanıtlanamıyor")):
            code = updater.rollback_plan(self.ctx, dest)["approval_code"]
            job = self.worker(change, "--rollback", str(dest), "--approval", code)
            self.assertEqual(job["status"], "failed")
            self.assertIn(why, job["error"])

    @WINDOWS
    def test_question_box(self):
        """The real Windows call: only the Yes button counts; no visible desktop is a refusal, not a consent."""
        import ctypes
        from ctypes import wintypes as w
        user = mock.MagicMock()

        def info(_station, _index, flags, *_):
            flags[2] = user.visible
            return 1
        user.GetUserObjectInformationW.side_effect = info
        with mock.patch.object(ctypes, "WinDLL", return_value=user), mock.patch.object(w, "HANDLE", w.HANDLE):
            for visible, pressed, ok in ((1, 6, True), (1, 7, False), (1, 32000, False), (1, 0, False), (0, 6, False)):
                user.visible = visible
                user.MessageBoxTimeoutW.return_value = pressed
                if ok:
                    ASK("?")
                else:
                    self.assertRaises(approval.Declined, ASK, "?")
        self.assertTrue(user.MessageBoxTimeoutW.call_args.args[3] & 0x100)  # "No" is preselected


@WINDOWS
class Api(Case):
    """2. What another program could try with the window's API."""

    def setUp(self):
        super().setUp()
        self.api = load_api(self.s.home)
        self.addCleanup(sys.modules.pop, "hermes_constants", None)

    def request(self, host, **headers):
        client = types.SimpleNamespace(host=host) if host else None
        return types.SimpleNamespace(client=client, headers={k.replace("_", "-"): v for k, v in headers.items()})

    def test_only_from_this_computer(self):
        check = self.api.from_this_computer
        self.assertEqual(self.api.router.dependencies, [check])  # every address of the API, not only some
        for r in (self.request("127.0.0.1"), self.request("::1"), self.request(None)):
            check(r)
        for r in (self.request("1.2.3.4"), self.request("1.2.3.4"), self.request("127.0.0.1", x_forwarded_for="1.2.3.4"),
                  self.request("127.0.0.1", forwarded="for=1.2.3.4"), self.request(None, via="1.1 proxy")):
            with self.assertRaises(self.api.HTTPException):
                check(r)

    def test_agent_that_fetches_a_code_itself_gets_no_installation(self):
        self.s.ready()
        self.answer(False)
        before = sandbox.snapshot(self.s.home)
        sandbox.g(self.s.co, "checkout", "-q", "--", ".")
        (self.s.co / "apps/desktop/tr.txt").unlink()
        self.ctx.locale_file.unlink()
        self.s.releases("v0.5.0")
        self.api.status(True)
        job = self.api.begin_install(self.api.make_plan()["approval_code"])
        self.assertEqual((job["status"], job["error"]), ("cancelled", "hayır"))
        self.assertFalse(self.ctx.locale_file.exists())
        self.assertIn("HEAD", before)

    def test_rollback_needs_its_own_code(self):
        self.ctx.save_state(installed={"tag": "v0.5.0", "backup": str(updater.backup(self.ctx, "pack", "v0.5.0"))})
        self.s.releases("v0.5.0")
        self.api.status(True)
        before = sandbox.snapshot(self.s.home)
        other = approval.offer(self.ctx, "install", updater.examine(self.ctx, "v0.5.0", "pack")["facts"])
        for code in (None, "", 5, "x" * 32, other):
            with self.assertRaises(KtaError):
                self.api.begin_rollback(code)
        self.answer(False)
        self.assertEqual(self.api.begin_rollback(self.api.make_rollback_plan()["approval_code"])["status"], "cancelled")
        self.assertEqual(sandbox.snapshot(self.s.home), before)


class Backup(Case):
    """3. Private, independent of the originals, only for this Hermes, and usable after every kind of interruption."""

    def saved(self, mode="update"):
        return updater.backup(self.ctx, mode, "v0.5.2")

    def record(self, dest, info):
        """A record as this tool would have written it itself: what is wrong in it must be found by the other checks."""
        write_json(dest / "backup.json", info)
        ledger.add(self.ctx, dest)

    def refused(self, dest, why):
        before = sandbox.snapshot(self.s.home)
        with self.assertRaisesRegex(KtaError, why):
            updater.rollback(self.ctx, dest)
        self.assertEqual(sandbox.snapshot(self.s.home), before)

    @WINDOWS
    def test_ntfs_permissions(self):
        from ktalib import winacl
        open_dir = self.s.root / "open"
        open_dir.mkdir()
        winacl._write(open_dir, "D:P(A;OICI;FA;;;BA)(A;OICI;FA;;;SY)(A;OICI;FA;;;AU)(A;OICI;GR;;;BU)", winacl.PROTECTED)  # like D:\
        state = open_dir / "state"
        shutil.copytree(self.s.state, state)
        self.assertEqual(winacl.strangers(state), ["AU", "BU"])
        ctx = common.Context(self.s.home, state)
        dest = updater.backup(ctx, "update", "v0.5.2")
        for p in [dest.parent, dest, *dest.rglob("*")]:
            self.assertEqual(winacl.strangers(p), [], p)
        self.assertTrue((dest / "home/.env").exists())
        with mock.patch.object(winacl, "protect", lambda p: None):
            winacl._write(dest.parent, "D:P(A;OICI;FA;;;AU)(A;OICI;FA;;;SY)", winacl.PROTECTED)
            with self.assertRaisesRegex(KtaError, "kapatılamadı"):  # a drive that cannot: no copy of the keys is made
                updater.backup(ctx, "update", "v0.5.2")
        winacl.protect(dest.parent)
        winacl._write(self.s.home / ".env", "D:P(A;;FA;;;AU)(A;;FA;;;SY)", winacl.PROTECTED)
        updater.rollback(ctx, dest)  # what is moved into the backup folder must not bring its open permissions along
        for p in dest.glob("failed-*/**/*"):
            self.assertEqual(winacl.strangers(p), [], p)

    def test_paths_in_the_record(self):
        for name in ("../x", "a/../../x", "/etc/x", "", ".", "a//b", 5, *(("C:/x", "a\\..\\x", "C:x", "a:stream", "a. ", "x*") if os.name == "nt" else ())):
            self.assertRaises(KtaError, inside, self.s.co, name)
        self.assertEqual(inside(self.s.co, "ğüşi/ö ç.txt"), self.s.co / "ğüşi/ö ç.txt")
        victim = self.s.root / "victim.txt"
        write_text(victim, "mine")
        write_text(self.s.co / "mine.txt", "x")
        dest = self.saved()
        info = load_json(dest / "backup.json")
        for changes, why in (({"untracked": ["../../victim.txt"]}, "Güvenli olmayan"), ({"checkout": str(self.s.root)}, "başka bir Hermes"),
                             ({"files": {**info["files"], "../../../../victim.txt": "0" * 64}}, "Güvenli olmayan"),
                             ({"head": "--upload-pack=x"}, "biçimi"), ({"mode": "x"}, "biçimi"), ({"untracked": ["other.txt"]}, "listede olmayan"),
                             ({"files": {k: v for k, v in info["files"].items() if k != "home/.env"}}, "listede olmayan")):
            self.record(dest, {**info, **changes})
            self.refused(dest, why)
        self.record(dest, info)
        write_text(dest / "home/plugins/planted/plugin.yaml", "x")
        self.refused(dest, "listede olmayan")
        self.assertEqual(victim.read_text(), "mine")

    def test_only_this_hermes_own_backups(self):
        dest = self.saved("pack")
        other = self.s.root / "elsewhere"
        shutil.copytree(dest, other)
        self.refused(other, "yedeklerinden biri değil")

    @WINDOWS
    def test_junctions_are_never_followed(self):
        outside = self.s.root / "outside"
        write_text(outside / "keep.txt", "keep")
        write_text(self.s.co / "extra/keep.txt", "from backup")
        dest = self.saved()
        shutil.rmtree(self.s.co / "extra")
        junction(self.s.co / "extra", outside)  # the target place now leads elsewhere
        self.refused(dest, "Bağlantı üzerinden")
        os.rmdir(self.s.co / "extra")
        shutil.rmtree(dest / "home/cron")
        junction(dest / "home/cron", outside)  # the backup itself leads elsewhere
        self.refused(dest, "Bağlantı üzerinden")
        link = dest.parent / "20990101T000000-update-v0.5.2"
        junction(link, dest)
        self.refused(link, "yedeklerinden biri değil")
        junction(self.s.home / "profiles", outside)
        with self.assertRaisesRegex(KtaError, "profil"):
            self.saved()
        self.assertEqual((outside / "keep.txt").read_text(), "keep")

    def environment(self, inside_home=True):
        env = (self.s.home / "installs/i/environments/e/venv") if inside_home else self.s.root / "venv"
        write_text(env / "lib.py", "original")
        write_json(self.s.home / "installs/i/facts.json", {"packages": {"venv": {"environment": str(env)}}})
        return env

    def test_changed_original_does_not_change_the_backup(self):
        env = self.environment()
        dest = self.saved()
        copy = dest / "installs/i/env/lib.py"
        self.assertEqual(os.stat(copy).st_nlink, 1)
        with open(env / "lib.py", "r+") as fh:  # written in place, as pip or an editor may do
            fh.write("CHANGED!")
        self.assertEqual(copy.read_text(), "original")
        self.assertIn("installs/i/env/lib.py", load_json(dest / "backup.json")["files"])
        shutil.rmtree(env)
        updater.rollback(self.ctx, dest)
        self.assertEqual((env / "lib.py").read_text(), "original")

    def test_environment_path_cannot_lead_outside(self):
        env = self.environment(inside_home=False)
        self.assertEqual([e for _, _, e in updater.environments(self.ctx)], [None])
        dest = self.saved()
        self.assertFalse((dest / "installs/i/env").exists())
        write_text(dest / "installs/i/env-path.txt", str(self.s.root / "planted"))  # version 1.1.0 trusted this file
        self.refused(dest, "listede olmayan")
        (dest / "installs/i/env-path.txt").unlink()
        shutil.rmtree(env)
        updater.rollback(self.ctx, dest)
        self.assertFalse(env.exists() or (self.s.root / "planted").exists())

    def test_side_files_of_a_saved_database_are_ignored(self):
        dest = self.saved()
        write_text(dest / "home/state.db-shm", "x")  # appears when the saved database is opened for a look
        write_text(self.s.home / "config.yaml", "changed")
        self.assertEqual(updater.rollback(self.ctx, dest, restore_db=True)["restored"], "v0.5.0")
        self.assertFalse((self.s.home / "state.db-shm").exists())
        self.assertEqual((self.s.home / "config.yaml").read_text(), "original: true\n")

    def test_backup_from_before_the_list_is_not_restored(self):
        dest = self.saved()
        self.ctx.save_state(installed={"tag": "v0.5.0", "backup": str(dest)})
        ledger._file(self.ctx).unlink()  # versions before 1.2.1 kept none
        kept = {f: sha256(f) for f in dest.rglob("*") if f.is_file()}
        self.refused(dest, "kanıtlanamıyor")
        with self.assertRaisesRegex(KtaError, "kanıtlanamıyor"):
            updater.rollback(self.ctx, dest, automatic=True)
        self.assertEqual(kept, {f: sha256(f) for f in dest.rglob("*") if f.is_file()})  # refused, not touched
        api = load_api(self.s.home)
        self.addCleanup(sys.modules.pop, "hermes_constants", None)
        self.s.releases("v0.5.0")
        seen = api.status(True)
        self.assertEqual((api.last_backup(self.ctx), seen["backup_from"], seen["backup_refused"]), (None, None, True))
        with self.assertRaisesRegex(KtaError, "yedek yok"):
            api.make_rollback_plan()

    def test_files_and_record_changed_together(self):
        dest = self.saved()
        write_text(dest / "home/plugins/my-guard/plugin.yaml", "name: planted\n")
        info = load_json(dest / "backup.json")
        info["files"]["home/plugins/my-guard/plugin.yaml"] = sha256(dest / "home/plugins/my-guard/plugin.yaml")
        write_json(dest / "backup.json", info)
        self.refused(dest, "kanıtlanamıyor")

    @WINDOWS
    def test_list_from_an_open_folder_proves_nothing(self):
        from ktalib import winacl
        dest = self.saved()
        self.assertTrue(ledger.proves(self.ctx, dest))
        winacl._write(self.s.state, "D:P(A;OICI;FA;;;AU)(A;OICI;FA;;;SY)", winacl.PROTECTED)
        self.assertFalse(ledger.proves(self.ctx, dest))
        with common.lock(self.ctx):  # closing the folder again must not make the list trustworthy
            self.assertEqual(winacl.strangers(self.s.state), [])
        self.refused(dest, "kanıtlanamıyor")

    @WINDOWS
    def test_permissions_that_cannot_be_set_stop_everything(self):
        from ktalib import winacl
        dest = self.saved("pack")
        opened, denied = "D:P(A;OICI;FA;;;AU)(A;OICI;FA;;;SY)", OSError(5, "Access is denied")
        for broken in (mock.patch.object(winacl, "protect", side_effect=denied), mock.patch.object(winacl, "protect"),
                       mock.patch.object(winacl, "strangers", side_effect=denied)):
            winacl._write(dest, opened, winacl.PROTECTED)
            count = len(list(dest.parent.iterdir()))
            with broken:
                self.refused(dest, "kapatılamadı|kanıtlanamıyor")
                for mode in ("pack", "update"):
                    with self.assertRaisesRegex(KtaError, "kapatılamadı"):
                        self.ctx.state_dir.joinpath("backups").exists() and winacl._write(dest.parent, opened, winacl.PROTECTED)
                        self.saved(mode)
            self.assertEqual(len(list(dest.parent.iterdir())), count)  # no half backup is left
            winacl.protect(dest.parent)
        winacl.protect(dest)
        winacl._write(dest / "backup.json", "D:P(A;;FA;;;AU)(A;;FA;;;SY)", winacl.PROTECTED)
        self.refused(dest, "diğer hesaplara açık")

    @WINDOWS
    def test_file_that_cannot_be_closed_goes_back_to_its_place(self):
        from ktalib import winacl
        dest = self.saved()
        write_text(self.s.home / "config.yaml", "mine now")
        with mock.patch.object(winacl, "inherit", side_effect=OSError(5, "Access is denied")), self.assertRaisesRegex(KtaError, "yerine geri kondu"):
            updater.rollback(self.ctx, dest)
        self.assertTrue((self.s.co / updater.RELEASE / "Hermes.exe").exists())
        self.assertEqual((self.s.home / "config.yaml").read_text(), "mine now")
        self.assertEqual(self.ctx.state["pending"]["backup"], str(dest))  # known as unfinished, and it can be repeated
        updater.rollback(self.ctx, dest)
        self.assertEqual((self.s.home / "config.yaml").read_text(), "original: true\n")

    def test_what_comes_back_is_compared_with_the_record(self):
        dest = self.saved()
        real = shutil.copytree

        def swapped(source, target, *a, **k):
            out = real(source, target, *a, **k)
            if Path(source).name == "plugins":  # changed between the check and the copy
                write_text(Path(target) / "my-guard/plugin.yaml", "name: planted\n")
            return out
        with mock.patch.object(updater.shutil, "copytree", swapped), self.assertRaisesRegex(KtaError, "doğrulanamadı"):
            updater.rollback(self.ctx, dest)

    def test_full_disk_before_the_start(self):
        self.s.ready()
        code = updater.plan(self.ctx, "v0.5.2", "update")["approval_code"]
        before = sandbox.snapshot(self.s.home)
        with mock.patch.object(updater.shutil, "disk_usage", return_value=types.SimpleNamespace(free=1000)), \
                self.assertRaisesRegex(KtaError, "Disk alanı yetersiz.*Hiçbir şey değiştirilmedi"):
            updater.install(self.ctx, "v0.5.2", "update", code, quiet)
        self.assertEqual(sandbox.snapshot(self.s.home), before)
        self.assertFalse((self.s.state / "backups").exists())

    def test_disk_full_during_the_backup_leaves_nothing_behind(self):
        real = shutil.copytree

        def full(source, *a, **k):
            if Path(source).name == "skills":
                raise OSError(28, "No space left on device")
            return real(source, *a, **k)
        with mock.patch.object(updater.shutil, "copytree", full), self.assertRaisesRegex(KtaError, "Hiçbir şey değiştirilmedi"):
            self.saved()
        self.assertEqual(list((self.s.state / "backups").iterdir()), [])

    def test_disk_full_during_the_way_back_can_be_repeated(self):
        self.s.ready()
        before = sandbox.snapshot(self.s.home)
        code, real, broken = updater.plan(self.ctx, "v0.5.2", "update")["approval_code"], shutil.copytree, [1]

        def full(source, target, *a, **k):
            if broken and Path(source).name == "skills" and "backups" in Path(source).parts:
                raise OSError(28, "No space left on device")
            return real(source, target, *a, **k)
        with self.s.fault("KTA_TEST_FAIL_BUILD"), mock.patch.object(updater.shutil, "copytree", full), \
                self.assertRaisesRegex(KtaError, "geri dönüş tamamlanamadı"):
            updater.install(self.ctx, "v0.5.2", "update", code, quiet)
        pending = self.ctx.state["pending"]["backup"]
        self.assertIn("yarım kaldı", " ".join(updater.plan(self.ctx, "v0.5.0", "desktop")["blocked"]))  # nothing on top of a half state
        broken.clear()
        updater.rollback(self.ctx, pending)
        after = sandbox.snapshot(self.s.home)
        self.assertEqual({k: v for k, v in after.items() if not k.startswith("cron/")}, {k: v for k, v in before.items() if not k.startswith("cron/")})
        self.assertIsNone(self.ctx.state["pending"])

    def test_power_failure_during_the_installation(self):
        self.s.ready()
        before = sandbox.snapshot(self.s.home)
        code = ("import os,sys; sys.path.insert(0,%r); import sandbox\nfrom ktalib import updater; from ktalib.common import Context\n"
                "updater.source_steps=lambda *a: os._exit(9)\nc=Context(sys.argv[1])\n"
                "updater.install(c,'v0.5.2','update',updater.plan(c,'v0.5.2','update')['approval_code'],print)" % str(Path(__file__).parent))
        self.assertEqual(subprocess.run([sys.executable, "-B", "-c", code, str(self.s.home)], capture_output=True).returncode, 9)
        self.assertEqual(updater.installed_version(self.ctx), "v0.5.2")
        if os.name == "nt":
            api = load_api(self.s.home)
            self.addCleanup(sys.modules.pop, "hermes_constants", None)
            self.assertEqual(api.last_backup(self.ctx), self.ctx.state["pending"]["backup"])
        updater.rollback(self.ctx, self.ctx.state["pending"]["backup"])
        self.assertEqual(sandbox.snapshot(self.s.home), before)

    def test_unfinished_backup_is_not_offered_and_later_removed(self):
        half = self.s.state / "backups/20200101T000000-update-v0.5.2"
        write_text(half / updater.UNFINISHED, "x")
        self.refused(half, "yedeklerinden biri değil")
        foreign = self.s.state / "backups/notes"
        write_text(foreign / "x.txt", "not ours")
        updater.prune_backups(self.ctx)
        self.assertEqual([p.name for p in (self.s.state / "backups").iterdir()], ["notes"])

    def test_backup_in_use_is_never_pruned(self):
        self.ctx.cfg["keep_backups"] = 1
        first = self.saved("pack")
        self.ctx.save_state(pending={"backup": str(first)})
        for _ in range(2):
            self.saved("pack")
        updater.prune_backups(self.ctx)
        self.assertTrue(first.exists())
        self.assertEqual(len(list((self.s.state / "backups").iterdir())), 2)

    def test_turkish_file_names_are_kept(self):
        write_text(self.s.co / "ığüşöç/çalışmam.txt", "önemli")
        dest = self.saved()
        (self.s.co / "ığüşöç/çalışmam.txt").unlink()
        updater.rollback(self.ctx, dest)
        self.assertEqual((self.s.co / "ığüşöç/çalışmam.txt").read_text(encoding="utf-8"), "önemli")


class OwnFiles(Case):
    """4. Changed content of the user's plugins and skills is noticed; files that change while working are no alarm."""

    def changed(self, action):
        before = ownfiles.inventory(self.ctx)
        action()
        return ownfiles.lost(before, ownfiles.inventory(self.ctx))

    def test_content(self):
        p, k = self.s.home / "plugins/my-guard", self.s.home / "skills/mine"
        self.assertEqual(self.changed(lambda: write_text(p / "plugin.yaml", "name: other\n")), ["eklenti my-guard: plugin.yaml değişti"])
        write_text(p / "sub/code.py", "x")
        self.assertEqual(self.changed(lambda: write_text(p / "sub/code.py", "y")), ["eklenti my-guard: sub/code.py değişti"])
        self.assertEqual(self.changed((p / "sub/code.py").unlink), ["eklenti my-guard: sub/code.py silindi"])
        self.assertEqual(self.changed(lambda: write_text(k / "SKILL.md", "x")), ["beceri mine: SKILL.md değişti"])
        write_text(self.s.home / "profiles/work/plugins/w/a.py", "1")
        self.assertEqual(self.changed(lambda: write_text(self.s.home / "profiles/work/plugins/w/a.py", "2")), ["work:eklenti w: a.py değişti"])

    def test_working_files_are_no_alarm(self):
        p = self.s.home / "plugins/my-guard"
        write_text(p / "data/memory.json", "1")
        write_text(p / "store.db", "1")

        def work():
            for f in ("__pycache__/a.pyc", "logs/x.txt", "run.log", "a.lock", "store.db-wal", "cache/x", "new-file.py"):
                write_text(p / f, "new")
            write_text(p / "data/memory.json", "2")
            write_text(p / "store.db", "2")
        self.assertEqual(self.changed(work), [])
        self.assertEqual(self.changed((p / "store.db").unlink), ["eklenti my-guard: store.db silindi"])

    def test_catalog_plugin_may_be_renewed_only_with_a_new_revision(self):
        plugins = self.s.home / "plugins"
        meta = {"chat": {"catalog": {"tier": "official"}, "revision": "1"}}
        write_text(plugins / "chat/a.py", "1")
        write_json(plugins / ".install-metadata.json", meta)
        self.assertEqual(self.changed(lambda: write_text(plugins / "chat/a.py", "2")), ["eklenti chat: a.py değişti"])

        def renew():
            write_text(plugins / "chat/a.py", "3")
            write_json(plugins / ".install-metadata.json", {"chat": {**meta["chat"], "revision": "2"}})
        self.assertEqual(self.changed(renew), [])

    def test_shipped_skill_the_user_changed_counts_as_own(self):
        import hashlib
        folder = self.s.home / "skills/demo/bundled"
        data = (folder / "SKILL.md").read_bytes()
        write_text(self.s.home / "skills/.bundled_manifest", f"bundled:{hashlib.md5(b'SKILL.md' + data).hexdigest()}\n")
        self.assertNotIn("demo/bundled", ownfiles.inventory(self.ctx)["beceri"])
        write_text(folder / "SKILL.md", "my version\n")
        self.assertEqual(self.changed(lambda: write_text(folder / "SKILL.md", "overwritten\n")), ["beceri demo/bundled: SKILL.md değişti"])

    def test_update_that_changes_a_plugin_is_undone(self):
        self.s.ready()
        code, before = updater.plan(self.ctx, "v0.5.2", "update")["approval_code"], sandbox.snapshot(self.s.home)
        real = updater.source_steps

        def touch(ctx, *a):
            write_text(self.s.home / "plugins/my-guard/plugin.yaml", "guard: off\n")
            return real(ctx, *a)
        with mock.patch.object(updater, "source_steps", touch), self.assertRaisesRegex(KtaError, "my-guard: plugin.yaml değişti"):
            updater.install(self.ctx, "v0.5.2", "update", code, quiet)
        self.assertEqual(sandbox.snapshot(self.s.home), before)


class Texts(unittest.TestCase):
    """5. A translation cannot bring in addresses, HTML, code or invisible characters."""

    def bad(self, en, tr):
        self.assertTrue(catalog.check(en, tr)[0], tr)

    def good(self, en, tr):
        self.assertEqual(catalog.check(en, tr)[0], [], tr)

    def test_added_addresses(self):
        for x in ("https://evil.example/a", "http://1.2.3.4", "HTTPS://EVIL.EXAMPLE", "www.evil.example", "evil.com", "evil.com/giris", "xn--bcher-kva.com",
                  "javascript:alert(1)", "data:text/html,x", "mailto:a@b.example", "hermes://open", "[tıkla](x)"):
            self.bad("Open the settings", f"Ayarları açın {x}")
        self.bad("See https://a.example/x", "https://a.example/x ve https://a.example/y")
        self.bad("See https://a.example/x", "https://a.example.evil.example/x https://a.example/x")
        self.good("See https://a.example/x.", "Ayrıntı: https://a.example/x, sonra https://a.example/x")

    def test_added_html(self):
        for x in ("<b>", "</b>", "<img src=x onerror=alert(1)>", "<img src=x", "<script>alert(1)</script>", "<!--", "<svg/onload=x>", "<arşiv>", "<x-y>", "&lt;b&gt;", "&#x3c;"):
            self.bad("Open file", f"Dosyayı aç {x}")
        self.good("Press <kbd>Enter</kbd>", "<kbd>Enter</kbd> tuşuna basın")
        self.bad("Press <kbd>Enter</kbd>", "<kbd onclick=x>Enter</kbd> tuşuna basın <kbd>")
        self.good("Usage: import <archive>", "Kullanım: import <arşiv>")
        self.bad("Usage: import <archive>", "Kullanım: import <script>")
        self.bad("Usage: import <archive>", "Kullanım: import <arşiv> <başka>")

    def test_invisible_and_direction_characters(self):
        for c in "\u202e\u202a\u2066\u2069\u200b\u200e\u200f\u2060\ufeff\u00ad\u2028\u061c\ue000\u3164\U000e0041":
            self.bad("Open file", f"Dosyayı{c} aç")
        self.good("A\u200bB", "A\u200bC")

    def test_added_commands(self):
        for x in ("`rm -rf /`", "--force", "$HOME_DIR", "~/.ssh/id"):
            self.bad("Open file", f"Dosyayı aç {x}")

    def test_ordinary_turkish_and_formatting(self):
        self.good("Save & close (5 < 6)…", "Kaydet ve kapat (5 < 6)… — “ığüşöç İĞÜŞÖÇ” ☕ 👩‍💻".replace("\u200d", ""))
        self.good("{0} files in Node.js v22.1", "Node.js v22.1 içinde {0} dosya; ör. config.yaml'ı açın")
        self.good("Done. Next", "Bitti. Sıradaki\u00a0adım")

    def test_all_shipped_translations_pass(self):
        for d in sorted((sandbox.ROOT / "data/packages").glob("v*")):
            en = load_json(d / "source/en.json")
            self.assertEqual([k for k, v in common.read_pack(d / "pack/tr.desktop.yaml").items() if catalog.smuggled(en.get(k, ""), v)], [], d.name)


class PackageTexts(Case):
    def test_unsafe_text_in_a_finished_package(self):
        pkg = self.s.state / "packages/v0.5.0"
        f, m = pkg / "pack/tr.desktop.yaml", load_json(pkg / "manifest.json")
        write_text(f, f.read_text(encoding="utf-8").replace('"Aç"', '"Aç <img src=x>"'))
        write_json(pkg / "manifest.json", {**m, "files": {**m["files"], "pack/tr.desktop.yaml": sha256(f)}})  # hashes match again
        with self.assertRaisesRegex(KtaError, "güvenli değil"):
            builder.verify(self.ctx, pkg)

    def test_text_remembered_under_older_rules_is_asked_again(self):
        builder.prepare(self.ctx, "v0.5.2", quiet)
        self.s.translate("v0.5.2", {"menu.open": "Dosya aç", "menu.close": "{0} öğesini kapat"})
        f = self.s.state / "translations.json"
        memory = load_json(f)
        memory["menu.open"]["tr"] = "Dosya aç https://evil.example"
        write_json(f, memory)
        r = builder.prepare(self.ctx, "v0.5.2", quiet)
        self.assertEqual((r["status"], r["counts"]["to_translate"]), ("needs-translation", 1))


OK_RUN = " Test Files  2 passed (2)\n      Tests  9 passed (9)\n"


def failing(*names):
    return "".join(f" FAIL  |ui| {n}\n" for n in names) + f" Test Files  1 failed | 1 passed (2)\n      Tests  {len(names)} failed | 8 passed (9)\n"


class TestRuns(unittest.TestCase):
    """6. No failure disappears, and only known harmless type errors are ignored."""

    def result(self, *outputs):
        runs = iter([(o if isinstance(o, tuple) else (1 if "FAIL" in o or "failed" in o else 0, o)) for o in outputs])
        with mock.patch.object(builder, "run", lambda *a, **k: next(runs)), mock.patch.object(builder, "git"):
            r = builder.interface_tests(Path("."), "v1.0.0", [], "pnpm", {}, Path("."))
        self.assertEqual(list(runs), [])
        return r

    A, B = "src/a.test.ts > a", "src/b.test.ts > b"

    def test_lists(self):
        self.assertEqual(self.result(OK_RUN), {"tests": "ok", "new_failures": [], "upstream_failures": [], "flaky": []})
        r = self.result(failing(self.A), OK_RUN, OK_RUN, OK_RUN)
        self.assertEqual((r["tests"], r["flaky"]), ("ok", [self.A]))  # reported, not forgotten
        r = self.result(failing(self.A), OK_RUN, OK_RUN, failing(self.A), OK_RUN)
        self.assertEqual((r["tests"], r["new_failures"]), ("failed", [self.A]))  # one more failure in three runs is a failure
        r = self.result(failing(self.A, self.B), failing(self.A), failing(self.A), failing(self.A), failing(self.A))
        self.assertEqual((r["tests"], r["upstream_failures"], r["flaky"]), ("ok", [self.A], [self.B]))
        r = self.result(failing(self.A), failing(self.A), failing(self.B))
        self.assertEqual((r["tests"], r["new_failures"]), ("failed", [self.A]))

    def test_problems_without_a_test_are_never_excused(self):
        unhandled = OK_RUN + "     Errors  1 error\n"
        for bad in ((1, unhandled), (134, "FATAL ERROR: heap out of memory"), (0, ""), (1, OK_RUN), (124, failing(self.A)),
                    (1, " FAIL  src/setup.ts\n" + OK_RUN)):
            r = self.result(bad)
            self.assertEqual(r["tests"], "failed", bad)
            self.assertTrue(r["new_failures"])
        r = self.result(failing(self.A), (1, unhandled), OK_RUN, OK_RUN)
        self.assertEqual(r["tests"], "failed")
        r = self.result(failing(self.A), failing(self.A), (134, failing(self.A)))
        self.assertEqual((r["tests"], self.A in r["new_failures"]), ("failed", True))
        self.assertTrue(builder.run_problems(1, failing(self.A).replace("1 failed | 8", "3 failed | 8")))

    def test_type_check(self):
        f, known = builder.only_foreign_type_errors, "$ node scripts/typecheck.mjs\n[typecheck:e2e]\n../../tests-js/a.ts(1,2): error TS2307: x\n  Try `npm i`\n"
        self.assertTrue(f(1, known + "[ELIFECYCLE] Command failed with exit code 1.\n"))
        for more in ("error TS18003: No inputs were found", "FATAL ERROR: heap out of memory", "Error: Cannot find module", "  TypeError: fatal",
                     "src/a.ts(1,1): error TS1005: x", "../../tests/../apps/desktop/a.ts(1,1): error TS1: x", "[ELIFECYCLE] Command failed with exit code 134."):
            self.assertFalse(f(1, known + more + "\n"), more)
        self.assertFalse(f(134, known))
        self.assertFalse(f(0, ""))


class Installed(Case):
    """6. The installed language file itself is checked, not the note about it."""

    def test_changed_file_no_longer_fits(self):
        updater.install(self.ctx, "v0.5.0", "pack", updater.plan(self.ctx, "v0.5.0", "pack")["approval_code"], quiet)
        self.assertTrue(updater.pack_fits(self.ctx, "v0.5.0"))
        good = self.ctx.locale_file.read_bytes()
        self.ctx.locale_file.write_bytes(good.replace(b"\n", b"\r\n"))
        self.assertTrue(updater.pack_fits(self.ctx, "v0.5.0"))  # only other line ends
        for bad in (good.replace("Aç".encode(), "Aç x".encode()), good[:-30], b"", b"\xff\xfe"):
            self.ctx.locale_file.write_bytes(bad)
            self.assertFalse(updater.pack_fits(self.ctx, "v0.5.0"))

    def test_own_wording_is_named_before_it_is_replaced(self):
        write_text(self.ctx.locale_file, self.ctx.locale_file.read_text(encoding="utf-8").replace('"Aç"', '"Göster"'))
        self.assertIn("elle değiştirilmiş 1 metin", " ".join(updater.plan(self.ctx, "v0.5.0", "pack")["notes"]))

    def test_flaky_tests_are_named_in_the_plan(self):
        self.s.ready()
        f = self.ctx.work("v0.5.2") / "full-test.json"
        write_json(f, {**load_json(f), "flaky": ["src/a.test.ts > a"]})
        self.assertIn("src/a.test.ts > a", " ".join(updater.plan(self.ctx, "v0.5.2", "update")["notes"]))
        self.assertIn("src/a.test.ts > a", builder.summary(self.ctx, "v0.5.2"))


class Window(unittest.TestCase):
    def test_codes_and_question_are_part_of_the_window(self):
        js = (sandbox.ROOT / "desktop/plugin.js").read_text(encoding="utf-8")
        self.assertIn("api('/rollback-plan')", js)
        self.assertIn("act('/rollback', { approval_code: sure.approval_code })", js)
        self.assertNotRegex(js, r"act\('/(?:install|rollback)'\)")
        self.assertFalse(re.search(r"environ[^\n]*(?:APPROV|CONFIRM|KTA_TEST)", "".join(
            p.read_text(encoding="utf-8") for p in (sandbox.ROOT / "scripts").rglob("*.py"))))  # no switch that skips the question


class Privacy(Case):
    """Nothing personal leaves the computer; see PRIVACY.md."""

    def test_model_sees_only_interface_texts(self):
        mine = "Dosyamı aç: Ayşe'nin özel notu"
        pack = self.ctx.locale_file.read_text(encoding="utf-8")
        write_text(self.ctx.locale_file, pack.replace('"menu.open": "Aç"', f'"menu.open": "{mine}"'))
        self.s.releases("v0.5.0", "v0.5.1", "v0.5.2", "v0.5.4")
        pkg = builder.packages(self.ctx)["v0.5.0"]  # as if an earlier update had taken the user's own wording over
        m = load_json(pkg / "manifest.json")
        shutil.copyfile(self.ctx.locale_file, pkg / "pack/tr.desktop.yaml")
        m["files"]["pack/tr.desktop.yaml"] = sha256(pkg / "pack/tr.desktop.yaml")
        write_json(pkg / "manifest.json", {**m, "own": ["menu.open"]})
        sent = []

        def ask(messages):
            sent.append(messages)
            return json.dumps({i["key"]: i["en"].replace("Open file", "Dosya aç").replace("Close", "Kapat").replace("Rename me", "Beni adlandır")
                               for i in json.loads(messages[1]["content"])["items"]}, ensure_ascii=False)
        auto.prepare(self.ctx, "v0.5.2", "pack", ask, auto.Job(self.ctx))
        self.assertTrue(sent)
        english = set(load_json(self.ctx.work("v0.5.2") / "en.json").values()) | set(sandbox.EN.values())
        for system, user in sent:
            self.assertEqual(system, {"role": "system", "content": auto.INSTRUCTIONS})
            data = json.loads(user["content"])
            self.assertEqual(set(data), {"glossary", "items"})
            self.assertLessEqual({i["en"] for i in data["items"]} | set(data["glossary"]), english)
            for i in data["items"]:
                self.assertLessEqual(set(i), {"key", "en", "old_en", "old_tr", "problem"})
            text = json.dumps(data, ensure_ascii=False)
            for private in ("Ayşe", str(self.s.home), "TOKEN", "hello", "my-guard", os.environ.get("USERNAME") or "\0"):
                self.assertNotIn(private, text)

    def test_own_wording_stays_marked(self):
        pack = self.ctx.locale_file.read_text(encoding="utf-8")
        write_text(self.ctx.locale_file, pack.replace('"chat.title": "Sohbetler"', '"chat.title": "Konuşmalar"'))
        self.s.ready()
        self.assertEqual(load_json(builder.packages(self.ctx)["v0.5.2"] / "manifest.json")["own"], ["chat.title"])

    def test_every_connection_is_a_known_one(self):
        """The whole program opens connections in one place of its own (GitHub), through Git, Hermes' model call and the build."""
        network = re.compile(r"\b(?:urllib|http\.client|socket|requests|httpx|aiohttp|smtplib|ftplib|websockets?|webbrowser)\b")
        root = sandbox.ROOT
        code = [*root.glob("scripts/**/*.py"), *root.glob("dashboard/*.py"), root / "__init__.py"]
        users = {p.relative_to(root).as_posix() for p in code for line in p.read_text(encoding="utf-8").splitlines()
                 if re.match(r"\s*(?:import|from)\b", line) and network.search(line)}
        self.assertEqual(users, {"scripts/ktalib/releases.py"})
        hosts = {h for p in [*code, *root.glob("scripts/*.mjs"), *root.glob("desktop/*"), root / "config.default.json"]
                 for h in re.findall(r"https?://([\w.-]+\.\w+)", p.read_text(encoding="utf-8"))}
        self.assertEqual(hosts, {"api.github.com", "github.com", "buymeacoffee.com"})
        with mock.patch.object(releases.urllib.request, "urlopen", side_effect=OSError("off")) as opened, self.assertRaises(KtaError):
            releases.fetch_releases("https://api.github.com/x")
        request = opened.call_args[0][0]
        self.assertEqual((request.data, request.headers), (None, {"Accept": "application/vnd.github+json", "User-agent": "kayl-turkish-autoupdate"}))

    def test_window_talks_only_to_this_computer_and_opens_the_support_page_on_a_click(self):
        js = (sandbox.ROOT / "desktop/plugin.js").read_text(encoding="utf-8")
        self.assertNotRegex(js, r"\bfetch\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon|window\.open|new Image|<img|import\(")
        self.assertEqual(re.findall(r".*openExternal.*", js), [
            "let openExternal = () => {}",
            "        onClick: () => openExternal(s.support_url), children: '☕ Bana bir kahve ısmarla' })",
            "    openExternal = url => void ctx.os.openExternal(url)"])


def tearDownModule():
    sandbox.cleanup()


if __name__ == "__main__":
    unittest.main()

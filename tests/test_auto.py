"""One-click preparation, the plugin backend's rules, and the independent updater's order of steps."""
import json
import os
import re
import subprocess
import sys
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

import sandbox
from ktalib import auto, builder, common, launch, updater
from ktalib.common import KtaError, load_json, read_pack, write_json, write_text

GOOD = {"menu.open": "Dosya aç", "menu.close": "{0} öğesini kapat"}


def model(answers):
    """A stand-in for the user's model that answers from a table and records what it was asked."""
    def ask(messages):
        data = json.loads(messages[1]["content"])
        ask.calls.append(data)
        source = answers[min(len(ask.calls), len(answers)) - 1]
        return source if isinstance(source, str) else "```json\n" + json.dumps({i["key"]: source.get(i["key"]) for i in data["items"]
                                                                                 if i["key"] in source}, ensure_ascii=False) + "\n```"
    ask.calls = []
    return ask


class Auto(unittest.TestCase):
    def setUp(self):
        self.s = sandbox.Sandbox()
        self.addCleanup(self.s.close)
        self.ctx, self.job = self.s.ctx, auto.Job(self.s.ctx)
        tested = mock.patch.object(builder, "full_test", lambda ctx, tag, log=None: self.s.mark_tested(tag) or
                                   {"typecheck": "ok", "tests": "ok", "build": "ok"})
        tested.start()
        self.addCleanup(tested.stop)

    def prepare(self, ask, tag="v0.5.2"):
        auto.prepare(self.ctx, tag, "update", ask, self.job)
        return self.job.read()

    def test_prepare_stops_at_approval_and_changes_nothing(self):
        before = sandbox.snapshot(self.s.home)
        ask = model([GOOD])
        self.assertEqual(self.prepare(ask)["status"], "approval")
        self.assertEqual({i["key"] for i in ask.calls[0]["items"]}, set(GOOD))  # only new and changed texts are asked
        self.assertEqual(ask.calls[0]["items"][1]["old_tr"], "Aç")
        self.assertEqual(sandbox.snapshot(self.s.home), before)
        pack = read_pack(builder.packages(self.ctx)["v0.5.2"] / "pack/tr.desktop.yaml")
        self.assertEqual(pack["chat.title"], "Sohbetler")
        self.assertEqual(pack["new.name"], "Beni yeniden adlandır")

    def test_wrong_answers_are_asked_again_with_the_reason(self):
        ask = model(["sorry, no JSON", {"menu.open": "Dosya aç", "menu.close": "Kapat"}, GOOD])
        self.assertEqual(self.prepare(ask)["status"], "approval")
        self.assertEqual([i["key"] for i in ask.calls[2]["items"]], ["menu.close"])
        self.assertIn("{0}", ask.calls[2]["items"][0]["problem"])

    def test_hopeless_model_fails_but_keeps_good_translations(self):
        ask = model([{"menu.open": "Dosya aç", "menu.close": "Kapat"}])
        j = self.prepare(ask)
        self.assertEqual((j["status"], len(ask.calls)), ("failed", auto.ROUNDS))
        self.assertNotIn("v0.5.2", builder.packages(self.ctx))
        again = model([GOOD])
        self.assertEqual(self.prepare(again)["status"], "approval")
        self.assertEqual([i["key"] for i in again.calls[0]["items"]], ["menu.close"])

    def test_model_error_and_cancel(self):
        def broken(_):
            raise RuntimeError("no provider")
        self.assertIn("no provider", self.prepare(broken)["error"])

        def stop(_):
            self.job.cancel.set()
            return "{}"
        self.assertEqual(self.prepare(stop)["status"], "cancelled")

    def test_stop_ends_a_long_step_with_everything_it_started(self):
        mark = self.ctx.state_dir / "still-running"
        child = f"import time,pathlib; time.sleep(6); pathlib.Path({str(mark)!r}).write_text('x')"
        code = f"import subprocess,sys,time; subprocess.Popen([sys.executable,'-c',{child!r}]); time.sleep(60)"

        def long_build(ctx, tag, log=print):
            threading.Timer(1.5, self.job.cancel.set).start()
            common.run([sys.executable, "-c", code])

        started = time.monotonic()
        with mock.patch.object(builder, "full_test", long_build):
            r = self.prepare(model([GOOD]))
        self.assertEqual(r["status"], "cancelled")
        self.assertLess(time.monotonic() - started, 40)
        time.sleep(7)
        self.assertFalse(mark.exists())
        self.assertEqual(common.run([sys.executable, "-c", "import time; time.sleep(30)"], check=False, timeout=1)[0], 124)

    def test_failed_isolated_build_is_never_offered(self):
        with mock.patch.object(builder, "full_test", lambda *a, **k: {"typecheck": "ok", "tests": "ok", "build": "failed"}):
            self.assertEqual(self.prepare(model([GOOD]))["status"], "failed")
        self.assertEqual(auto.decide(self.ctx)["action"], "prepare")

    @unittest.skipUnless(os.name == "nt", "version changes are offered on Windows only")
    def test_decide(self):
        d = auto.decide(self.ctx)
        self.assertEqual((d["action"], d["target"], d["mode"]), ("prepare", "v0.5.2", "update"))
        self.prepare(model([GOOD]))
        self.assertEqual(auto.decide(self.ctx, online=False)["action"], "approve")
        self.s.releases("v0.5.0", extra=[{"tag_name": "v0.6.0", "prerelease": True}, {"tag_name": "v0.6.0-rc.1"}])
        self.assertEqual(auto.decide(self.ctx)["action"], "none")
        write_text(self.s.home / "guard/bin/updateguard.sh", "")  # another guard owns the version: only the pack is ours
        self.s.releases("v0.5.0", "v0.5.2")
        self.assertEqual(auto.decide(self.ctx)["action"], "external")
        self.ctx.locale_file.unlink()
        self.ctx.save_state(installed=None)
        d = auto.decide(self.ctx)
        self.assertEqual(d["target"], "v0.5.0")

    def test_plan_for_a_running_hermes_has_the_same_code(self):
        self.prepare(model([GOOD]))
        with mock.patch.object(updater, "hermes_running", lambda ctx: [1]):
            self.assertTrue(updater.plan(self.ctx, "v0.5.2", "update")["blocked"])
            p = updater.plan(self.ctx, "v0.5.2", "update", will_close=True)
        self.assertEqual(p["facts"], updater.examine(self.ctx, "v0.5.2", "update")["facts"])  # the approval still fits once it is closed
        updater.install(self.ctx, "v0.5.2", "update", p["approval_code"], lambda *_: None)


def load_api(home):
    """The plugin backend with stand-ins for FastAPI and Hermes."""
    fastapi, constants = types.ModuleType("fastapi"), types.ModuleType("hermes_constants")

    class Router:
        def __init__(self, dependencies=()):
            self.dependencies = dependencies

        def get(self, *_):
            return lambda f: f
        post = get

    class HTTPException(Exception):
        pass
    fastapi.APIRouter, fastapi.HTTPException, fastapi.Body = Router, HTTPException, lambda *a: None
    fastapi.Depends, fastapi.Request = lambda f: f, object
    constants.get_hermes_home = lambda: home
    spec = {"__name__": "api", "__file__": str(sandbox.ROOT / "dashboard/plugin_api.py")}
    with mock.patch.dict(sys.modules, fastapi=fastapi, hermes_constants=constants):
        exec(compile((sandbox.ROOT / "dashboard/plugin_api.py").read_text(encoding="utf-8"), "plugin_api.py", "exec"), spec)
    sys.modules["hermes_constants"] = constants
    return types.SimpleNamespace(**spec)


@unittest.skipUnless(os.name == "nt", "version changes are offered on Windows only")
class Backend(unittest.TestCase):
    def setUp(self):
        self.s = sandbox.Sandbox()
        self.addCleanup(self.s.close)
        self.ctx, self.api = self.s.ctx, load_api(self.s.home)
        self.addCleanup(sys.modules.pop, "hermes_constants", None)

    def test_install_needs_the_shown_approval(self):
        self.s.ready()
        self.api.status(True)
        plan = self.api.make_plan()
        with mock.patch.object(launch, "start", lambda *a: self.fail("started without approval")):
            for code in (None, "", "yes", plan["approval_code"][::-1]):
                with self.assertRaises(KtaError):
                    self.api.begin_install(code)
        with mock.patch.object(launch, "start", lambda ctx, *args: started.append(args) or os.getppid()):
            started = []
            self.assertEqual(self.api.begin_install(plan["approval_code"])["status"], "installing")
            self.assertEqual(started, [("--tag", "v0.5.2", "--mode", "update", "--approval", plan["approval_code"])])
            with self.assertRaises(KtaError):  # one job at a time
                self.api.begin_install(plan["approval_code"])

    def test_pack_install_and_rollback_from_the_window(self):
        self.ctx.locale_file.unlink()
        self.s.releases("v0.5.0")
        self.assertEqual(self.api.status(True)["mode"], "desktop")  # this Hermes has the source patches: they are kept
        sandbox.g(self.s.co, "checkout", "-q", "--", ".")
        (self.s.co / "apps/desktop/tr.txt").unlink()  # an ordinary Hermes
        self.assertEqual({k: self.api.status(True)[k] for k in ("action", "mode")}, {"action": "approve", "mode": "pack"})
        self.assertEqual(self.api.begin_install(self.api.make_plan()["approval_code"])["status"], "done")
        s = self.api.status(False)
        self.assertEqual((s["action"], s["pack"]), ("none", "v0.5.0"))
        self.assertEqual(self.api.begin_rollback(self.api.make_rollback_plan()["approval_code"])["status"], "rolled-back")
        self.assertFalse(self.ctx.locale_file.exists())

    def test_cut_off_installation_offers_its_backup(self):
        self.s.ready()
        job = auto.Job(self.ctx)
        job.start("installing", ["close"], tag="v0.5.2")
        saved = updater.backup(self.ctx, "update", "v0.5.2")
        job.write()
        write_json(job.path, {**job.read(), "pid": 999999, "at": 0})
        self.assertEqual(self.api.job_state(self.ctx)["status"], "interrupted")
        self.assertEqual(self.api.last_backup(self.ctx), str(saved))

    def test_support_link_is_off_until_a_real_https_address_is_set(self):
        for url, shown in (("", ""), ("javascript:alert(1)", ""), ("http://a.example", ""), ("https://a.example/x", "https://a.example/x")):
            self.ctx.cfg["support_url"] = url
            self.assertEqual(self.api.support_url(self.ctx), shown)

    def test_profile_uses_the_computers_installation(self):
        write_text(self.s.home / "profiles/work/config.yaml", "")
        sys.modules["hermes_constants"].get_hermes_home = lambda: self.s.home / "profiles/work"
        api = load_api(self.s.home / "profiles/work")
        self.assertEqual(api.context().home, self.ctx.home)


@unittest.skipUnless(os.name == "nt", "Windows updater")
class Worker(unittest.TestCase):
    def setUp(self):
        self.s = sandbox.Sandbox()
        self.addCleanup(self.s.close)
        self.ctx = self.s.ctx
        self.s.ready()

    def run_worker(self, *args, answer="None"):
        """The real worker as its own process, with Tk switched off and the question on the screen answered."""
        code = ("import sys,runpy; sys.modules['tkinter']=None; sys.argv=sys.argv[1:]; "
                f"sys.path.insert(0,{str(sandbox.ROOT / 'scripts')!r}); from ktalib import approval; approval.confirm=lambda q: {answer}; "
                "runpy.run_path(sys.argv[0], run_name='__main__')")
        return subprocess.run([sys.executable, "-B", "-c", code, str(sandbox.ROOT / "scripts/worker.py"), "--hermes-home", str(self.s.home),
                               "--state", str(self.s.state), *args], capture_output=True, encoding="utf-8")

    def approve(self):
        return updater.plan(self.ctx, "v0.5.2", "update", will_close=True)["approval_code"]

    def test_update_failure_and_rollback(self):
        before = sandbox.snapshot(self.s.home)
        job = auto.Job(self.ctx)
        job.start("installing", ["close"], tag="v0.5.2")
        with self.s.fault("KTA_TEST_FAIL_BUILD"):
            r = self.run_worker("--tag", "v0.5.2", "--mode", "update", "--approval", self.approve())
        self.assertEqual((r.returncode, job.read()["status"]), (1, "failed"), r.stderr)
        self.assertIn("önceki çalışan sürüm geri yüklendi", job.read()["error"])
        self.assertEqual(sandbox.snapshot(self.s.home), before)
        r = self.run_worker("--tag", "v0.5.2", "--mode", "update", "--approval", self.approve())
        self.assertEqual((r.returncode, job.read()["status"]), (0, "done"), r.stderr)
        self.assertEqual(updater.installed_version(self.ctx), "v0.5.2")
        r = self.run_worker("--rollback", job.read()["backup"], "--approval",
                            updater.rollback_plan(self.ctx, job.read()["backup"])["approval_code"])
        self.assertEqual((r.returncode, job.read()["status"]), (0, "rolled-back"), r.stderr)
        self.assertEqual(updater.installed_version(self.ctx), "v0.5.0")

    def test_wrong_approval_changes_nothing(self):
        before = sandbox.snapshot(self.s.home)
        auto.Job(self.ctx).start("installing", ["close"], tag="v0.5.2")
        self.assertEqual(self.run_worker("--tag", "v0.5.2", "--mode", "update", "--approval", "00000000").returncode, 1)
        self.assertEqual(sandbox.snapshot(self.s.home), before)

    def test_environment_and_private_copy(self):
        with mock.patch.dict(os.environ, HERMES_GATEWAY_TOKEN="x", HERMES_DESKTOP_USER_DATA_DIR="u", PYTHONPATH="p"):
            env = launch.clean_env(self.ctx)
        self.assertNotIn("HERMES_GATEWAY_TOKEN", env)
        self.assertNotIn("PYTHONPATH", env)
        self.assertEqual((env["HERMES_HOME"], env["HERMES_DESKTOP_USER_DATA_DIR"]), (str(self.ctx.home), "u"))
        python, skill = launch.runner(self.ctx)
        self.assertTrue(str(python).startswith(str(self.ctx.state_dir)))
        out = subprocess.run([str(python), "-c", "import sqlite3,ssl,json,tkinter;print('ok')"], capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), "ok", out.stderr)
        self.assertTrue((skill / "scripts/worker.py").exists())


class DesktopHalf(unittest.TestCase):
    def test_imports_and_files(self):
        js = (sandbox.ROOT / "desktop/plugin.js").read_text(encoding="utf-8")
        self.assertEqual(set(re.findall(r"from '([^']+)'", js)), {"react", "react/jsx-runtime", "@hermes/plugin-sdk"})
        js = re.sub(r"function Flag\(\) \{.*?\n\}\n", "", js, flags=re.S)
        self.assertNotRegex(js, r"#[0-9a-fA-F]{3,8}\b|rgba?\(")  # theme colours only
        self.assertIn("connectionId: 'local'", js)
        self.assertEqual(load_json(sandbox.ROOT / "dashboard/manifest.json")["name"], "kayl-turkish-autoupdate")
        self.assertEqual(load_json(sandbox.ROOT / "config.default.json")["support_url"], "https://buymeacoffee.com/firstmoon")


def tearDownModule():
    sandbox.cleanup()


if __name__ == "__main__":
    unittest.main()

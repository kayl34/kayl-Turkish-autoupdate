"""Approval, installation, verification, backup and rollback."""
import os
import sqlite3
import unittest
from unittest import mock

import sandbox
from ktalib import builder, updater
from ktalib.common import KtaError, load_json, read_pack, write_json, write_text


def quiet(*_):
    pass


class Updater(unittest.TestCase):
    def setUp(self):
        self.s = sandbox.Sandbox()
        self.addCleanup(self.s.close)
        self.ctx = self.s.ctx

    def approve(self, tag, mode):
        p = updater.plan(self.ctx, tag, mode)
        self.assertEqual(p["blocked"], [])
        return p["approval_code"]

    def test_nothing_without_approval(self):
        self.s.ready()
        before = sandbox.snapshot(self.s.home)
        pack_code = self.approve("v0.5.0", "pack")
        for code in ("", "evet", pack_code):  # an approval for another package/mode does not count either
            with self.assertRaises(KtaError):
                updater.install(self.ctx, "v0.5.2", "update", code, quiet)
        self.assertEqual(sandbox.snapshot(self.s.home), before)
        self.assertFalse((self.s.state / "backups").exists())

    def test_built_in_texts_after_hermes_own_update(self):
        """Hermes' updater puts its source back but leaves the file our patch had added; the same patch must go in again."""
        co = self.s.co
        sandbox.g(co, "checkout", "-q", "--", ".")
        mine = co / "apps/desktop/mine.txt"
        mine.write_text("my own", encoding="utf-8")
        self.assertEqual(updater.leftovers(self.ctx), ["apps/desktop/tr.txt"])
        self.assertTrue(updater.sources_english(self.ctx, "v0.5.0"))
        self.s.ready()
        write_json(self.ctx.work("v0.5.0") / "full-test.json", {"package": builder.sha256(builder.packages(self.ctx)["v0.5.0"] / "manifest.json"),
                                                                 "typecheck": "ok", "tests": "ok", "build": "ok"})
        p = updater.plan(self.ctx, "v0.5.0", "desktop")
        self.assertEqual(p["blocked"], [])
        self.assertNotIn("tr.txt", " ".join(p["notes"]))
        self.assertIn("mine.txt", " ".join(p["notes"]))

        def sources():
            return {f.relative_to(co).as_posix(): f.read_bytes() for f in (co / "apps").rglob("*") if f.is_file()}
        before = sources()
        r = updater.install(self.ctx, "v0.5.0", "desktop", p["approval_code"], quiet)
        self.assertEqual(r["checks"]["desktop"], "ok")
        self.assertIn("translated line 13", (co / "apps/desktop/view.txt").read_text(encoding="utf-8"))
        self.assertEqual(mine.read_text(encoding="utf-8"), "my own")
        self.assertFalse(updater.sources_english(self.ctx, "v0.5.0"))
        updater.rollback(self.ctx, r["backup"])
        self.assertEqual(sources(), before)

    def test_a_corrected_package_for_the_same_hermes(self):
        """A newer plugin brings other patches for the installed version: the ones in the source are still known as ours."""
        view = self.s.co / "apps/desktop/view.txt"

        def install():
            pkg = builder.packages(self.ctx)["v0.5.0"]
            write_json(self.ctx.work("v0.5.0") / "full-test.json", {"package": builder.sha256(pkg / "manifest.json"), "typecheck": "ok", "tests": "ok", "build": "ok"})
            p = updater.plan(self.ctx, "v0.5.0", "desktop")
            self.assertEqual(p["blocked"], [])
            self.assertNotIn("view.txt", " ".join(p["notes"]))
            return updater.install(self.ctx, "v0.5.0", "desktop", p["approval_code"], quiet)
        install()
        new = builder.packages(self.ctx)["v0.5.0"]  # replaced in place: the old package is gone with the old plugin
        m = load_json(new / "manifest.json")
        (new / "manifest.json").unlink()
        for f in (new / "patches").glob("*.patch"):
            write_text(f, f.read_text(encoding="utf-8").replace("translated line 13", "corrected line 13"))
        builder.write_manifest(new, "v0.5.0", m["hermes"]["commit"], m["keys"])
        self.assertTrue(updater.sources_english(self.ctx, "v0.5.0"))
        r = install()
        self.assertIn("corrected line 13", view.read_text(encoding="utf-8"))
        updater.rollback(self.ctx, r["backup"])
        self.assertIn("translated line 13", view.read_text(encoding="utf-8"))
        install()
        self.assertIn("corrected line 13", view.read_text(encoding="utf-8"))

    def test_a_changed_leftover_is_the_users_file(self):
        co = self.s.co
        sandbox.g(co, "checkout", "-q", "--", ".")
        (co / "apps/desktop/tr.txt").write_text("Türkçe, elle düzeltilmiş", encoding="utf-8")
        self.assertEqual(updater.leftovers(self.ctx), [])

    def test_first_installation_pack_only(self):
        self.ctx.locale_file.unlink()
        r = updater.install(self.ctx, "v0.5.0", "pack", self.approve("v0.5.0", "pack"), quiet)
        self.assertEqual(r["checks"]["pack"], "ok")
        self.assertEqual(read_pack(self.ctx.locale_file)["chat.title"], "Sohbetler")
        updater.rollback(self.ctx, r["backup"])
        self.assertFalse(self.ctx.locale_file.exists())

    def test_wrong_version_is_blocked(self):
        self.s.ready()
        self.assertTrue(updater.plan(self.ctx, "v0.5.2", "pack")["blocked"])

    def test_full_update_and_manual_rollback(self):
        self.s.ready()
        before = sandbox.snapshot(self.s.home)
        r = updater.install(self.ctx, "v0.5.2", "update", self.approve("v0.5.2", "update"), quiet)
        self.assertEqual(updater.installed_version(self.ctx), "v0.5.2")
        view = (self.s.co / "apps/desktop/view.txt").read_text()
        self.assertIn("translated line 13", view)
        self.assertIn("line 11 changed", view)
        self.assertEqual(read_pack(self.ctx.locale_file)["menu.open"], "Dosya aç")
        db = sqlite3.connect(self.s.home / "state.db")  # a chat after the update must survive the rollback
        db.execute("insert into chats values('later')")
        db.commit()
        db.close()
        updater.rollback(self.ctx, r["backup"])
        after = sandbox.snapshot(self.s.home)
        self.assertNotEqual(after.pop("state.db"), before.pop("state.db"))
        self.assertEqual(after, before)
        updater.rollback(self.ctx, r["backup"], restore_db=True)
        db = sqlite3.connect(self.s.home / "state.db")
        self.assertEqual(db.execute("select t from chats").fetchall(), [("hello",)])
        db.close()

    def failing(self, variable):
        self.s.ready()
        before = sandbox.snapshot(self.s.home)
        code = self.approve("v0.5.2", "update")
        with self.s.fault(variable), self.assertRaisesRegex(KtaError, "geri yüklendi"):
            updater.install(self.ctx, "v0.5.2", "update", code, quiet)
        self.assertEqual(sandbox.snapshot(self.s.home), before)

    def test_unreachable_source_changes_nothing(self):
        self.s.ready()
        code = self.approve("v0.5.2", "update")
        sandbox.g(self.s.co, "remote", "set-url", "origin", str(self.s.root / "no-such-repository"))
        sandbox.g(self.s.co, "tag", "-d", "v0.5.2")
        before = sandbox.snapshot(self.s.home)
        with self.assertRaisesRegex(KtaError, "Hiçbir şey değiştirilmedi"):
            updater.install(self.ctx, "v0.5.2", "update", code, quiet)
        self.assertEqual(sandbox.snapshot(self.s.home), before)
        self.assertFalse((self.s.state / "backups").exists())

    def test_failed_build_rolls_back(self):
        self.failing("KTA_TEST_FAIL_BUILD")

    def test_lost_plugin_rolls_back(self):
        self.failing("KTA_TEST_LOSE_PLUGIN")

    def test_changed_cron_schedule_rolls_back(self):
        self.failing("KTA_TEST_CHANGE_CRON")

    def test_wrong_landing_version_rolls_back(self):
        self.s.configure(target="v0.5.1")
        self.ctx = self.s.ctx
        self.s.ready()
        before = sandbox.snapshot(self.s.home)
        with self.assertRaisesRegex(KtaError, "geri yüklendi"):
            updater.install(self.ctx, "v0.5.2", "update", self.approve("v0.5.2", "update"), quiet)
        self.assertEqual(sandbox.snapshot(self.s.home), before)

    def test_foreign_changes_are_reported_and_backed_up(self):
        write_text(self.s.co / "mine.txt", "my own work\n")
        self.s.ready()
        p = updater.plan(self.ctx, "v0.5.2", "update")
        self.assertIn("mine.txt", " ".join(p["notes"]))
        self.assertNotIn("view.txt", " ".join(p["notes"]))  # our own patch is not foreign
        r = updater.install(self.ctx, "v0.5.2", "update", p["approval_code"], quiet)
        updater.rollback(self.ctx, r["backup"])
        self.assertEqual((self.s.co / "mine.txt").read_text(), "my own work\n")

    def test_other_guard_owns_core_updates(self):
        self.s.ready()
        write_text(self.s.home / "compat/bin/updateguard.sh", "#!/bin/bash\n")
        p = updater.plan(self.ctx, "v0.5.2", "update")
        self.assertIsNone(p["approval_code"])
        self.assertIn("updateguard", " ".join(p["blocked"]))
        updater.export(self.ctx, "v0.5.2", self.s.root / "out")
        builder.verify_files(self.s.root / "out")
        with self.assertRaises(KtaError):
            updater.export(self.ctx, "v0.5.2", self.s.root / "out")

    def test_partial_clone_gets_missing_files_in_one_request(self):
        self.s.ready()
        co = self.s.root / "partial"
        sandbox.subprocess.run(["git", "clone", "-q", "--filter=blob:none", "--no-checkout", self.s.up.as_uri(), str(co)], check=True)
        commit = sandbox.g(co, "rev-parse", "v0.5.2^{commit}")
        self.assertTrue(updater.missing_objects(co, commit))
        with mock.patch.object(self.ctx, "checkout", co), mock.patch.object(updater, "run", wraps=updater.run) as run:
            updater.fetch_pinned(self.ctx, "v0.5.2", commit)
        self.assertEqual(updater.missing_objects(co, commit), [])
        self.assertEqual(run.call_count, 1)

    def test_rollback_to_another_drive_with_read_only_files(self):
        self.s.ready()
        locked = self.s.home / "plugins/my-guard/.git/pack.idx"
        write_text(locked, "read-only")
        os.chmod(locked, 0o444)
        before = sandbox.snapshot(self.s.home)
        code = self.approve("v0.5.2", "update")
        with self.s.fault("KTA_TEST_FAIL_BUILD"), \
                mock.patch("ktalib.common.os.rename", side_effect=OSError(18, "other drive")), \
                self.assertRaisesRegex(KtaError, "geri yüklendi"):
            updater.install(self.ctx, "v0.5.2", "update", code, quiet)
        self.assertEqual(sandbox.snapshot(self.s.home), before)

    def test_locked_file_is_tried_again(self):
        bad, fine = (0, "hermes: source-update completion failed: (os error 32)"), (0, "config.yaml")
        log = self.s.root / "finish.log"
        with mock.patch.object(updater, "RETRY_WAIT", 0):
            with mock.patch.object(updater, "run", side_effect=[bad, (0, "hermes: completing..."), (0, "synced"), fine]) as run:
                updater.finish_core(self.ctx, "hermes", log)
                self.assertEqual(run.call_count, 4)
            with mock.patch.object(updater, "run", return_value=bad), self.assertRaisesRegex(KtaError, "tamamlayamadı"):
                updater.finish_core(self.ctx, "hermes", log)
        with mock.patch.object(updater, "run", return_value=bad) as run, self.assertRaisesRegex(KtaError, "tamamlayamadı"):
            updater.finish_core(self.ctx, "hermes", log, retry=False)
        self.assertEqual(run.call_count, 1)
        self.assertIn("os error 32", log.read_text(encoding="utf-8"))

    def test_running_hermes_blocks_the_update(self):
        self.s.ready()
        exe = str(self.s.home / "tools/python-3/python.exe")
        with mock.patch.object(updater, "run", return_value=(0, f"41 {exe}\n42 {exe.replace('home', 'elsewhere')}\n")):
            self.assertEqual(updater.hermes_running(self.ctx), [41])
        with mock.patch.object(updater, "hermes_running", return_value=[41]):
            self.assertIn("arka planda", " ".join(updater.plan(self.ctx, "v0.5.2", "update")["blocked"]))

    def test_packaged_app_blocks_the_update(self):
        self.s.ready()
        self.assertFalse(updater.redirected(self.s.home.parent))
        store = r"C:\AppData\Local\Packages\App_1\LocalCache\Local\kta-probe-1"
        with mock.patch.object(updater.os, "name", "nt"), mock.patch.object(updater.os.path, "realpath", return_value=store):
            self.assertTrue(updater.redirected(self.s.home.parent))
        with mock.patch.object(updater, "redirected", return_value=True):
            self.assertIn("PowerShell", " ".join(updater.plan(self.ctx, "v0.5.2", "update")["blocked"]))

    def test_untested_package_is_blocked(self):
        self.s.ready()
        (self.ctx.work("v0.5.2") / "full-test.json").unlink()
        self.assertIn("test --full", " ".join(updater.plan(self.ctx, "v0.5.2", "update")["blocked"]))

    def test_newer_release_is_remembered_but_never_installed(self):
        self.s.ready()
        code = self.approve("v0.5.2", "update")
        self.s.releases("v0.5.0", "v0.5.2", "v0.5.3")  # published between the approval and the installation
        updater.install(self.ctx, "v0.5.2", "update", code, quiet)
        self.assertEqual(updater.installed_version(self.ctx), "v0.5.2")
        self.assertEqual(self.ctx.state["next_candidate"]["tag"], "v0.5.3")

    def test_withdrawn_release_and_moved_tag_change_nothing(self):
        self.s.ready()
        code = self.approve("v0.5.2", "update")
        before = sandbox.snapshot(self.s.home)
        sandbox.g(self.s.co, "tag", "-f", "v0.5.2", "v0.5.1")
        with self.assertRaisesRegex(KtaError, "onaylanan commit"):
            updater.install(self.ctx, "v0.5.2", "update", code, quiet)
        self.s.releases("v0.5.1", extra=[{"tag_name": "v0.5.2", "prerelease": True, "draft": False}])
        with self.assertRaisesRegex(KtaError, "kararlı bir sürüm değil"):
            updater.install(self.ctx, "v0.5.2", "update", code, quiet)
        with mock.patch.object(updater, "published_commit", return_value="0" * 40):
            self.assertIn("commit", " ".join(updater.plan(self.ctx, "v0.5.2", "update")["blocked"]))
        self.assertEqual(sandbox.snapshot(self.s.home), before)

    def test_mirror_is_used_only_for_the_approved_commit(self):
        self.s.ready()
        sandbox.g(self.s.co, "tag", "-d", "v0.5.2")
        sandbox.g(self.s.co, "remote", "set-url", "origin", str(self.s.root / "no-such-repository"))
        self.s.configure(source_mirror=self.s.up.as_uri())
        self.ctx = self.s.ctx
        updater.install(self.ctx, "v0.5.2", "update", self.approve("v0.5.2", "update"), quiet)
        self.assertEqual(updater.installed_version(self.ctx), "v0.5.2")

    def test_damaged_backup_is_refused(self):
        r = updater.install(self.ctx, "v0.5.0", "pack", self.approve("v0.5.0", "pack"), quiet)
        write_text(os.path.join(r["backup"], "tr.desktop.yaml"), "x")
        with self.assertRaisesRegex(KtaError, "Yedek bozuk"):
            updater.rollback(self.ctx, r["backup"])


def tearDownModule():
    sandbox.cleanup()


if __name__ == "__main__":
    unittest.main()

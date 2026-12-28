"""Release monitoring, incremental translation and the Builder."""
import json
import unittest

import sandbox
from ktalib import builder, catalog
from ktalib.common import SKILL, KtaError, load_json, lock, read_pack, sha256, write_text
from ktalib.releases import latest_stable


def quiet(*_):
    pass


class Releases(unittest.TestCase):
    def test_only_real_stable_releases(self):
        r = lambda t, pre=False, draft=False: {"tag_name": t, "prerelease": pre, "draft": draft}  # noqa: E731
        found = latest_stable([r("canary.20261222T064612Z-v1.0.9", True), r("v1.0.7"), r("v1.0.8"), r("v2026.9.24"),
                               r("v1.0.9-rc.1"), r("v1.1.0", True), r("v1.2.0", draft=True), r("v0.23.6")])
        self.assertEqual(found["tag_name"], "v1.0.8")


class Checks(unittest.TestCase):
    def errors(self, en, tr):
        return catalog.check(en, tr)[0]

    def test_good(self):
        self.assertEqual(self.errors("Open {0} in `code`", "{0} dosyasını `code` içinde aç"), [])
        self.assertEqual(self.errors("Off", "Kapalı"), [])
        self.assertEqual(self.errors("{0} file{1}", "{0} dosya"), [])

    def test_malformed(self):
        for en, tr in [("Open {0}", "Aç"), ("Open {0}", "{0} {1} aç"), ("Run `hermes update`", "`hermes güncelle` çalıştır"),
                       ("See https://x.dev/a", "Bakın"), ("Use /steer now", "Şimdi yönlendir"), ("Pass --yes", "Onayla"),
                       ("Update", "GÃ¼ncelle"), ("Update", "Guncelle"), ("Update", ""), ("Update", None), (" and ", " ve"),
                       ("a\nb", "a b"), ("Set <b>x</b>", "x ayarla"), ("Off", "Kapal\ufffd"), ("Home", "u\u0308st")]:
            self.assertTrue(self.errors(en, tr), (en, tr))

    def test_compare(self):
        old = {"a": "A", "b": "B", "c": "Move", "hint.0": "h", "x": "gone", "after": ""}
        new = {"a": "A", "b": "B2", "d": "Move", "e": "New", "f": "[object Object]", "l.0": "item", "after": "", "blank": ""}
        r = catalog.compare(old, new, {"a": "ta", "b": "tb", "c": "tc", "x": "tx", "fn.0": "ipucu", "after": " dallandı"},
                            ["a", "b", "d", "e", "f", "l", "fn", "after", "blank"], extra=["fn.0"])
        self.assertEqual(r["reuse"], {"a": "ta", "fn.0": "ipucu", "after": " dallandı"})
        self.assertEqual(r["renamed"], {"d": "c"})
        self.assertEqual(r["todo"], ["b", "e"])
        self.assertEqual((r["blocked"], r["lists"], r["removed"]), (["f"], ["l.0"], ["c", "x"]))


class TypeCheck(unittest.TestCase):
    def test_failed_test_names(self):
        out = "\x1b[31m FAIL \x1b[39m |ui| src/a.test.ts > x > y\n FAIL  src/b.test.tsx > z\n ok\n"
        out = out.replace("|ui|", "\x1b[45m ui \x1b[49m")  # with colours the project name has no bars
        self.assertEqual(builder.failed_tests(out), {"src/a.test.ts > x > y", "src/b.test.tsx > z"})
        out = out.replace(" ui ", "|ui|")
        self.assertEqual(builder.failed_tests(out), {"src/a.test.ts > x > y", "src/b.test.tsx > z"})

    def test_only_errors_outside_desktop_are_ignored(self):
        other = "../../tests-js/a.ts(1,2): error TS2307: x\n"
        self.assertTrue(builder.only_foreign_type_errors(1, other))
        self.assertFalse(builder.only_foreign_type_errors(1, other + "src/i18n/en.ts(1,2): error TS1005: x\n"))
        self.assertFalse(builder.only_foreign_type_errors(1, "failed to spawn tsc"))


class Bundled(unittest.TestCase):
    def test_shipped_packages(self):
        ctx = type("C", (), {"hermes_python": lambda s: None, "checkout": SKILL})()
        for m in sorted((SKILL / "data/packages").glob("*/manifest.json")):
            self.assertGreater(builder.verify(ctx, m.parent)["keys"], 7000)

    def test_unchanged_translations_between_shipped_packages(self):
        dirs = sorted((SKILL / "data/packages").glob("v*"))
        for a, b in zip(dirs, dirs[1:]):
            en_a, en_b = load_json(a / "source/en.json"), load_json(b / "source/en.json")
            tr_a, tr_b = read_pack(a / "pack/tr.desktop.yaml"), read_pack(b / "pack/tr.desktop.yaml")
            same = [k for k in tr_a if k in en_b and en_a.get(k) == en_b[k] and k != builder.CREDIT_KEY]
            self.assertGreater(len(same), 7000)
            self.assertEqual([k for k in same if tr_a[k] != tr_b.get(k)], [])


class Builder(unittest.TestCase):
    def setUp(self):
        self.s = sandbox.Sandbox()
        self.addCleanup(self.s.close)

    def test_cli_only_release_needs_no_package(self):
        r = builder.prepare(self.s.ctx, "v0.5.1", quiet)
        self.assertEqual((r["status"], r["desktop_files"]), ("no-desktop-change", 0))
        self.assertNotIn("v0.5.1", builder.packages(self.s.ctx))

    def test_incremental_update(self):
        before = sandbox.snapshot(self.s.home)
        r = builder.prepare(self.s.ctx, "v0.5.2", quiet)
        self.assertEqual(r["status"], "needs-translation")
        self.assertEqual(r["patches"], {"0001-view.patch": "merged"})
        items = load_json(self.s.ctx.work("v0.5.2") / "todo.json")["items"]
        self.assertEqual([i["key"] for i in items], ["menu.close", "menu.open"])
        self.assertEqual(items[1]["old_tr"], "Aç")
        # One bad answer is refused, the good one is stored and never asked again.
        a = self.s.translate("v0.5.2", {"menu.open": "Dosya aç", "menu.close": "Kapat", "made.up": "x"})
        self.assertEqual((a["accepted"], sorted(a["rejected"]), a["missing"]), (1, ["made.up", "menu.close"], ["menu.close"]))
        r = builder.prepare(self.s.ctx, "v0.5.2", quiet)
        self.assertEqual((r["counts"]["to_translate"], r["counts"]["translated"]), (1, 1))
        self.s.translate("v0.5.2", {"menu.close": "{0} öğesini kapat"})
        r = builder.prepare(self.s.ctx, "v0.5.2", quiet)
        self.assertEqual(r["status"], "ready")
        pkg = builder.packages(self.s.ctx)["v0.5.2"]
        pack = read_pack(pkg / "pack/tr.desktop.yaml")
        self.assertEqual(pack, {"chat.title": "Sohbetler", "chat.count": "{0} sohbet", "chat.run": sandbox.TR["chat.run"],
                                "new.name": "Beni yeniden adlandır", "menu.open": "Dosya aç", "menu.close": "{0} öğesini kapat"})
        self.assertEqual(sandbox.snapshot(self.s.home), before)  # preparing never touches the installation
        # The regenerated patch applies to the clean new release without a merge.
        self.assertEqual(builder.verify(self.s.ctx, pkg, self.s.ctx.state_dir / "cache/repo")["patches"], "ok")

    def test_hand_edited_translation_is_kept(self):
        f = self.s.ctx.locale_file
        write_text(f, f.read_text(encoding="utf-8").replace("Sohbetler", "Konuşmalar"))
        self.assertEqual(self.s.ready()["counts"]["local_edits_kept"], 1)
        self.assertEqual(read_pack(builder.packages(self.s.ctx)["v0.5.2"] / "pack/tr.desktop.yaml")["chat.title"], "Konuşmalar")

    def test_older_installed_pack_is_not_mistaken_for_edits(self):
        """The installed v0.5.0 pack is older than the base package: its outdated texts must not come back."""
        self.s.ready()
        self.s.releases("v0.5.0", "v0.5.2", "v0.5.4")
        r = builder.prepare(self.s.ctx, "v0.5.4", quiet)
        self.assertEqual((r["base"], r["status"], r["counts"]["local_edits_kept"]), ("v0.5.2", "ready", 0))
        self.assertEqual(read_pack(builder.packages(self.s.ctx)["v0.5.4"] / "pack/tr.desktop.yaml")["menu.open"], "Dosya aç")

    def test_patch_conflict_builds_nothing(self):
        self.s.releases("v0.5.0", "v0.5.2", "v0.5.3")
        r = builder.prepare(self.s.ctx, "v0.5.3", quiet)
        self.assertEqual(r["status"], "patch-conflict")
        self.assertIn("apps/desktop/view.txt", r["patches"]["0001-view.patch"])
        self.assertNotIn("v0.5.3", builder.packages(self.s.ctx))

    def test_malformed_files(self):
        builder.prepare(self.s.ctx, "v0.5.2", quiet)
        for bad in ('{"menu.open": ', '["x"]'):
            with self.assertRaises(KtaError):
                self.s.translate("v0.5.2", bad)
        p = self.s.root / "p.yaml"
        for bad in ('"a": "b\n', "a: b\n", '"a": "b"\n"a": "c"\n', "\n"):
            write_text(p, bad)
            with self.assertRaises(KtaError):
                read_pack(p)

    def test_tampered_package_is_refused(self):
        self.s.ready()
        pkg = builder.packages(self.s.ctx)["v0.5.2"]
        f = pkg / "pack/tr.desktop.yaml"
        write_text(f, f.read_text(encoding="utf-8").replace("Sohbetler", "Sohbetle"))
        with self.assertRaises(KtaError):
            builder.verify_files(pkg)

    def test_one_run_at_a_time_and_recovery(self):
        with lock(self.s.ctx), self.assertRaises(KtaError), lock(self.s.ctx):
            pass
        with lock(self.s.ctx):
            pass
        builder.prepare(self.s.ctx, "v0.5.2", quiet)
        write_text(self.s.ctx.work("v0.5.2") / "src/.git", "broken")  # as left by an interrupted run
        self.assertEqual(builder.prepare(self.s.ctx, "v0.5.2", quiet)["status"], "needs-translation")

    def test_duplicate_run_does_nothing(self):
        import kta
        self.s.ready()
        m = builder.packages(self.s.ctx)["v0.5.2"] / "manifest.json"
        h = sha256(m)
        r = kta.cmd_prepare(self.s.ctx, type("A", (), {"tag": None, "force": False}))
        self.assertIn("zaten", r["note"])
        self.assertEqual(sha256(m), h)
        self.assertEqual(kta.cmd_check(self.s.ctx, type("A", (), {"quiet": False}))["action"], "ask-user")
        json.dumps(r)


class Check(unittest.TestCase):
    def setUp(self):
        self.s = sandbox.Sandbox()
        self.addCleanup(self.s.close)

    def action(self, *releases):
        import kta
        self.s.releases(*releases)
        r = kta.cmd_check(self.s.ctx, type("A", (), {"quiet": True}))
        return r and (r["target"], r["action"])

    def test_actions(self):
        self.assertIsNone(self.action("v0.5.0"))  # right pack in place: silent
        self.assertEqual(self.action("v0.5.0", "v0.5.2"), ("v0.5.2", "prepare"))
        self.s.ctx.locale_file.unlink()
        self.assertEqual(self.action("v0.5.0"), ("v0.5.0", "ask-user"))  # current Hermes, Turkish never installed


def tearDownModule():
    sandbox.cleanup()


if __name__ == "__main__":
    unittest.main()

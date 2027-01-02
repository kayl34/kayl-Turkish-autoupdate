"""Patches meet a Hermes whose code has changed: the real conflicts of v1.1.3, and changes later releases may bring."""
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import sandbox
from ktalib import adapt, auto, builder, updater
from ktalib.common import load_json, read_pack, remove_tree, write_text

PANEL = """import { Button } from '@/components/ui/button'
import { useStore } from '@/store/one'
import { runtimeTranslations, useI18n } from '@/i18n'
import type { ChatMessage } from '@/lib/chat-messages'

export function Panel({ name, open }: PanelProps) {
  const saved = useStore($saved)

  const save = async () => {
    try {
      await write(name)
    } catch (err) {
      notifyError(err, `Failed to save ${name.label}`)
    }
  }

  return (
    <div className="grid gap-2">
      <button className="ref font-medium" onClick={open} type="button">
        Open image
      </button>
      <p className="muted">Memory settings failed to load</p>
    </div>
  )
}
"""
OURS = [("{ runtimeTranslations, useI18n }", "{ runtimeTranslations, translateNow, useI18n }"),
        ("`Failed to save ${name.label}`", "translateNow('settings.misc.saveFailed').replace('{label}', name.label)"),
        ("        Open image\n", "        {translateNow('settings.misc.openImage')}\n"),
        ("Memory settings failed to load", "{translateNow('settings.misc.loadFailed')}")]
CATALOG = "export const en = {\n  settings: {\n    sections: {\n      voice: 'Voice'\n    },\n    search: 'Search'\n  }\n}\n"
MISC = "    misc: {\n      saveFailed: 'Failed to save {label}',\n      openImage: 'Open image'\n    },\n"
KEYS = ["a.one", "settings.search", "settings.voice"]
DESK = "apps/desktop/src/"


def change(text, *pairs):
    for old, new in pairs:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    return text


def keys_file(keys):
    return json.dumps({"surface": "desktop", "keys": keys}, indent=2) + "\n"


class Passage(unittest.TestCase):
    """The four places of Hermes v1.1.3 at which the package for v1.1.1 stopped."""

    def test_import_line_gained_a_neighbour(self):
        base = "import { runtimeTranslations, useI18n } from '@/i18n'\n"
        new = "import { subscribeRuntimeI18nLocale } from '@/i18n/runtime'\n"
        ours = base.replace(" useI18n", " translateNow, useI18n")
        self.assertEqual(adapt.merge_passage(base + new, base, ours), ours + new)

    def test_call_gained_an_argument(self):
        base = "        notifyError(err, `Failed to save ${field.label}`)\n"
        ours = "        notifyError(err, translateNow('x').replace('{label}', field.label))\n"
        self.assertEqual(adapt.merge_passage(base.replace("`)", "`, { durationMs: 0 })"), base, ours),
                         ours.replace("label))", "label), { durationMs: 0 })"))

    def test_both_added_an_import_at_the_same_place(self):
        theirs, ours = "import { type Owner, OwnerContext } from './owner'\n", "import { translateNow } from '@/i18n'\n"
        self.assertEqual(adapt.merge_passage(theirs, "", ours), theirs + ours)

    def test_element_gained_a_sibling(self):
        base = "          Open image\n        </button>\n"
        hermes = "          Open image\n        </button>{' '}\n        <ShowInFolder className=\"inline\" path={rawSrc} />\n"
        ours = base.replace("Open image", "{translateNow('x')}")
        self.assertEqual(adapt.merge_passage(hermes, base, ours), hermes.replace("Open image", "{translateNow('x')}"))

    def test_nothing_is_guessed(self):
        base = "  notify(err, 'Could not save')\n"
        ours = "  notify(err, t.failed)\n"
        text = "  <p>\n    Open image\n  </p>\n"
        for hermes in (text.replace("image", "image now"), text.replace("image", "image. Now"), text.replace("Open", "Please open")):
            self.assertIsNone(adapt.merge_passage(hermes, text, text.replace("Open image", "{t.open}")), hermes)
        for hermes in ("  notify(err, 'Could not store')\n", "  report('Saving', reason)\n", ""):
            self.assertIsNone(adapt.merge_passage(hermes, base, ours), hermes)
        # Two statements at one place may depend on their order.
        self.assertIsNone(adapt.merge_passage("  start()\n", "", "  stop()\n"))
        self.assertIsNone(adapt.merge_passage("  a: { b: 1,\n", "", "  c: 2,\n"))

    def test_key_list(self):
        base, ours = keys_file(KEYS), keys_file(KEYS[:2] + ["settings.misc.x"] + KEYS[2:])
        hermes = keys_file(["a.one", "a.two", "settings.search", "settings.mcp", "settings.voice", "z"])
        self.assertEqual(json.loads(adapt.merge_json_lines(hermes, base, ours))["keys"],
                         ["a.one", "a.two", "settings.search", "settings.misc.x", "settings.mcp", "settings.voice", "z"])
        self.assertEqual(json.loads(adapt.merge_json_lines(hermes, base, keys_file([*KEYS, "zz"])))["keys"].count("zz"), 1)
        end = adapt.merge_json_lines(base, base, keys_file([*KEYS, "zz"]))
        self.assertEqual(json.loads(end)["keys"], [*KEYS, "zz"])
        self.assertIsNone(adapt.merge_json_lines("{}\n", base, ours))  # nothing to go by


class Future(unittest.TestCase):
    """A small Desktop, our patch for it, and releases that change the code in different ways."""
    FILES = {DESK + "panel.tsx": PANEL, DESK + "other.tsx": PANEL.replace("Panel", "Other"), DESK + "third.tsx": PANEL.replace("Panel", "Third"),
             DESK + "i18n/en.ts": CATALOG, "locales/_keys.desktop.json": keys_file(KEYS)}

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="kta-adapt-"))
        self.addCleanup(remove_tree, self.root)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        sandbox.g(self.repo, "init", "-q")
        for k, v in {"user.name": "t", "user.email": "t@localhost", "core.autocrlf": "false"}.items():
            sandbox.g(self.repo, "config", k, v)
        self.commit(self.FILES)
        for f in self.FILES:
            if f.endswith(".tsx"):
                write_text(self.repo / f, change(self.FILES[f], *OURS))
        write_text(self.repo / DESK / "i18n/en.ts", change(CATALOG, ("    search:", MISC + "    search:")))
        write_text(self.repo / "locales/_keys.desktop.json", keys_file(KEYS[:1] + ["settings.misc.openImage"] + KEYS[1:]))
        self.patch = self.root / builder.TEXTS
        write_text(self.patch, sandbox.g(self.repo, "diff", "--binary", "--full-index") + "\n")
        sandbox.g(self.repo, "reset", "-q", "--hard")

    def commit(self, files):
        for f, text in files.items():
            write_text(self.repo / f, text) if text is not None else (self.repo / f).unlink()
        sandbox.g(self.repo, "add", "-A")
        sandbox.g(self.repo, "commit", "-qm", "x")

    def release(self, files, check=None):
        self.commit(files)
        r = builder.apply_patches(self.repo, [self.patch], self.root / "adapt", check)
        return r, r["patches"][self.patch.name]

    def panel(self, name="panel.tsx"):
        return (self.repo / DESK / name).read_text(encoding="utf-8")

    def test_changes_next_to_ours(self):
        new = change(PANEL, ("from '@/i18n'\n", "from '@/i18n'\nimport { later } from '@/i18n/runtime'\n"), ("label}`)", "label}`, { durationMs: 0 })"),
                     ("      </button>\n", "      </button>{' '}\n      <ShowInFolder path={name} />\n"))
        r, state = self.release({DESK + "panel.tsx": new})
        self.assertEqual((state, r["left_out"], r["superseded"]), ("adapted", [], {}))
        self.assertEqual(self.panel(), change(new, *OURS))  # exactly ours and theirs, nothing else
        self.assertEqual(self.panel("other.tsx"), change(self.FILES[DESK + "other.tsx"], *OURS))

    def test_hundreds_of_new_lines_above(self):
        new = PANEL.replace("export function Panel", "".join(f"const extra{i} = {i}\n" for i in range(500)) + "\nexport function Panel")
        self.assertIn(self.release({DESK + "panel.tsx": new})[1], ("clean", "merged", "adapted"))
        self.assertEqual(self.panel(), change(new, *OURS))

    def test_reindented_and_reordered_code(self):
        block = PANEL[PANEL.index("      <button"):PANEL.index("    </div>")]
        new = PANEL.replace(block, "      <Wrapper>\n" + "".join("  " + x for x in block.splitlines(True)) + "      </Wrapper>\n")
        save = PANEL[PANEL.index("  const save"):PANEL.index("  return (")]
        new = new.replace(save, "").replace("export function Panel", save.replace("\n  ", "\n").lstrip() + "export function Panel")
        r, state = self.release({DESK + "panel.tsx": new})
        self.assertEqual((state, r["left_out"]), ("adapted", []))
        self.assertEqual(re.sub(r"\s+", " ", self.panel()), re.sub(r"\s+", " ", change(new, *OURS)))

    def test_moved_file(self):
        r, state = self.release({DESK + "panel.tsx": None, DESK + "new/place/panel.tsx": PANEL})
        self.assertEqual((state, r["left_out"]), ("adapted", []))
        self.assertEqual(self.panel("new/place/panel.tsx"), change(PANEL, *OURS))
        self.assertIn(DESK + "new/place/panel.tsx", r["files"][self.patch.name])

    def test_text_hermes_no_longer_has(self):
        """Hermes translated or reworded one text itself: its version stays, our other texts still go in."""
        new = change(PANEL, ("Memory settings failed to load", "{t.memory.failed}"))
        r, state = self.release({DESK + "panel.tsx": new})
        self.assertEqual((state, r["left_out"]), ("adapted", []))
        self.assertEqual(r["superseded"], {DESK + "panel.tsx": ["Memory settings failed to load"]})
        self.assertEqual(self.panel(), change(new, *OURS[:3]))

    def test_rewritten_file_keeps_the_release_version(self):
        new = "export const Panel = () => <Other label=\"Open image\" title=\"Open image\" />\nexport const x = 'Memory settings failed to load'\n"
        r, state = self.release({DESK + "panel.tsx": new})
        self.assertEqual((state, r["left_out"]), ("adapted", [DESK + "panel.tsx"]))
        self.assertEqual(self.panel(), new)
        self.assertEqual(self.panel("third.tsx"), change(self.FILES[DESK + "third.tsx"], *OURS))

    def test_deleted_file(self):
        self.assertEqual(self.release({DESK + "panel.tsx": None})[0]["left_out"], [DESK + "panel.tsx"])

    def test_too_much_rewritten_stops(self):
        new = "export const a = 'Open image'\nexport const b = 'Open image'\n"
        self.assertTrue(self.release({DESK + "panel.tsx": new, DESK + "other.tsx": new})[1].startswith("conflict"))

    def test_catalog_that_does_not_fit_stops(self):
        r, state = self.release({DESK + "i18n/en.ts": "export { en } from './generated'\n"})
        self.assertEqual((state, r["files"][self.patch.name] != []), ("conflict: " + DESK + "i18n/en.ts", True))
        self.assertEqual(sandbox.g(self.repo, "status", "--porcelain"), "")  # nothing half done

    def test_other_patches_have_no_optional_files(self):
        self.patch = self.patch.rename(self.root / "0001-image-filename.patch")
        new = "export const a = 'Open image'\nexport const b = 'Open image'\n"
        self.assertEqual(self.release({DESK + "panel.tsx": new})[1], "conflict: " + DESK + "panel.tsx")
        self.assertEqual(sandbox.g(self.repo, "status", "--porcelain"), "")

    def test_code_that_no_longer_makes_sense(self):
        """What merged as text but uses an unknown name is taken back; in the catalog it stops the preparation."""
        def check(listed, result):
            files = [x["file"] for x in load_json(listed)]
            write_text(result, json.dumps({f: ["TS2304 Cannot find name 't'."] for f in files if f.endswith(bad)}))
        bad = "panel.tsx"
        r, state = self.release({DESK + "x.ts": "1\n"}, check)
        self.assertEqual((state, r["left_out"], self.panel()), ("clean", [DESK + "panel.tsx"], PANEL))
        sandbox.g(self.repo, "reset", "-q", "--hard")
        bad = "en.ts"
        self.assertIn("Cannot find name", self.release({DESK + "x.ts": "2\n"}, check)[1])

    def test_regenerated_patch_fits_the_next_release(self):
        r, _ = self.release({DESK + "panel.tsx": change(PANEL, ("label}`)", "label}`, { durationMs: 0 })"))})
        write_text(self.patch, sandbox.g(self.repo, "diff", "--cached", "--binary", "--full-index", "HEAD", "--", *r["files"][self.patch.name]) + "\n")
        sandbox.g(self.repo, "reset", "-q", "--hard")
        self.assertEqual(self.release({DESK + "y.ts": "1\n"})[1], "clean")


class TypeScript(unittest.TestCase):
    """The real check with Hermes' own TypeScript, where an installed Desktop is found."""

    def test_new_problems_only(self):
        from ktalib.common import Context, KtaError
        try:
            ctx = Context()
            deps = builder.deps_checkout(ctx, "v0.0.0")
        except KtaError as e:
            self.skipTest(str(e))
        root = Path(tempfile.mkdtemp(prefix="kta-ts-"))
        self.addCleanup(remove_tree, root)
        before = "import { useI18n } from '@/i18n'\nexport const a = (x: Props) => <p>{missingBefore} {x.y}</p>\n"
        pairs = []
        for name, after in (("good", before.replace("x.y", "useI18n().t")), ("bad", before.replace("x.y", "t.y")), ("syntax", before + "}\n")):
            write_text(root / f"{name}0.tsx", before)
            write_text(root / f"{name}1.tsx", after)
            pairs.append({"file": name, "before": str(root / f"{name}0.tsx"), "after": str(root / f"{name}1.tsx")})
        write_text(root / "list.json", json.dumps(pairs))
        self.assertTrue(deps.exists())
        builder.code_check(ctx, "v0.0.0")(root / "list.json", root / "result.json")
        r = load_json(root / "result.json")
        self.assertEqual(sorted(r), ["bad", "syntax"])
        self.assertEqual(r["bad"], ["TS2304 Cannot find name 't'."])


def rename_patch(s):
    """The miniature Hermes' patch becomes one whose view file is optional."""
    pkg = s.state / "packages/v0.5.0"
    (pkg / "patches/0001-view.patch").rename(pkg / "patches" / builder.TEXTS)
    m = load_json(pkg / "manifest.json")
    (pkg / "manifest.json").unlink()
    builder.write_manifest(pkg, "v0.5.0", m["hermes"]["commit"], m["keys"])


class WholeWay(unittest.TestCase):
    def setUp(self):
        self.s = sandbox.Sandbox()
        self.addCleanup(self.s.close)
        self.s.releases("v0.5.0", "v0.5.2", "v0.5.3")

    def test_stop_before_the_translation(self):
        """A real conflict: no model call, no package, nothing installed changed, and the window gets the reason."""
        before = sandbox.snapshot(self.s.home)
        job = auto.Job(self.s.ctx)
        auto.prepare(self.s.ctx, "v0.5.3", "update", lambda m: self.fail("the model was asked"), job)
        j = job.read()
        self.assertEqual((j["status"], j["step"]), ("failed", "compare"))
        self.assertIn("apps/desktop/view.txt", j["error"])
        self.assertNotIn("v0.5.3", builder.packages(self.s.ctx))
        self.assertEqual(sandbox.snapshot(self.s.home), before)

    def test_file_left_out_is_named_before_the_approval(self):
        rename_patch(self.s)
        with mock.patch.object(builder, "optional_files", lambda p: ["apps/desktop/view.txt", "a", "b"]):
            r = builder.prepare(self.s.ctx, "v0.5.3", lambda *_: None)
            self.assertEqual((r["status"], r["left_out"]), ("needs-translation", ["apps/desktop/view.txt"]))
            self.s.translate("v0.5.3", {"menu.open": "Dosya aç", "menu.close": "{0} öğesini kapat"})
            self.assertEqual(builder.prepare(self.s.ctx, "v0.5.3", lambda *_: None)["status"], "ready")
        pkg = builder.packages(self.s.ctx)["v0.5.3"]
        self.assertEqual(read_pack(pkg / "pack/tr.desktop.yaml")["chat.title"], "Sohbetler")
        builder.verify(self.s.ctx, pkg, self.s.state / "cache/repo")
        self.s.mark_tested("v0.5.3")
        self.assertIn("view.txt", " ".join(updater.examine(self.s.ctx, "v0.5.3", "update", will_close=True)["notes"]))


class RealPackages(unittest.TestCase):
    def test_v113_keeps_every_patch(self):
        """The shipped package for v1.1.3 holds the seven patches and the one for the machine's name, and the texts that conflicted are translatable in it."""
        pkg = builder.BUNDLED / "v1.1.3"
        self.assertEqual(len(list((pkg / "patches").glob("*.patch"))), 8)
        self.assertEqual(load_json(pkg / "manifest.json").get("left_out", []), [])
        views = builder.optional_files(pkg / "patches" / builder.MACHINE)  # a view Hermes rewrites later must not stop the package
        self.assertEqual(len(views), len(builder.patch_files(pkg / "patches" / builder.MACHINE)) - 2)
        text = (pkg / "patches" / builder.TEXTS).read_text(encoding="utf-8")
        old = (builder.BUNDLED / "v1.1.1/patches" / builder.TEXTS).read_text(encoding="utf-8")
        names = re.compile(r"^\+.*?(settings\.misc\.\w+)", re.M)
        self.assertEqual(set(names.findall(text)), set(names.findall(old)))
        old_files = builder.patch_files(builder.BUNDLED / "v1.1.1/patches" / builder.TEXTS)
        self.assertEqual(sorted(builder.patch_files(pkg / "patches" / builder.TEXTS)), sorted([*old_files, "apps/desktop/src/i18n/redesign-copy-keys.ts"]))


def tearDownModule():
    sandbox.cleanup()


if __name__ == "__main__":
    unittest.main()

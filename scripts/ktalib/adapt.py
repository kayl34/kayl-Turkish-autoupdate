"""Carries a source patch over to a release whose code around it has changed.

Git merges line by line, so a patch already fails when Hermes touches the line next to ours. This module looks at exactly the
places Git could not merge, piece by piece (names, strings, punctuation), and accepts a change only when the code it replaces is
still there, unchanged, and there is one possible place for it. Nothing is guessed: what does not meet that is reported as not
fitting and the release's own code stays. Line numbers are never used.
"""
import difflib
import hashlib
import json
import re

from .common import git, load_json, remove_tree, run, write_json, write_text
from .releases import NOT_SHIPPED

TOKEN = re.compile(r"""\s+|[^\W\d][\w$]*|\d+|'(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*"|`(?:[^`\\\n]|\\.)*`|.""", re.S)
WORD = re.compile(r"\w[\w$]*")
SOLID = re.compile(r"\w")  # a name, number or text; brackets, commas and spaces alone say nothing about the place
IMPORTS = re.compile(r"(?:\s*import\b[^;]*?from\s+['\"][^'\"\n]+['\"];?[ \t]*(?:\n|$))+")
MEMBER = re.compile(r"\s*(?:/\*.*?\*/\s*|//[^\n]*\n\s*)*['\"]?[\w$.-]+['\"]?\??\s*:", re.S)
CONST = re.compile(r"(?:\s*const [^\n=]+ = [^\n]+(?:\n|$))+")
MARK = 23  # conflict markers long enough never to be part of the source


# ── one conflicting passage ───────────────────────────────────────────────────

def tokens(text):
    return TOKEN.findall(text)


def key(token):
    return " " if token.isspace() else token


def changes(a, b, join=True):
    """[(a1, a2, b1, b2)] of what differs. With `join`, changes with no name or text between them count as one."""
    found = []
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, [key(t) for t in a], [key(t) for t in b], autojunk=False).get_opcodes():
        if op == "equal":
            continue
        if join and found and not any(SOLID.search(t) for t in a[found[-1][1]:a1]):
            found[-1] = (found[-1][0], a2, found[-1][2], b2)
        else:
            found.append((a1, a2, b1, b2))
    return found


def balanced(text):
    depth = []
    for t in tokens(text):
        if t in "([{":
            depth.append(t)
        elif t in ")]}" and (not depth or "([{".index(depth.pop()) != ")]}".index(t)):
            return False
    return not depth


def independent(a, b):
    """Two insertions at the same place whose order does not matter: imports, constants, or differently named members."""
    if not (a.endswith("\n") or b.startswith("\n")) or not balanced(a) or not balanced(b):
        return False
    if IMPORTS.fullmatch(a) and IMPORTS.fullmatch(b) or CONST.fullmatch(a) and CONST.fullmatch(b):
        return True
    return bool(MEMBER.match(a) and MEMBER.match(b) and a.rstrip().endswith(",") == b.rstrip().endswith(","))


def squeeze(text):
    return re.sub(r"\s+", " ", text).strip()


def merge_passage(ours, base, theirs, gone=None):
    """The passage with both sides' changes, or None. `gone(text)`: may this change be dropped because Hermes no longer has
    the text it replaces?"""
    o, b, t = tokens(ours), tokens(base), tokens(theirs)
    hermes = changes(b, o, join=False)
    place = {}  # base token -> the same token in Hermes' version
    at = (0, 0)
    for b1, b2, o1, o2 in [*hermes, (len(b), len(b), len(o), len(o))]:
        place.update(zip(range(at[0], b1), range(at[1], o1)))
        at = (b2, o2)

    def known(index, step):
        """Two names or texts on this side are unchanged, or the passage ends before that."""
        seen = 0
        while 0 <= index < len(b) and seen < 2:
            if index not in place:
                return False
            seen += bool(SOLID.search(b[index]))
            index += step
        return True

    def beside(text, index, step):
        while 0 <= index < len(text) and text[index].isspace():
            index += step
        return text[index] if 0 <= index < len(text) else None

    def same_sentence(b1, b2):
        """Words in a row are one text ("Open image"): all of it must be unchanged, with the same neighbours."""
        first, last = b1, b2
        while first > 0 and (b[first - 1].isspace() or WORD.fullmatch(b[first - 1])):
            first -= 1
        while last < len(b) and (b[last].isspace() or WORD.fullmatch(b[last])):
            last += 1
        if not any(WORD.fullmatch(x) for x in b[first:last]):
            return True
        return unbroken(first, last) and beside(b, first - 1, -1) == beside(o, place[first] - 1, -1) and \
            beside(b, last, 1) == beside(o, place[last - 1] + 1, 1)

    def unbroken(b1, b2):
        return all(i in place for i in range(b1, b2)) and (b1 == b2 or place[b2 - 1] - place[b1] == b2 - 1 - b1)

    edits = []
    for b1, b2, t1, t2 in changes(b, t):
        new = "".join(t[t1:t2])
        if not (unbroken(b1, b2) and known(b1 - 1, -1) and known(b2, 1) and same_sentence(b1, b2)):
            if b1 < b2 and gone and gone("".join(b[b1:b2])):
                continue
            return None
        if b1 < b2:
            edits.append((place[b1], place[b2 - 1] + 1, new))
            continue
        before, after = place[b1 - 1] + 1 if b1 else 0, place[b1] if b1 < len(b) else len(o)
        if before != after and not independent("".join(o[before:after]), new):  # Hermes put something in the same place
            return None
        edits.append((after, after, new))
    for a, z, new in sorted(edits, reverse=True):
        o[a:z] = [new]
    return "".join(o)


# ── one file ──────────────────────────────────────────────────────────────────

def indent(line):
    return line[:len(line) - len(line.lstrip())]


def find_lines(lines, wanted):
    """Where `wanted` stands in `lines`, whatever the indentation; None unless exactly once and long enough to be sure."""
    wanted = [x.strip() for x in wanted]
    if len(re.sub(r"\W", "", "".join(wanted))) < 10:
        return None
    here = [x.strip() for x in lines]
    found = [i for i in range(len(here) - len(wanted) + 1) if here[i:i + len(wanted)] == wanted]
    return found[0] if len(found) == 1 else None


def relocate(text, whole_base, base, theirs, gone=None):
    """Hermes moved or re-indented the passage: make its changes where exactly the same lines stand now, or return None."""
    a, b = base.splitlines(True), theirs.splitlines(True)
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, [x.strip() for x in a], [x.strip() for x in b], autojunk=False).get_opcodes():
        if op == "equal":
            continue
        lines, old, new = text.splitlines(True), a[a1:a2], b[b1:b2]
        if not old:  # an addition goes next to the line it stood next to
            side = next(((n, s) for n, s in ((a1 - 1, 1), (a1, 0)) if 0 <= n < len(a) and find_lines(lines, [a[n]]) is not None), None)
            if not side:
                return None
            old, shift = [a[side[0]]], side[1]
        at = find_lines(lines, old)
        if at is None or find_lines(whole_base.splitlines(True), old) is None:
            if a1 < a2 and gone and gone("".join(old)):
                continue
            return None
        was, now = indent(old[0]), indent(lines[at])
        new = [now + x[len(was):] if x.startswith(was) else x for x in new]
        lines[at + (shift if a1 == a2 else 0):at + (shift if a1 == a2 else len(old))] = new
        text = "".join(lines)
    return text


def merge_json_lines(ours, base, theirs):
    """Hermes' key lists have one entry per line: entries are added next to the neighbour they had, wherever that is now."""
    def entry(line):
        return line.strip().rstrip(",")
    o, b, t = ours.splitlines(True), {entry(x) for x in base.splitlines()}, theirs.splitlines(True)
    drop = b - {entry(x) for x in t}
    o = [x for x in o if entry(x) not in drop]
    have = {entry(x).split('":')[0].rstrip('"'): i for i, x in enumerate(o)}
    for n, line in enumerate(t):
        name = entry(line).split('":')[0].rstrip('"')
        if entry(line) in b or name in have:
            continue
        before = next((entry(t[i]) for i in range(n - 1, -1, -1) if entry(t[i]) in {entry(x) for x in o} and '"' in t[i]), None)
        if before is None:
            return None
        at = [entry(x) for x in o].index(before)
        last = not o[at].rstrip().endswith(",") and not o[at].rstrip().endswith(("{", "["))
        if last:
            o[at] = o[at].rstrip() + ",\n"
        o.insert(at + 1, line.rstrip().rstrip(",") + ("\n" if last else ",\n"))
        have[name] = at + 1
    text = "".join(o)
    try:
        json.loads(text)
    except ValueError:
        return None
    return text


def merge_file(folder, ours, base, theirs, optional=False):
    """(text, dropped): the merged file or None, and the replaced texts that Hermes itself no longer has."""
    dropped = []

    def gone(old):
        if SOLID.search(old) and squeeze(old) not in squeeze(ours):
            dropped.append(squeeze(old)[:80])
            return True
        return False

    names = []
    for name, text in (("ours", ours), ("base", base), ("theirs", theirs)):
        write_text(folder / name, text)
        names.append(folder / name)
    code, out = run(["git", "merge-file", "-p", "--diff3", f"--marker-size={MARK}", "-L", "H", "-L", "B", "-L", "T", *names], check=False)
    if code > 127:
        return None, []
    passage = re.compile(rf"^<{{{MARK}}} H\r?\n(.*?)^\|{{{MARK}}} B\r?\n(.*?)^={{{MARK}}}\r?\n(.*?)^>{{{MARK}}} T\r?\n", re.S | re.M)
    later = []

    def settle(m):
        merged = merge_passage(*m.groups(), gone=gone if optional else None)
        if merged is None:
            later.append(m.groups())
            return m[1]
        return merged
    text = passage.sub(settle, out)
    for _, b, t in later:
        text = relocate(text, base, b, t, gone if optional else None)
        if text is None:
            return None, []
    return (None if f"{'<' * MARK} H" in text else text), dropped


# ── one patch ─────────────────────────────────────────────────────────────────

def sections(repo, patch):
    """[(path, blob before)] of every file in a patch; the blob is None for a file the patch creates, "" if Git does not know it."""
    text = patch.read_text(encoding="utf-8")
    found = []
    for part in re.split(r"^(?=diff --git )", text, flags=re.M)[1:]:
        path = re.match(r"diff --git a/.+? b/(.+)", part)[1]
        m = re.search(r"^index ([0-9a-f]{7,40})\.\.", part, re.M)
        if re.search(r"^new file mode", part, re.M):
            found.append((path, None))
        else:  # packages of older versions have shortened names
            code, out = git(repo, "rev-parse", "-q", "--verify", f"{m[1]}^{{blob}}", check=False) if m else (1, "")
            found.append((path, out.strip() if not code else ""))
    return found


def read_blob(repo, blob):
    """A file's content from Git, or None if it is not text or not exactly that content."""
    code, out = git(repo, "cat-file", "blob", blob, check=False)
    data = out.encode("utf-8")
    return out if not code and hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() == blob else None


def index_blob(repo, path, env=None):
    out = git(repo, "ls-files", "-s", "--", path, env=env)[1].split()
    return out[1] if len(out) >= 4 else None


def patched(tree, patch, path, blob, index):
    """The file as the patch makes it from the release it was written for."""
    env = {"GIT_INDEX_FILE": str(index)}
    git(tree, "read-tree", "--empty", env=env)
    if blob:
        git(tree, "update-index", "--add", "--cacheinfo", f"100644,{blob},{path}", env=env)
    git(tree, "apply", "--cached", "--whitespace=nowarn", f"--include={path}", patch.resolve(), env=env)
    new = index_blob(tree, path, env)
    return read_blob(tree, new) if new else None


def moved_to(tree, path):
    """Where Hermes moved a file: the only one of that name in the Desktop source."""
    name = path.rsplit("/", 1)[-1]
    found = [f for f in git(tree, "ls-files", "--", "apps/desktop")[1].splitlines() if f.rsplit("/", 1)[-1] == name]
    return found[0] if len(found) == 1 else None


def adapt(tree, patch, folder, optional=()):
    """Work out one patch for `tree` without changing it. Returns {"write": {path: text}, "left_out": [optional files that do not
    fit], "superseded": {path: [texts]}, "conflicts": [other files that do not fit]}."""
    remove_tree(folder)
    folder.mkdir(parents=True)
    r = {"write": {}, "left_out": [], "superseded": {}, "conflicts": []}
    for path, blob in sections(tree, patch):
        text, dropped = None, []
        target = path if index_blob(tree, path) else moved_to(tree, path)
        theirs = patched(tree, patch, path, blob, folder / "index") if blob != "" else None
        base = read_blob(tree, blob) if blob else None
        if blob is None and target is None:
            target, text = path, theirs  # a file of our own
        elif None not in (theirs, base, target):
            ours = read_blob(tree, index_blob(tree, target))
            if ours is not None and target.endswith(".json"):
                text = merge_json_lines(ours, base, theirs)
            elif ours is not None:
                text, dropped = merge_file(folder, ours, base, theirs, path in optional)
        if text is not None:
            r["write"][target] = text
            if dropped:
                r["superseded"][target] = dropped
        elif path in optional:
            r["left_out"].append(path)
        elif not NOT_SHIPPED.search(path):  # a test of ours that no longer fits: the release's own version stays
            r["conflicts"].append(path)
    remove_tree(folder)
    return r


# ── does the adapted code still make sense ────────────────────────────────────

def code_problems(tree, files, folder, check):
    """{file: [problems]} that the patched files have and the release's own files have not: syntax errors, unknown or doubled
    names. `check(list file, result file)` runs Hermes' own TypeScript on them; nothing of the source is executed."""
    pairs = []
    remove_tree(folder)
    for n, path in enumerate(f for f in files if re.search(r"\.tsx?$", f) and (tree / f).exists()):
        before = git(tree, "rev-parse", "-q", "--verify", f"HEAD:{path}", check=False)
        ext = path[path.rindex("."):]
        write_text(folder / f"before{n}{ext}", (read_blob(tree, before[1].strip()) if not before[0] else None) or "export {}\n")
        write_text(folder / f"after{n}{ext}", (tree / path).read_text(encoding="utf-8"))
        pairs.append({"file": path, "before": str(folder / f"before{n}{ext}"), "after": str(folder / f"after{n}{ext}")})
    if not pairs:
        return {}
    write_json(folder / "list.json", pairs)
    check(folder / "list.json", folder / "result.json")
    result = load_json(folder / "result.json")
    remove_tree(folder)
    return result

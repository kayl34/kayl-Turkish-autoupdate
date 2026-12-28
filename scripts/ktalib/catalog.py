"""Incremental translation engine: decides what can be reused, what must be translated, and checks translations."""
import collections
import re
import unicodedata

PLACEHOLDER = re.compile(r"\{(\d+|[a-zA-Z_]+)\}")
# Text that must survive translation unchanged: code spans, URLs, HTML tags, ${VARS}, --flags, /commands, paths.
LITERAL = re.compile(r"`[^`]+`|https?://[^\s)\"'>]*[^\s)\"'>.,;:]|</?(?:a|b|i|em|strong|code|kbd|br|span|p|ul|li)\b[^<>]*>"
                     r"|\$\{?[A-Z_]{2,}\}?|(?<![\w-])--[a-z][\w-]+|(?<![\w/.}])/[a-z][\w-]+(?![\w/])|~/[\w./-]*[\w/]")
MOJIBAKE = re.compile("[\u00c3\u00c4\u00c5][\u0080-\u00bf\u0178\u017e\u0131\u2018-\u203a]|\u00e2\u20ac|\ufffd")
# Turkish typed without its own letters (frequent words only, so a match is a real mistake). Matched on lower-cased
# text: with re.I Python treats "ı" and "i" as the same letter.
ASCII_TURKISH = re.compile(r"\b(icin|degil|guncelle\w*|gorunt\w*|degistir\w*|calis\w*|acik|kapali|dugme|surum\w*|"
                           r"yukle\w*|bagla\w*|sec|secin|once|ozel|uzerinde|kullanici\w*|dogrula\w*)\b")
# A catalog entry whose English depends on a condition cannot be written as one fixed text.
UNTRANSLATABLE = re.compile(r"\[object Object\]|<<function|\bundefined\b|\bNaN\b")


# Things a translation may never bring in by itself: addresses, HTML, commands, invisible or direction-changing characters.
ADDRESS = re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s\"'<>`]*|\bwww\.[^\s\"'<>`]+|\b(?:javascript|vbscript|data|file|mailto):[^\s\"'<>`]+"
                     r"|\b(?:xn--)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|net|org|io|dev|app|ai|co|tr|ru|cn|xyz|me|info|biz|top|site|online|link"
                     r"|shop|club|gg|ly|cc|tk|ml|eu|de|uk|us|sh)\b(?:/[^\s\"'<>`]*)?|\b\d{1,3}(?:\.\d{1,3}){3}\b", re.I)
TAG = re.compile(r"<[a-zA-Z/!?][^<>]*>?")
ENTITY = re.compile(r"&(?:#\w+|[a-zA-Z]\w+);|&#")
ARGUMENT = re.compile(r"<[^\W\d_]+(?:[ -][^\W\d_]+)*>")  # `<archive>` in a usage line: a word for the reader, not HTML
HTML = set("""a abbr address animate applet area article aside audio b base bdi bdo big blink blockquote body br button canvas caption center
 cite code col colgroup data datalist dd del details dfn dialog dir div dl dt em embed fieldset figcaption figure font footer form frame
 frameset g h1 h2 h3 h4 h5 h6 head header hgroup hr html i iframe image img input ins kbd keygen label legend li link main map mark marquee
 math menu meta meter nav nobr noembed noframes noscript object ol optgroup option output p param path picture plaintext portal pre progress
 q rp rt ruby s samp script search section select set slot small source span strike strong style sub summary sup svg table tbody td template
 textarea tfoot th thead time title tr track tt u ul use var video wbr xmp""".split())
FILLERS = "\u115f\u1160\u2800\u3164\uffa0"  # drawn as nothing, although they are letters or symbols


# The words the approved pack uses. A new text that says it otherwise is asked for once more.
TERMS = {"agent": "ajan", "subagent": "alt ajan", "approval": "onay", "chat": "sohbet", "composer": "mesaj kutu", "gateway": "gateway",
         "job": "görev", "machine": "makine", "plugin": "eklenti", "prompt": "istem", "routine": "rutin", "sandbox": "korumalı",
         "schedule": "zamanla", "skill": "beceri", "tray": "tepsi", "workspace": "çalışma alanı"}


def terminology(en, tr):
    """[what the approved pack says for a term this translation renders differently]"""
    low = tr.replace("İ", "i").replace("I", "ı").lower() + " " + tr.lower()
    bare = LITERAL.sub(" ", en).replace("Hermes Agent", " ")
    return [f'"{e}" için "{t}" kullanın' for e, t in TERMS.items() if re.search(rf"\b{e}s?\b", bare, re.I) and t not in low]


def effective(english, redesign):
    """The English a user really sees: the redesigned shell's wording replaces the classic one, key by key."""
    return {**english, **redesign}


def list_root(key):
    return re.sub(r"\.\d+$", "", key)


def compare(old_en, new_en, old_tr, keys, extra=(), blocked=()):
    """Compare two English catalogs against the approved Turkish pack.

    reuse    {key: tr}   English unchanged: the approved text is kept exactly
    renamed  {new: old}  key moved, English identical: the approved text moves with it
    todo     [key]       new, modified or never translated
    removed  [key]       gone from the new version
    blocked  [key]       conditional English; stays English
    lists    [key]       list items a language pack cannot carry; stay English
    """
    wanted = set(keys) | set(extra)
    gone = {}
    for k, en in old_en.items():
        if k not in new_en and k in old_tr:
            gone.setdefault(en, []).append(k)
    r = {"reuse": {}, "renamed": {}, "todo": [], "removed": [],
         "blocked": [], "lists": []}
    for k in sorted(k for k in old_tr if k not in new_en):
        # Composer hints built by functions have no fixed English; they stay while Hermes still has the list.
        if k in set(extra) and list_root(k) in wanted:
            r["reuse"][k] = old_tr[k]
        else:
            r["removed"].append(k)
    for k, en in new_en.items():
        if k not in wanted:
            if re.search(r"\.\d+$", k):
                r["lists"].append(k)
            continue
        if k in old_tr and old_en.get(k) == en:
            r["reuse"][k] = old_tr[k]  # also when the English is empty: Turkish may need that sentence part
        elif not en.strip():
            continue
        elif k in blocked and old_en.get(k) == en or UNTRANSLATABLE.search(en):
            r["blocked"].append(k)
        elif k not in old_en and len({old_tr[g] for g in gone.get(en, [])}) == 1:
            r["renamed"][k] = gone[en][0]
        else:
            r["todo"].append(k)
    r["todo"].sort()
    return r


def smuggled(en, tr):
    """What the translation adds that the English does not have and a reader could not expect."""
    errors = []

    def added(rx, clean=lambda x: x):
        return collections.Counter(clean(m) for m in rx.findall(tr)) - collections.Counter(clean(m) for m in rx.findall(en))
    hidden = {c for c in tr if (unicodedata.category(c) in ("Cf", "Cs", "Co", "Cn", "Zl", "Zp") or c in FILLERS) and tr.count(c) > en.count(c)}
    if hidden:
        errors.append("görünmeyen veya yazı yönünü değiştiren karakter: " + ", ".join(sorted(f"U+{ord(c):04X}" for c in hidden)))
    urls = set(added(ADDRESS, lambda u: u.rstrip(".,;:!?)]}").lower()))
    urls = {u for u in urls if u not in {x.rstrip(".,;:!?)]}").lower() for x in ADDRESS.findall(en)}}  # naming it twice is fine
    if urls:
        errors.append("İngilizcede olmayan adres: " + ", ".join(sorted(urls)[:3]))
    tags = added(TAG)
    # A usage line's `<archive>` may be translated; one word for one word, and never into the name of an HTML element.
    free = sum((collections.Counter(TAG.findall(en)) - collections.Counter(TAG.findall(tr)))[t] for t in set(TAG.findall(en))
               if ARGUMENT.fullmatch(t) and t[1:-1].lower() not in HTML)
    words = [t for t in tags.elements() if ARGUMENT.fullmatch(t) and t[1:-1].split()[0].split("-")[0].lower() not in HTML]
    if sum(tags.values()) > len(words) or len(words) > free:
        errors.append("İngilizcede olmayan HTML etiketi: " + ", ".join(sorted(tags)[:3]))
    if added(ENTITY):
        errors.append("İngilizcede olmayan HTML karakter kodu: " + ", ".join(sorted(added(ENTITY))[:3]))
    if tr.count("](") > en.count("]("):
        errors.append("İngilizcede olmayan Markdown bağlantısı")
    commands = {x for x in LITERAL.findall(tr) if x not in en and x[0] in "`$-~"
                and ARGUMENT.sub("<>", x) not in {ARGUMENT.sub("<>", y) for y in LITERAL.findall(en)}}
    if commands:
        errors.append("İngilizcede olmayan komut veya kod: " + ", ".join(sorted(commands)[:3]))
    return errors


def check(en, tr, terms=()):
    """Errors and warnings for one translation."""
    if not isinstance(tr, str) or not tr.strip():
        return ["çeviri boş"], []
    errors, warnings = [], []
    want, have = PLACEHOLDER.findall(en), PLACEHOLDER.findall(tr)
    extra = sorted(set(have) - set(want))
    if extra:
        errors.append("İngilizcede olmayan yer tutucu: " + ", ".join("{%s}" % x for x in extra))
    for x in sorted(set(want) - set(have)):
        # "{0} file{1}": {1} only carries the English plural "s", which Turkish does not need.
        if re.search(r"[A-Za-z]\{%s\}(?![A-Za-z])" % x, en):
            warnings.append("çoğul eki yer tutucusu kullanılmamış: {%s}" % x)
        else:
            errors.append("eksik yer tutucu: {%s}" % x)
    for lit in sorted(set(LITERAL.findall(en))):
        if lit not in tr:
            errors.append(f"değişmeden kalması gereken bölüm yok: {lit}")
    errors += smuggled(en, tr)
    if MOJIBAKE.search(tr):
        errors.append("bozuk karakter kodlaması")
    if any(unicodedata.category(c) == "Cc" and c not in "\n\t" for c in tr):
        errors.append("denetim karakteri var")
    if unicodedata.normalize("NFC", tr) != tr:
        errors.append("Türkçe harfler birleşik (NFC) biçimde değil")
    if en.count("\n") != tr.count("\n"):
        errors.append("satır sayısı farklı")
    if (en[:1].isspace(), en[-1:].isspace()) != (tr[:1].isspace(), tr[-1:].isspace()):
        errors.append("baştaki veya sondaki boşluk farklı")
    m = ASCII_TURKISH.search(tr.lower())
    if m:
        errors.append(f"Türkçe harfler eksik: {m[0]}")
    for term in terms:
        if re.search(rf"\b{re.escape(term)}\b", en) and term not in tr:
            warnings.append(f"terim korunmamış: {term}")
    if tr == en and len(en.split()) > 3:
        warnings.append("metin İngilizceyle aynı")
    return errors, warnings


def check_all(new_en, translations, terms=()):
    errors, warnings = {}, {}
    for k, tr in translations.items():
        e, w = check(new_en.get(k, ""), tr, terms) if k in new_en else (["bu sürümde böyle bir anahtar yok"], [])
        if e:
            errors[k] = e
        if w:
            warnings[k] = w
    return errors, warnings

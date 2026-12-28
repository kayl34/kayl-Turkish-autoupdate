"""The button as an ordinary Hermes plugin: copied to <HermesHome>/plugins, switched on and removed with Hermes' own tools."""
import os
import shutil

from .common import SKILL, KtaError, remove_tree, run
from .updater import hermes_exe, redirected

PLUGIN = "kayl-turkish-autoupdate"
PARTS = ["plugin.yaml", "__init__.py", "SKILL.md", "README.md", "README.tr.md", "COMPATIBILITY.md", "CHANGELOG.md", "INSTALL.md", "PRIVACY.md",
         "LICENSE", "HERMES-AGENT-LICENSE.txt", "config.default.json", "scripts", "data", "dashboard", "desktop"]


def integrate(ctx):
    """Install or refresh the plugin folder. Hermes' own files are not changed."""
    target = ctx.home / "plugins" / PLUGIN
    if target.resolve() == SKILL:
        return {"plugin": str(target), "note": "zaten eklenti klasöründen çalışıyor"}
    if redirected(ctx.home.parent):
        raise KtaError("Bu komut, Windows'un AppData dosyalarını yönlendirdiği bir uygulamanın içinde çalışıyor (örneğin Claude masaüstü).")
    if target.is_symlink() or target.exists() and not (target / "desktop/plugin.js").exists():
        raise KtaError(f"{target} başka bir şeye ait görünüyor; üzerine yazılmadı.")
    ctx.state_dir.mkdir(parents=True, exist_ok=True)
    new = target.with_name("." + PLUGIN + ".new")
    remove_tree(new)
    new.mkdir(parents=True)
    for part in PARTS:
        source = SKILL / part
        if source.is_dir():
            shutil.copytree(source, new / part, ignore=shutil.ignore_patterns("__pycache__"))
        elif source.exists():
            shutil.copy2(source, new / part)
    if target.exists():
        remove_tree(target)
    os.replace(new, target)
    env = {**ctx.hermes_env(), "PYTHONIOENCODING": "utf-8"}
    code, out = run([hermes_exe(ctx), "plugins", "enable", PLUGIN], cwd=ctx.home, env=env, check=False, timeout=300)
    return {"plugin": str(target), "enabled": code == 0, "detail": out.strip()[-400:],
            "next": "Hermes'i yeniden açın. Düğme görünmezse: Hermes Market > Eklentiler > Yüklü > Türkçeleştir anahtarını açın."}

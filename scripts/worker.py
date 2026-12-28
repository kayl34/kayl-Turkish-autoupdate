#!/usr/bin/env python3
"""The independent updater. Started by the Turkish window after the user's approval; not meant to be started by hand."""
import argparse
import queue
import sys
import threading
import traceback
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ktalib import approval, launch, updater  # noqa: E402
from ktalib.auto import STEPS, Job  # noqa: E402
from ktalib.common import Context, KtaError, load_json, lock, write_text  # noqa: E402

LOG_STEPS = {"Yedek alınıyor": "backup", "Hermes v": "install", "Hermes Desktop derleniyor": "install",
             "Türkçe dil paketi": "install", "Kurulum doğrulanıyor": "check", "Kurulum başarısız": "rollback"}


class Window:
    """A small progress window for the minutes in which Hermes itself is closed. Without Tk the work goes on unseen."""

    def __init__(self, title):
        self.inbox, self.title = queue.Queue(), title

    def show(self, step, detail=""):
        self.inbox.put((STEPS.get(step, step), detail))

    def run(self, work):
        thread = threading.Thread(target=work)
        try:
            import tkinter
            from tkinter import ttk
            root = tkinter.Tk()
        except Exception:
            thread.start()
            thread.join()
            return
        root.title(self.title)
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", root.iconify)  # closing it must not stop an installation half way
        box = ttk.Frame(root, padding=24)
        box.grid()
        head = ttk.Label(box, text="Hazırlanıyor", font=("Segoe UI", 12, "bold"), width=46)
        head.grid(sticky="w")
        text = ttk.Label(box, text="", wraplength=420, justify="left")
        text.grid(sticky="w", pady=(6, 12))
        bar = ttk.Progressbar(box, mode="indeterminate", length=420)
        bar.grid()
        bar.start(15)
        ttk.Label(box, text="Hermes işlem bitince kendiliğinden açılır. Bilgisayarı kapatmayın.").grid(sticky="w", pady=(12, 0))

        def tick():
            while not self.inbox.empty():
                step, detail = self.inbox.get()
                head["text"], text["text"] = step, detail
            if thread.is_alive():
                root.after(200, tick)
            else:
                root.destroy()
        thread.start()
        tick()
        root.mainloop()
        thread.join()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--hermes-home", required=True)
    ap.add_argument("--state", required=True)
    ap.add_argument("--rollback")
    ap.add_argument("--tag")
    ap.add_argument("--mode", choices=("desktop", "update"))
    ap.add_argument("--approval", required=True)
    a = ap.parse_args()
    ctx = Context(a.hermes_home, a.state)
    job, lines = Job(ctx), []
    window = Window("Hermes Türkçe güncelleme" if not a.rollback else "Hermes önceki sürüme dönüş")

    def step(name, detail=""):
        job.write(step=name, detail=detail, fraction=0)
        window.show(name, detail)

    def log(text):
        lines.append(text)
        write_text(ctx.state_dir / "work" / "worker.log", "\n".join(lines) + "\n")
        step(next((s for start, s in LOG_STEPS.items() if text.startswith(start)), "install"), text.splitlines()[0])

    # The question comes first, on this screen and from this program: until a Yes nothing is closed or changed.
    job.write(step="confirm", detail="Bu bilgisayarda açılan onay penceresini yanıtlayın.", fraction=0)
    try:
        with lock(ctx):
            if a.rollback:
                consent = updater.authorize_rollback(ctx, updater.examine_rollback(ctx, a.rollback), a.approval)
            else:
                p = updater.examine(ctx, a.tag, a.mode, will_close=True)
                if p["blocked"]:
                    raise KtaError(" ".join(p["blocked"]))
                consent = updater.authorize(ctx, p, a.approval)
    except Exception as e:
        text = str(e) if isinstance(e, KtaError) else f"{type(e).__name__}: {e}"
        job.write(status="cancelled" if isinstance(e, approval.Declined) else "failed", error=text, detail="")
        return 1

    def work():
        gateway, closing, result = False, False, {}
        try:
            with lock(ctx):
                # The question may have stood open for a while. A plan that changed since then stops here, with Hermes still open.
                if a.rollback:
                    updater.still_approved_rollback(ctx, consent, a.rollback)
                else:
                    updater.still_approved(ctx, consent, a.tag, a.mode)
                closing = True
                step("close")
                gateway = launch.gateway_running(ctx)
                launch.close(ctx)
                if a.rollback:
                    step("rollback")
                    r = updater.rollback(ctx, a.rollback, approved=consent)
                    result = {"status": "rolled-back", "restored": r["restored"], "error": None}
                else:
                    r = updater.install(ctx, a.tag, a.mode, consent, log)
                    result = {"status": "done", "backup": r["backup"], "checks": r["checks"]}
                    try:
                        updater.prune_work(ctx, a.tag)
                    except Exception as e:  # only disk space; the installation is complete
                        lines.append(f"derleme klasörü silinemedi: {e}")
        except KtaError as e:
            result = {"status": "failed", "error": str(e)}
        except BaseException as e:
            result = {"status": "failed", "error": f"{type(e).__name__}: {e}"}
            lines.append(traceback.format_exc())
        finally:
            write_text(ctx.state_dir / "work" / "worker.log", "\n".join([*lines, str(result)]) + "\n")
            try:
                if closing:
                    window.show("reopen")
                    job.write(step="reopen", detail="")
                    launch.reopen(ctx, gateway)
            finally:
                job.write(fraction=1, detail="", **result)

    window.run(work)
    return 0 if load_json(job.path)["status"] in ("done", "rolled-back") else 1


if __name__ == "__main__":
    sys.exit(main())

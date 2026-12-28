#!/usr/bin/env python3
"""Quiet release check for a scheduled job: prints one Turkish message when there is something to do, else nothing.

No model call and no change. Optional: copy it to <HermesHome>/scripts/ and set SKILL below (see README).
"""
import json
import os
import subprocess
import sys
from pathlib import Path

SKILL = os.environ.get("KTA_SKILL") or str(Path(__file__).resolve().parents[1])
MESSAGES = {
    "prepare": "Türkçe paketi hazırlamamı isterseniz söyleyin.",
    "translate": "Türkçe paketin eksik çevirileri var.",
    "ask-user": "Türkçe paketi hazır; kurulum için onayınız gerekiyor.",
    "fix-patches": "Türkçe Desktop yaması bu sürüme uymuyor, elle uyarlanmalı.",
}

p = subprocess.run([sys.executable, os.path.join(SKILL, "scripts", "kta.py"), "check", "--quiet"],
                   capture_output=True, encoding="utf-8")
if p.returncode:
    sys.exit(p.stderr.strip() or "Türkçe paket denetimi başarısız")
if p.stdout.strip():
    r = json.loads(p.stdout)
    sys.stdout.reconfigure(encoding="utf-8")
    if r["target"] == r["installed"]:
        print(f"Hermes {r['installed']} için Türkçe paket kurulu değil. {MESSAGES[r['action']]}")
    else:
        print(f"Hermes {r['target']} yayımlandı (sizde {r['installed']}). {MESSAGES[r['action']]}")

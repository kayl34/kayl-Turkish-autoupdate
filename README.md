# 🇹🇷 Hermes in Turkish

[![INSTALL OR UPDATE](docs/install-update.svg)](https://kayl34.github.io/kayl-Turkish-autoupdate/guncelle.html#en)

Press the button, open Hermes with the button on that page, and choose **Install**; the installer that opens does the rest. It always installs on this
computer, also while Hermes is connected to a remote machine (VPS).
It is the same button for a first installation and for an older version. Later updates arrive in the 🇹🇷 window inside Hermes.

![Kayl Turkish AutoUpdate v1.2.1: Hermes Desktop in Turkish with the 🇹🇷 Türkçeleştir button and the update window](docs/kayl-Turkish-autoupdate-v1.2.1.png)

*Example update screen, taken on a test installation. The version numbers in it are examples.*

## Kayl Turkish AutoUpdate

**Free Turkish language pack and safe update skill for Hermes Desktop.**
Developed by **İlkay Engin · Firstmoon Projects** · License: MIT · Türkçe: [README.tr.md](README.tr.md)

Independent community work, not affiliated with or endorsed by Nous Research.

## New in 1.2.2

- Works with Hermes v1.1.3; patches adapt to changed Hermes code without forcing anything.
- 793 new or changed texts, plus 350 for agent chats, group chats and Kanban (built-in texts need the optional step in the 🇹🇷 window).
- Plugin updates from the 🇹🇷 window; a corrected language pack can be reinstalled.
- The installer shows security scan warnings and asks again. 161 tests pass on Windows.

[Release notes and known limits](https://github.com/kayl34/kayl-Turkish-autoupdate/releases/tag/v1.2.2)

## What it does

- Watches the official stable Hermes releases; ignores canary, beta and rc builds.
- Says so and rebuilds nothing when a release only changes the CLI/Gateway.
- Compares the old and new English texts, keeps unchanged translations **exactly**, and translates only new or modified ones.
- The Hermes model you already use does the translating; no separate translation API.
- Validates the package, shows a Turkish summary, and **never installs without your approval**.
- Backs up first and returns to the previous working state by itself if anything fails.

## Requirements

Python 3.10+, git and an installed Hermes Agent. Desktop source builds use the Node.js and pnpm that Hermes itself installed.

## One click

With the plugin installed, Hermes Desktop shows **🇹🇷 Türkçeleştir** (in an English Hermes: 🇹🇷 Turkish / Türkçeleştir) in the status bar,
to the left of the workspace (`root`) chip. Its window shows the installed Hermes version, the Turkish pack and the newest stable release.

1. **Güncellemeyi hazırla** (prepare): compares the versions, translates only new and changed texts with the model you already use, and
   builds and tests the package in a separate folder. Hermes stays open; installed files are not touched.
2. **Summary**: what is kept, translated and installed.
3. **Onayla ve kur** (approve and install): a question opens on this computer; after **Evet** (yes) Hermes closes, a backup is made, exactly the approved version is installed and checked, and
   Hermes opens again. If anything fails, the previous version comes back by itself.

No terminal is needed. A dot on the button means something is waiting. The last installation can be undone in the same window.
Installation, removal and first start: [INSTALL.md](INSTALL.md).

| Hermes installation | What the button does |
|---|---|
| Windows, from source (the standard installation) | updates Hermes and the Turkish pack together |
| ready-made package (no source folder), Linux, macOS | installs the language pack only; Hermes' own updater updates Hermes |
| Hermes updated by another guard | language pack only |

Also while connected to a remote Hermes (VPS), the button updates the Hermes **on this computer**; the remote one is updated separately.

## Support

The project is free and stays free; no feature is paid. If you like, you can support the developer:

**[☕ Buy me a coffee](https://buymeacoffee.com/firstmoon)**

The same button ("☕ Bana bir kahve ısmarla") is at the bottom of the window. Support is entirely voluntary and does not affect updates.
The button only opens the page in your browser when clicked; nothing connects to it by itself. The address is the setting `support_url`;
when it is empty the button is inactive.

## Privacy

- **No** personal data, telemetry, usage statistics or device information is collected; nothing is sent to the developer.
- Chats, memory, passwords, API keys, sign-ins and private files are not sent to any outside service.
- The AI model you configured receives only the interface texts to translate and short example translations from the package.
- The coffee page opens only when you click the button.

Every connection and what it sends: [PRIVACY.md](PRIVACY.md).

## Install as a skill

Copy this folder into Hermes' skills folder and restart Hermes:

- Windows: `%LOCALAPPDATA%\hermes\skills\kayl-turkish-autoupdate`
- Linux/macOS: `~/.hermes/skills/kayl-turkish-autoupdate`

`python scripts/kta.py integrate`, run once, adds the button; you can also ask Hermes to do it. Then ask Hermes: "Make Hermes Desktop Turkish" or "Update the Turkish pack".
If Hermes runs on another machine (VPS), install the skill there: Desktop gets the pack from the Hermes it connects to.

## Command line

```
python scripts/kta.py check                      # is there a new stable release?
python scripts/kta.py prepare                    # compare, list missing texts, build the package
python scripts/kta.py todo v1.0.8                # texts to translate
python scripts/kta.py import v1.0.8 answer.json  # validate and store translations
python scripts/kta.py test v1.0.8 --full         # real Desktop build in an isolated folder
python scripts/kta.py plan v1.0.8 --mode pack    # Turkish summary and approval code (changes nothing)
python scripts/kta.py install v1.0.8 --mode pack --approval CODE
```

| Mode | What changes | For |
|---|---|---|
| `pack` | only `locales/tr.desktop.yaml` | ready-made Desktop, or a VPS backend |
| `desktop` | pack, source patches, Desktop build | source installs already on the right version |
| `update` | moves Hermes to exactly the approved release (never a newer one), then the `desktop` steps | source installs, everything in one go |

Afterwards fully restart Hermes and choose **Settings > Appearance > Language > Türkçe**.

## Notifications (optional)

The skill never touches your scheduled jobs by itself. To be told about new versions, copy `scripts/watch.py` to
`<Hermes>/scripts/kta_watch.py`, set `SKILL` in it to the skill folder, and add:

```
hermes cron create "0 10 * * *" --name turkce-paket --no-agent --script kta_watch.py
```

It makes no model call, installs nothing, and stays silent unless there is something to do.

## Backup and rollback

Windows: run `install` and `rollback` in a normal PowerShell window, not inside a packaged app such as Claude Desktop. Windows
redirects AppData there and the package installation fails with "os error 32"; `plan` detects this and refuses mode `update`.

`kta.py backups` lists backups; `kta.py rollback [DIR]` returns to one (default: before the last installation).

- Chats and memory written after the installation are kept. `--restore-db` also restores the databases and loses them.
- Replaced files are not deleted; they stay in the backup's `failed-…` folder.
- Backups are in `<Hermes>/kayl-turkish/backups`. An `update` backup includes your settings and `.env`: **do not share it.**
- The last 5 backups are kept (`keep_backups`).
- Only your account, SYSTEM and administrators can open the backup folder. If that cannot be set (such as on a FAT/exFAT drive), installation and rollback stop.
- Only backups that are proven unchanged since they were made are restored. Backups of versions before 1.2.1 have no such proof; their files stay, but the
  tool does not restore them.

## Approval

Installation and rollback, also when started by a command, need a **Yes** on this computer's own screen. The approval code works once, for
15 minutes, and only for what was shown. A remote connection or another agent cannot answer the question. On a server without a screen
(Linux) it is asked in the terminal where you run the command.

## Another update guard

If a tool such as UpdateGuard updates your Hermes, the skill detects it and refuses mode `update`; hand the package over with
`kta.py export v1.0.8 NEW_DIR`. If it is not detected, set `"core_update_owner": "name"` in `config.json`.

## Settings

Leave `config.default.json` alone; put your own values in `<Hermes>/kayl-turkish/config.json`.

## Known limits

- With only the language file installed, some texts built into the program ("Ask Hermes anything") stay English. On a Windows source installation the
  window offers to make them Turkish too; Hermes Desktop is rebuilt for that.
- A few conditional texts and some lists cannot be expressed in a language pack and stay English.
- Patches adapt piece by piece to changed Hermes code; a change whose place is not certain is never forced. A view that Hermes rewrote stays English
  there and is named before the approval. If an essential file does not fit, the preparation stops before any translation, without using quota.
- Packages are protected against corruption by sha256 but are not digitally signed. Download them from a source you trust.
- Tested environments: [COMPATIBILITY.md](COMPATIBILITY.md)

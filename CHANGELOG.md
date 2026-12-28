# Changelog

## 1.2.1 (2026-12-28), first public release: changes after the second security review
- A backup is restored only if it is proven unchanged: the SHA-256 of its record is also kept outside the backup, next to Hermes, in a closed folder.
  Backups of earlier versions have no such proof and are refused; their files are not touched.
- Permissions that cannot be set stop every backup, installation and rollback; no error is passed over. All work folders are closed to other accounts.
- Restored files are compared with the backup's record, not only with the backup.
- After the user's Yes the plan is checked once more before Hermes is closed. A changed plan or backup stops there, with Hermes still open. The approval
  also covers the settings.
- The user's own wording in the language file is never used as an example for the model.
- `PRIVACY.md`: every connection and what it sends.

## 1.2.0 (not published): changes after the independent security review
- Release source runs only after GitHub, the cached tag and the package manifest named the same commit; every tree is made anew.
- Builds, tests, Git and Hermes' own update commands get a short list of environment variables; keys and tokens are not on it.
- Installation and rollback need a one-time code (15 minutes, bound to operation, package, commit, installed version and backup) **and** a Yes in
  a window of the operating system on this computer. Requests that come through a relay or from another address are refused.
- Backups are closed to the computer's other accounts with real NTFS permissions, checked file by file; otherwise no backup with keys is made.
- `backup.json` is not trusted: no path outside, no link or junction, no unlisted file, only this Hermes' own source folder. Backups hold real
  copies instead of hard links.
- Free disk space is checked first; an unfinished backup is never offered; an installation or rollback that was cut off is remembered,
  blocks further installations and can be undone again.
- The content of the user's own plugins and skills is compared before and after an update, not only their names.
- Translations cannot add addresses, HTML, Markdown links, commands or invisible/direction-changing characters.
- Test failures that disappear on repetition are reported before the approval; crashes and unknown compiler errors are never ignored.
- The installed language file itself is compared with the package; own wording in it is named before it is replaced.
- Fixed: changed source files with Turkish letters in their names were missing from backups.

## 1.1.0 (not published)
- `🇹🇷 Türkçeleştir` button and window in Hermes Desktop, as an ordinary Hermes plugin (no change to Hermes' own files).
- Automatic translation of new and changed texts with the user's active model; refused answers are asked again with the reason, accepted
  ones are remembered.
- Independent updater: closes Hermes, installs the approved version, checks it, returns to the previous version on failure, reopens Hermes.
  It runs from its own copy of the scripts and of Python, so no file it replaces is in use.
- An installation cut off by a power failure is recognised, and its backup is offered in the window.
- "Durdur" (stop) ends a running build at once, with every program it started.
- The button works with gateways that serve several profiles; the model call reads only the Hermes profile's own credentials.
- A window connected to a remote Hermes also uses the Turkish texts installed on this computer.
- A patch that conflicts only in test files no longer stops an update.
- The check for local source changes no longer reads every source file (27 minutes became seconds on a slow disk).
- `kta.py integrate`; `location.json` for a state folder on another drive; voluntary support link (`support_url`, https://buymeacoffee.com/firstmoon).
- Turkish packages for Hermes v1.1.0 and v1.1.1, translated by this automatic process.

## 1.0.0 (not published)
- First version of the `kayl-turkish-autoupdate` skill: release check, incremental translation, Builder, Updater, rollback.
- Built on Hermes Agent Turkish Language Pack 1.0.6 (`build_pack.py`, `dump-en.mjs`, seven Desktop patches).
- Turkish packages for Hermes v1.0.6, v1.0.7 and v1.0.8.
- Fixed compared with the 1.0.6 tools: a translation is reused only if the English text *shown to the user* is unchanged
  (redesign wording included), so an old translation can no longer stay silently after its English changed.
- Mode `update` installs only the approved release: its commit must match the package and GitHub's API, a newer release is just
  recorded as `next_candidate`, and an unreachable source or a moved tag stops it before anything changes.
- Optional `source_mirror`: a local Git copy asked before the official repository (same commit check).
- Rolling back an `update` also lets Hermes rebuild its own parts for the restored version (about 10 minutes), and a running
  gateway or terminal blocks the installation.
- Mode `update` refuses to start inside a packaged Windows app (redirected AppData made package installs fail).
- An installation stops and rolls back at the first dependency error; read-only files and other drives no longer stop a rollback.

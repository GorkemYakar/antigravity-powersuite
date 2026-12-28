# Changelog

All notable changes to **Antigravity PowerSuite** are documented in this file.

## [1.1.0] - 2026-12-28

### Added
- Modular installers for both Windows (`install.ps1 -Modules ...`) and Linux/macOS (`install.sh`), defaulting to `quota-guard` only.
- Clean uninstallers (`uninstall.ps1`, `uninstall.sh`) with optional `--keep-config` / `-KeepConfig` backup.
- Zero-dependency Python `unittest` suite (`tests/test_hooks.py`) and cross-platform GitHub Actions CI (`ubuntu-latest` + `windows-latest`).
- Full `Credits & Acknowledgements` section and onboarding guide for upstream [Graphify](https://github.com/Graphify-Labs/graphify) and Telegram `@BotFather` setup in `README.md`.

### Fixed
- `shutdown_telegram_hook.py`: no longer intercepts shutdown commands when the hook is unconfigured (returns `allow` cleanly); improved Linux (`systemctl poweroff`) and macOS (`osascript`) shutdown handling.
- `lazy-graphify.ps1`: removed silent auto-install of `graphifyy`; now exits cleanly with `[GRAPHIFY_STATUS] NOT_INSTALLED` and install instructions.
- `quota_guard_hook.py`: added `/opt/homebrew/bin/agy` lookup for Apple Silicon macOS.

## [1.0.0] - 2026-12-28

### Added
- Initial public release with `quota-guard`, `shutdown-telegram`, and `lazy-graphify` modules packaged as a native Google Antigravity plugin.

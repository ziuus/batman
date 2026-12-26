# BATMAN — Battery Manager CLI

BATMAN is a minimal, auditable command-line utility to read battery state and toggle Lenovo-style "conservation" charging mode via the kernel sysfs interface. The tool is intentionally small, portable, and scriptable so it can be reviewed and packaged easily.

> Building this in the open — if it saves you time, a star helps others find it.
> Found a bug, or have an idea? [Open an issue](https://github.com/ziuus/batman/issues).
> Bug reports with your laptop model and sysfs paths help most.

## Motivation
Modern laptops may provide a "conservation" mode that limits charging to prolong battery lifespan. BATMAN provides a tiny, transparent interface to:
- Query battery capacity and charging status
- Enable/Disable/Toggle conservation mode
- Be safely included in scripts, packages, and automated workflows

## Features
- Single-file CLI (`batman`) with no runtime dependencies beyond bash
- Discovers battery and threshold interfaces under Linux sysfs. Actual support depends on the kernel driver and laptop firmware; the listed vendors are not a tested device matrix.
- Multi-vendor hardware threshold support:
  - **Standard Linux kernel 5.4+**: `/sys/class/power_supply/*/charge_control_end_threshold` (ASUS, Lenovo ThinkPad, Framework, System76, Dell, Apple Silicon, Sony, LG Gram, Samsung Galaxy Book, etc.)
  - **Lenovo IdeaPad / Legion / Yoga ACPI**: `ideapad_acpi` conservation mode
  - **Samsung**: `battery_life_extender`
  - **Huawei**: `huawei-wmi` charge thresholds
- Commands: `status`, `enable/on [pct]`, `disable/off`, `set <pct>`, `toggle/80`, `interactive`, `help`
- Native hardware charge limit support on kernel ACPI (set directly to 60%, 80%, etc.) with software 75-80% daemon fallback for binary-only ECs
- Environment-variable overrides for sysfs paths (for testing or alternate hardware)
- CI builds release artifacts (.tar.gz and .deb) and publishes checksums

## Supported hardware
BATMAN discovers battery devices and vendor-specific threshold interfaces in sysfs. When autodetecting, it prefers a battery with capacity, status and a native charge threshold together, and reports the selected battery path. Explicitly selecting a battery never borrows another battery's native threshold; a standard threshold override selects that same battery unless conflicting paths were provided (which are rejected). Vendor-specific platform controls may apply system-wide rather than to one battery. This selection policy does not imply support for every laptop or control driver.

Known interface paths include:
- Standard kernel charge threshold: `/sys/class/power_supply/*/charge_control_end_threshold`
- Lenovo IdeaPad ACPI: `/sys/bus/platform/drivers/ideapad_acpi/*/conservation_mode`
- Samsung battery life extender: `/sys/devices/platform/samsung/battery_life_extender`
- Huawei charge thresholds: `/sys/devices/platform/huawei-wmi/charge_thresholds`

If your hardware exposes a non-standard sysfs node, BATMAN can be configured by overriding `CONSERVATION_MODE=/path/to/sysfs`. An override named `charge_control_end_threshold` uses the standard kernel percentage interface. Other overrides retain the binary 0/1 convention; do not point them at a different kind of control file.

`set <pct>` supports integer values 1–100 only on the standard kernel percentage interface. On other interfaces it reports unsupported and does not change charging mode or start a limiter. For binary hardware, use `enable`, `disable`, or `toggle` explicitly.

Similarly, `enable [pct]` (or `on [pct]`) accepts an explicit integer percentage only on the standard kernel percentage interface. Invalid, empty, unsupported or surplus arguments are rejected without changing charging mode, rather than silently substituting a fixed vendor cap. Use `batman enable` with no percentage for the hardware’s native conservation setting.

The [kernel ABI](https://www.kernel.org/doc/html/latest/admin-guide/abi-testing.html) notes that individual drivers may support only certain percentages, and can round accepted requests. Standard threshold updates read back the value; an exact mismatch or unreadable value is reported with a nonzero exit code, even when the write succeeded. No automatic rollback is attempted because the driver may already have applied a different limit; use `batman status` to inspect its reported value.

## Quick usage

Show status:
```bash
batman status
```

Enable conservation mode (may require sudo):
```bash
sudo batman enable
# or
sudo batman on
```

Disable conservation mode:
```bash
sudo batman disable
# or
sudo batman off
```

Toggle mode:
```bash
batman toggle
```

Interactive menu:
```bash
batman interactive
```

Help:
```bash
batman help
```

## Installation

Option A — Install from a verified release tarball

Open [BATMAN releases](https://github.com/ziuus/batman/releases) and download
matching `batman-<tag>.tar.gz`, `batman-<tag>.deb` and
`checksums-<tag>.sha256` for the same release. For releases produced by the
corrected packaging workflow, verify both exact filenames in your download
folder before extraction (`<tag>` is the release tag, e.g. `v1.0.7`):

```bash
read -r -p 'Enter the downloaded release tag: ' TAG
sha256sum -c "checksums-${TAG}.sha256" &&
  tar -xzf "batman-${TAG}.tar.gz" &&
  sudo install -m 0755 batman /usr/local/bin/batman
```

**Older release warning:** v1.0.7's published checksum manifest contains an
absolute CI path and only a .deb entry, so the above direct verification
cannot validate its artifacts. For that release compare each desired file's
`sha256sum` against the corresponding SHA-256 shown by GitHub in the release
asset list, or use the reviewed checkout installer in Option B. Do not
install after a failed checksum check. The workflow fix does not rewrite
previously published release assets.

Option B — Use included installer (developer)
```bash
# idempotent, install without sudo into your user-owned prefix
./install.sh --prefix="$HOME/.local" --no-sudo
```

Option C — Build a local Debian package (no installation)
```bash
bash scripts/build-deb.sh ./out dev
dpkg-deb --contents ./out/batman-dev.deb
```

The corrected Debian package owns `/usr/bin/batman` with root ownership in
the archive. Manual tar/source installations remain separate in
`/usr/local/bin` or `~/.local/bin`; the new package contains no migration
script that removes or overwrites those manual copies. If several commands
are present, use `type -a batman` to see which takes precedence, or invoke
`/usr/bin/batman status` to deliberately use the Debian-installed copy.

**Upgrading an older .deb:** previous BATMAN packages owned
`/usr/local/bin/batman`. The package manager normally removes an obsolete
package-owned file during an upgrade, even if it was manually replaced.
Check `dpkg-query -S /usr/local/bin/batman` before upgrading and back up
any custom copy you want to keep outside that old package-owned path.
Do not delete manual files merely to switch to the new package.

Notes
- Prefer verifying SHA256 checksums before installing binary artifacts.
- The repo includes an `install.sh` convenience script for local installs. It can be called from any working directory; keep `batman` alongside it. Ensure your user prefix's `bin` directory is on `PATH` (for example, `export PATH="$HOME/.local/bin:$PATH"`).

## Environment overrides (useful for testing)
To run BATMAN against alternative or mocked sysfs paths, set one or more environment variables:
- CONSERVATION_MODE — explicit path to the standard `charge_control_end_threshold` node or a compatible binary conservation node
- BATTERY_CAPACITY — path to battery capacity (defaults to the selected battery's `capacity` file)
- BATTERY_STATUS — path to battery status (defaults to the selected battery's `status` file)
- BATMAN_SYSFS_ROOT — override the sysfs discovery root (defaults to `/sys`; useful for isolated mock fixtures)
- LIMIT80_HI / LIMIT80_LO / LIMIT80_INTERVAL — 80% limiter tunables (defaults 80, 75, 20s)
- LIMIT80_PIDFILE / LIMIT80_LOG / LIMIT80_STATE — limiter state files (defaults in /tmp)

Example:
```bash
CONSERVATION_MODE=/tmp/mock/conservation_mode \
BATTERY_CAPACITY=/tmp/mock/capacity \
BATTERY_STATUS=/tmp/mock/status \
./batman status
```

## How it works (brief)
- Reads battery capacity and status from the configured `BATTERY_CAPACITY` and `BATTERY_STATUS` sysfs files.
- Reads/writes the selected threshold or conservation interface. Standard kernel percentage thresholds use 1–100 commands, with 100 for full charge; recognized binary controls use 0/1. Vendor-specific interfaces may use other formats.
- If direct write is not permitted, the script falls back to using `sudo tee` when appropriate (user will be prompted for password).

## Development & testing
- Script language: bash (shebang: `#!/usr/bin/env bash`)
- Linting: run `shellcheck batman`
- Smoke tests in CI use mocked sysfs files so CI runs on runners without real battery hardware
- To run the included smoke test locally, run `python3 -m unittest discover -s tests -v` (installer and mocked CLI threshold regressions, no hardware writes), or set env overrides and run `./batman status`

## CI / Packaging (what the repo provides)
- GitHub Actions run shellcheck, a mocked smoke test, and package artifacts:
  - `batman-<tag>.tar.gz`
  - `batman-<tag>.deb`
  - `checksums-<tag>.sha256` (both exact public filenames; verified before release creation)
- Releases attach artifacts automatically on tag push (see workflow file).

## Troubleshooting
- "Path not found" errors: ensure your battery and vendor sysfs paths exist or use environment variable overrides.
- Permission denied on writes: use `sudo batman enable` or adjust udev rules if you want non-root access.
- Unexpected output: run `batman help` and verify the default sysfs variables used.

## Security & safety notes
- BATMAN writes to kernel sysfs and can affect charging behavior. Use with care.
- Do not run arbitrary install scripts from the internet without verifying release checksums.
- Consider reviewing the `batman` script before installation — it is intentionally small to simplify auditing.

## Contributing
- Follow the guidelines in `CONTRIBUTING.md`.
- Keep changes small and test with the included smoke tests.
- Use `shellcheck` and preserve the simple, auditable design.

## License
- MIT — see `LICENSE` for the full text.

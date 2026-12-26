# Cinder

Cinder is a GNOME app that debloats Amazon Fire tablets over USB. It is one
AppImage with everything inside, including `adb`.

It works with one tablet so far: the **Fire HD 10 (2021)**, model KFTRWI, on
Fire OS 7. On any other Fire tablet there are no profiles, only a switch for each
app and a warning, because nobody has checked what is safe to turn off there.

Cinder is not related to [libcinder](https://github.com/cinder/Cinder), the C++
creative-coding library.

## What it does

- **Debloat:** pick a profile (Minimal, Balanced or Aggressive) or single apps.
  Each one says what you lose. Apps are turned off, never uninstalled, and the
  parts that the tablet needs are locked.
- **Snapshots:** Cinder saves the state of the tablet before every change.
  Restore puts it back with one click.
- **Preview:** you see the exact `adb` commands before they run. If one fails,
  Cinder stops there and offers to restore. Everything goes into a log.
- **Google Play:** Cinder links to the right version of each of the four files on
  APKMirror. You download them there and add them, and Cinder installs them in the
  right order, but only if Google signed them. Where the certificate fingerprint
  comes from is in [`data/play-signers.json`](data/play-signers.json).
  Three limits come with this, and Cinder can't lift them:
  - Fire OS makes Amazon's Parental Controls the tablet's profile owner, a role that
    companies use to manage devices. That is probably why Google may ask for a work
    account when you sign in, and why the Gemini app says that it doesn't support
    work profiles. Gemini's website works.
  - Family Link can't supervise the tablet. Fire OS only lets apps built into the
    system do that, and here Google Play is an added app.
  - An account supervised by Family Link can use the Play Store, but while it is on
    the tablet, Google refuses it in Chrome. Signing in only on a website works, but
    Family Link's website limits don't apply then.
- **Private DNS:** send the tablet's name lookups to a server that you choose.

## Install

1. Download the AppImage from the
   [releases page](https://github.com/hfzwhd/cinder/releases), make it
   executable, and open it. It needs a 64-bit Intel or AMD computer with Linux.
2. On the tablet, open Settings > Device Options > About Fire Tablet and tap
   Serial Number seven times. Then turn on USB debugging in Developer Options.
3. Plug the tablet in, and tap Allow on it.

If Cinder has no permission to use the tablet, install your distro's USB rules:
`android-sdk-platform-tools-common` on Ubuntu and Debian, `android-udev` on
Arch, `android-tools` on Fedora.

## Undo it by hand

You don't need Cinder to undo what it did, only `adb` on any computer.

Turn one app back on:

```sh
adb shell pm enable --user 0 com.amazon.kindle
```

Turn on everything that is off. This includes anything you turned off in some
other way:

```sh
for p in $(adb shell pm list packages -d --user 0 | tr -d '\r' | cut -d: -f2); do
  adb shell pm enable --user 0 "$p"
done
```

Put private DNS back to how it was on a new tablet:

```sh
adb shell settings delete global private_dns_mode
adb shell settings delete global private_dns_specifier
```

Wait 15 seconds, so that the tablet can save the changes. Then restart it with
`adb reboot`.

If the screen doesn't work, `adb` usually still does, as long as this computer
was allowed before. If `adb` doesn't work either, a factory reset turns all the
apps back on. It also **erases everything on the tablet**: hold the power and
volume down buttons with the tablet off until the recovery menu shows, then
choose to wipe data.

Snapshots are plain JSON files in `~/.local/share/cinder/snapshots/`, and the log
is `~/.local/state/cinder/commands.log`.

## Development

Cinder is written in Python with GTK 4 and libadwaita. To build and run it on
Ubuntu 26.10:

```sh
sudo apt install meson blueprint-compiler gettext libglib2.0-dev-bin python3-gi gir1.2-adw-1 adb
meson setup _build --prefix="$HOME/.local"
meson install -C _build
~/.local/bin/cinder
```

Checks:

```sh
uv run ruff check
uv run ruff format --check
uv run pytest tests/core    # no display or tablet needed
python3 -m pytest tests/ui  # needs a desktop, pytest and xdotool
```

`tests/ui` opens the real window, and finds it only on X11 or through
`xvfb-run`. The tests use a pretend tablet and never touch a real one.

## AppImage

GitHub Actions builds the AppImage in an Arch Linux container on every push,
using [quick-sharun](https://github.com/pkgforge-dev/Anylinux-AppImages) pinned
to a commit and checksum. It then opens the AppImage on plain Ubuntu, Fedora,
Debian and Arch images, on both X11 and Wayland. The scripts are in
[`packaging/`](packaging).

## Releases

Pushing a tag such as `v0.1.0`, with the same number in `VERSION`, runs every
check and then publishes the AppImage with its SHA-256.

## Credits

Cinder is inspired by [Fire-Tools](https://github.com/mrhaydendp/Fire-Tools) by
mrhaydendp. Its code and package data are its own.

The symbolic icons come from
[adwaita-icon-theme](https://gitlab.gnome.org/GNOME/adwaita-icon-theme) by the
GNOME Project, under CC BY-SA 3.0 or LGPL-3.0.

## License

[GPL-3.0](COPYING)

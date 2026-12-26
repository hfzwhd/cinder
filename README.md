# Cinder

Cinder is a GNOME app that debloats Amazon Fire tablets over USB. It is one
AppImage with everything inside, including `adb`.

**Cinder is in early development. The window opens, but it does nothing yet.**

It is being built for the Fire HD 10 (2021) and is not related to
[libcinder](https://github.com/cinder/Cinder), the C++ creative-coding library.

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
`xvfb-run`.

## AppImage

GitHub Actions builds the AppImage in an Arch Linux container on every push,
using [quick-sharun](https://github.com/pkgforge-dev/Anylinux-AppImages) pinned
to a commit and checksum. It then opens the AppImage on plain Ubuntu, Fedora,
Debian and Arch images, on both X11 and Wayland. The scripts are in
[`packaging/`](packaging).

## Credits

Cinder is inspired by [Fire-Tools](https://github.com/mrhaydendp/Fire-Tools) by
mrhaydendp. Its code and package data are its own.

## License

[GPL-3.0](COPYING)

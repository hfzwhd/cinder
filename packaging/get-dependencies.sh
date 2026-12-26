#!/bin/sh
# Prepare an Arch Linux container for make-appimage.sh: install the packages
# that go into the AppImage, fetch quick-sharun, and install Cinder to /usr.
set -eu

cd "$(dirname "$0")/.."

# To update quick-sharun, change both lines together. quick-sharun itself pins
# and checks everything it downloads.
QUICK_SHARUN_COMMIT=c9e4dcf704d9160b54e1070d9c805b470d39cfed
QUICK_SHARUN_SHA256=b2e22df0f7d6a76ce9127baae942d13cbc779d3feace25bf1012e58a184e0b6f

BUILD_PACKAGES='blueprint-compiler meson'

pacman -Syu --noconfirm --needed \
	android-tools \
	base-devel \
	dbus \
	desktop-file-utils \
	libadwaita \
	patchelf \
	python-gobject \
	wget \
	xorg-server-xvfb \
	zsync \
	$BUILD_PACKAGES

wget -qO /tmp/quick-sharun \
	"https://raw.githubusercontent.com/pkgforge-dev/Anylinux-AppImages/$QUICK_SHARUN_COMMIT/useful-tools/quick-sharun.sh"
echo "$QUICK_SHARUN_SHA256  /tmp/quick-sharun" | sha256sum -c -
install -m 755 /tmp/quick-sharun /usr/local/bin/quick-sharun

meson setup /tmp/cinder-build --prefix=/usr
meson test -C /tmp/cinder-build --print-errorlogs
meson install -C /tmp/cinder-build

# The AppImage gets every installed Python module, so remove the build tools.
pacman -Rns --noconfirm $BUILD_PACKAGES

#!/bin/sh
# Turn the Cinder installed in /usr into dist/Cinder-<version>-x86_64.AppImage.
# Run get-dependencies.sh first.
set -eu

cd "$(dirname "$0")/.."

app_id=io.github.hfzwhd.Cinder
version=$(cat VERSION)

export ARCH=x86_64
export VERSION="$version"
export OUTPATH="$PWD/dist"
export OUTNAME="Cinder-$version-x86_64.AppImage"
export DESKTOP="/usr/share/applications/$app_id.desktop"
export ICON="/usr/share/icons/hicolor/scalable/apps/$app_id.svg"

export DEPLOY_PYTHON=1
# Use the graphics drivers of the computer it runs on. GTK draws in software
# where there are none.
export USE_HOST_DRIVERS=1

quick-sharun \
	/usr/bin/cinder \
	/usr/share/cinder \
	/usr/bin/adb \
	/usr/lib/libgtk-4.so* \
	/usr/lib/libadwaita-1.so*

quick-sharun --make-appimage

(cd dist && sha256sum "$OUTNAME" > "$OUTNAME.sha256")

#!/bin/bash
# Check that the AppImage works on a distro with nothing installed on it.
#
#   packaging/check-appimage.sh dist/Cinder-*.AppImage fedora:latest
#
# The app runs in the distro's plain container image. The X and Wayland servers
# run out here. The container only borrows this computer's fonts, because every
# desktop has some and these images have none. Needs docker, Xvfb, xdotool,
# ImageMagick, weston and a font. Leaves a picture in screenshots/.
set -euo pipefail

appimage=$(realpath "$1")
image=$2
app_id=io.github.hfzwhd.Cinder
name=${image//[:\/]/-}
work=$(mktemp -d)
container="cinder-check-$name-$$"
mkdir -p screenshots

cleanup() {
	docker rm -f "$container" >/dev/null 2>&1 || true
	jobs -p | xargs -r kill 2>/dev/null || true
	wait || true
	rm -rf "$work"
}
trap cleanup EXIT

fail() {
	echo "FAIL ($image): $*" >&2
	docker logs "$container" 2>&1 | tail -n 60 >&2 || true
	exit 1
}

# in_distro <docker options> -- <command>
in_distro() {
	local options=()
	while [ "$1" != -- ]; do options+=("$1"); shift; done
	shift
	docker run --user "$(id -u):$(id -g)" \
		--env HOME=/tmp/home --env APPIMAGE_EXTRACT_AND_RUN=1 \
		--volume "$appimage:/cinder.AppImage:ro" \
		--volume /usr/share/fonts:/usr/share/fonts:ro \
		"${options[@]}" "$image" "$@"
}

wait_for() {
	for _ in $(seq 60); do
		if "$@" >/dev/null 2>&1; then return 0; fi
		sleep 0.5
	done
	return 1
}

running() {
	[ "$(docker inspect -f '{{.State.Running}}' "$container")" = true ]
}

# The containers have no session bus, so that one warning is expected.
no_warnings() {
	! docker logs "$container" 2>&1 |
		grep -E '(WARNING|CRITICAL|ERROR) \*\*' |
		grep -v 'Unable to acquire session bus'
}

echo "== $image: no GTK, PyGObject or adb of its own"
in_distro --rm -- sh -c '
	grep PRETTY_NAME /etc/os-release
	! command -v adb
	! find / -xdev \( -name "libgtk-4.so*" -o -name "libadwaita-1.so*" \
		-o -path "*/gi/__init__.py" \) 2>/dev/null | grep .
' || fail "the image is not bare"

echo "== $image: finds the adb inside the AppImage"
versions=$(in_distro --rm -- /cinder.AppImage --version) || fail "--version failed"
echo "$versions"
grep -q '^adb [0-9]' <<<"$versions" || fail "adb did not run"

echo "== $image: opens its window on X11"
Xvfb -displayfd 3 -screen 0 1024x768x24 -ac -nolisten tcp \
	3>"$work/display" 2>/dev/null &
wait_for test -s "$work/display" || fail "Xvfb did not start"
DISPLAY=:$(cat "$work/display")
export DISPLAY
in_distro --detach --name "$container" \
	--env DISPLAY --env GDK_BACKEND=x11 \
	--volume /tmp/.X11-unix:/tmp/.X11-unix -- /cinder.AppImage >/dev/null
wait_for xdotool search --onlyvisible --class "^$app_id\$" || fail "no window on X11"
sleep 3
running || fail "closed after opening on X11"
no_warnings || fail "GTK warnings on X11"
import -window root "screenshots/$name.png"
colours=$(identify -format %k "screenshots/$name.png")
[ "$colours" -gt 10 ] || fail "the window is blank ($colours colours)"
docker rm -f "$container" >/dev/null

echo "== $image: opens its window on Wayland"
mkdir -m 700 "$work/run"
XDG_RUNTIME_DIR=$work/run weston --backend=headless --socket=wayland-1 \
	--idle-time=0 >"$work/weston.log" 2>&1 &
wait_for test -S "$work/run/wayland-1" || fail "weston did not start"
in_distro --detach --name "$container" \
	--env WAYLAND_DISPLAY=wayland-1 --env XDG_RUNTIME_DIR=/run/user \
	--env GDK_BACKEND=wayland --env WAYLAND_DEBUG=client \
	--volume "$work/run:/run/user" -- /cinder.AppImage >/dev/null
# The compositor only sends "enter" for a window that it is showing.
shown() {
	docker logs "$container" >"$work/wayland.log" 2>&1
	grep -q "set_app_id(\"$app_id\")" "$work/wayland.log" &&
		grep -qE 'wl_surface[@#][0-9]+\.enter' "$work/wayland.log"
}
wait_for shown || fail "no window on Wayland"
sleep 3
running || fail "closed after opening on Wayland"
no_warnings || fail "GTK warnings on Wayland"

echo "PASS ($image)"

project(
  'cinder',
  version: files('VERSION'),
  license: 'GPL-3.0-only',
  meson_version: '>= 1.1.0',
)

app_id = 'io.github.hfzwhd.Cinder'

fs = import('fs')
gnome = import('gnome')

datadir = get_option('datadir')
pkgdatadir = datadir / 'cinder'

subdir('data')
subdir('src')

gnome.post_install(
  gtk_update_icon_cache: true,
  update_desktop_database: true,
)

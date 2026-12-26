python = import('python').find_installation('python3', modules: ['gi'])

blueprints = custom_target(
  'blueprints',
  input: files(
    'cinder/ui/apps_page.blp',
    'cinder/ui/batch_dialog.blp',
    'cinder/ui/debloat_page.blp',
    'cinder/ui/device_page.blp',
    'cinder/ui/log_page.blp',
    'cinder/ui/snapshots_page.blp',
    'cinder/ui/window.blp',
  ),
  output: '.',
  command: [
    find_program('blueprint-compiler'),
    'batch-compile',
    '@OUTPUT@',
    '@CURRENT_SOURCE_DIR@/cinder/ui',
    '@INPUT@',
  ],
)

gnome.compile_resources(
  'cinder',
  'cinder.gresource.xml',
  dependencies: blueprints,
  source_dir: [
    meson.current_build_dir(),
    meson.current_source_dir(),
    meson.project_source_root() / 'data/icons/symbolic',
  ],
  gresource_bundle: true,
  install: true,
  install_dir: pkgdatadir,
)

install_subdir(
  'cinder',
  install_dir: pkgdatadir,
  exclude_files: [
    'ui/apps_page.blp',
    'ui/batch_dialog.blp',
    'ui/debloat_page.blp',
    'ui/device_page.blp',
    'ui/log_page.blp',
    'ui/snapshots_page.blp',
    'ui/window.blp',
  ],
  exclude_directories: ['__pycache__', 'core/__pycache__', 'ui/__pycache__'],
)
install_data(meson.project_source_root() / 'VERSION', install_dir: pkgdatadir)

configure_file(
  input: 'cinder.in',
  output: 'cinder',
  configuration: {'PYTHON': python.full_path()},
  install: true,
  install_dir: get_option('bindir'),
  install_mode: 'rwxr-xr-x',
)

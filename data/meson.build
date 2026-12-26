desktop_file = files(app_id + '.desktop')
metainfo_file = files(app_id + '.metainfo.xml')

install_data(desktop_file, install_dir: datadir / 'applications')
install_data(metainfo_file, install_dir: datadir / 'metainfo')
install_data(
  'icons' / app_id + '.svg',
  install_dir: datadir / 'icons/hicolor/scalable/apps',
)

install_subdir('packages', install_dir: pkgdatadir)
install_data('play-signers.json', install_dir: pkgdatadir)

desktop_validate = find_program('desktop-file-validate', required: false)
if desktop_validate.found()
  test('desktop file', desktop_validate, args: desktop_file)
endif

appstreamcli = find_program('appstreamcli', required: false)
if appstreamcli.found()
  test(
    'metainfo file',
    appstreamcli,
    args: ['validate', '--no-net', '--explain', metainfo_file],
  )
endif

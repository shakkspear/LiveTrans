from i18n import tr
"""Local installer support. No credentials are persisted here or in its metadata."""
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import unquote, urlsplit

from model_cache import KNOWN_MODELS, hub_cache, repo_dir
from storage import MAIN_BUNDLE, clean_install_cache, clean_bundle_data

MARKER = '.livetrans-install.json'
BUNDLE_ID = MAIN_BUNDLE
# v0.4.1: the App is now "LiveTrans.app". Installs made before were "实时翻译.app" next to it; the old bundle is
# replaced (only when it is ours) and its Desktop alias follows. Install folder, config and records do not move.
LEGACY_APP_NAME = '实时翻译.app'
APP_NAME = 'LiveTrans.app'


def legacy_app(app):
    """The pre-0.4.1 App path that this install replaces, or None (test installs use their own names)."""
    app = Path(app)
    return app.with_name(LEGACY_APP_NAME) if app.name == APP_NAME else None


def root_path(value):
    p = Path(value).expanduser()
    if not p.is_absolute() or p.is_symlink():
        raise RuntimeError(tr('security_stop'))
    p = p.resolve()
    if p in (Path('/'), Path.home(), Path.home()/'Library', Path.home()/'Documents', Path.home()/'Applications'):
        raise RuntimeError(tr('security_stop'))
    return p


def app_owned(app, root):
    try:
        info = plistlib.loads((app/'Contents/Info.plist').read_bytes())
        return info.get('CFBundleIdentifier') == BUNDLE_ID and info.get('LiveTransInstallRoot') == str(root)
    except (OSError, ValueError):
        return False


def read_config(root):
    data = json.loads((root/MARKER).read_text())
    if data.get('kind') != 'livetrans-share-v1' or data.get('install') != str(root):
        raise RuntimeError(tr('security_stop'))
    return data


def configure(root, app_value, service, account):
    app = Path(app_value).expanduser()
    if not app.is_absolute() or app.suffix != '.app' or app.is_symlink():
        raise RuntimeError(tr('security_stop'))
    app = app.resolve()
    if app == root or app in root.parents or root in app.parents:
        raise RuntimeError(tr('security_stop'))
    if app.exists() and not app_owned(app, root):
        raise RuntimeError(tr('unsafe_path',path=app))
    data = dict(kind='livetrans-share-v1', install=str(root), app=str(app),
                service=service, account=account, model_cache=str(hub_cache().resolve()),
                test=os.environ.get('LIVETRANS_TEST_MODE') == '1')
    if (root/MARKER).exists():
        old = read_config(root)
        renamed = old['app'] != data['app'] and Path(old['app']) == legacy_app(app)
        if any(old[k] != data[k] for k in ('service', 'account', 'test')) or (old['app'] != data['app'] and not renamed):
            raise RuntimeError(tr('security_stop'))
        data['desktop'] = old.get('desktop')
    (root/MARKER).write_text(json.dumps(data, ensure_ascii=False, indent=2))
    if os.environ.get('LIVETRANS_INSTALL_LANGUAGE_SELECTED') == '1':
        from session import save_config
        from i18n import CURRENT_LANG
        save_config({'ui_lang': CURRENT_LANG}, root/'config.json')
    print(tr('install_configured'), flush=True)


LPROJ = {'zh-Hans': 'zh-Hans', 'zh-Hant-TW': 'zh_TW', 'zh-Hant-HK': 'zh_HK', 'en': 'en', 'fr': 'fr', 'es': 'es', 'ko': 'ko'}


def strings_file(entries):
    escape = lambda text: text.replace('\\', '\\\\').replace('"', '\\"')
    return ''.join('"%s" = "%s";\n' % (key, escape(value)) for key, value in entries.items())


def make_app(root):
    """Assemble the native App from the locally compiled executable, then ad-hoc sign it at its final path."""
    from session import VERSION, COPYRIGHT
    data = read_config(root)
    app = Path(data['app'])
    if app.exists() and not app_owned(app, root):
        raise RuntimeError(tr('security_stop'))
    executable = root/'app/build/LiveTrans'
    if not executable.is_file():
        raise RuntimeError(tr('security_stop'))
    stage = root/'launcher-stage.app'
    if stage.exists():
        # This staging path is wholly inside our owned installation.
        shutil.rmtree(stage)
    (stage/'Contents/MacOS').mkdir(parents=True)
    (stage/'Contents/Resources').mkdir()
    shutil.copy2(executable, stage/'Contents/MacOS/LiveTrans')
    (stage/'Contents/Helpers').mkdir()
    shutil.copy2(root/'system_audio/build/LiveTransAudio',stage/'Contents/Helpers/LiveTransAudio')
    shutil.copy2(root/'THIRD_PARTY_NOTICES.txt',stage/'Contents/Resources/THIRD_PARTY_NOTICES.txt')
    shutil.copy2(root/'i18n.json', stage/'Contents/Resources/i18n.json')
    shutil.copy2(root/'fonts.json', stage/'Contents/Resources/fonts.json')
    shutil.copy2(root/'theme.json', stage/'Contents/Resources/theme.json')
    shutil.copy2(root/'app/AppIcon.icns', stage/'Contents/Resources/AppIcon.icns')
    info = plistlib.loads((root/'app/Info.plist').read_bytes())
    minor, patch = VERSION.split('.')[1:3]
    base = {'app_title': 'CFBundleDisplayName', 'mic_usage': 'NSMicrophoneUsageDescription', 'speech_usage': 'NSSpeechRecognitionUsageDescription', 'audio_usage': 'NSAudioCaptureUsageDescription'}
    info.update(CFBundleShortVersionString=VERSION, CFBundleVersion=minor + patch, CFBundleIdentifier=BUNDLE_ID,
                LiveTransInstallRoot=str(root), NSHumanReadableCopyright=COPYRIGHT,
                **{plist_key: tr(key, 'zh-Hans') for key, plist_key in base.items()})
    (stage/'Contents/Info.plist').write_bytes(plistlib.dumps(info))
    for lang, folder in LPROJ.items():
        lproj = stage/'Contents/Resources'/(folder + '.lproj')
        lproj.mkdir()
        (lproj/'InfoPlist.strings').write_text(strings_file({**{plist_key: tr(key, lang) for key, plist_key in base.items()},
                                                             'NSHumanReadableCopyright': COPYRIGHT}), encoding='utf-8')
    app.parent.mkdir(parents=True, exist_ok=True)
    if app.exists():
        shutil.rmtree(app)
    shutil.move(str(stage), str(app))
    old = legacy_app(app)
    if old is not None and old.is_dir() and not old.is_symlink() and app_owned(old, root):
        shutil.rmtree(old)  # only the old App bundle; never data
    link = Path(data['desktop']) if data.get('desktop') else None
    if link is not None and link.is_symlink() and old is not None and Path(os.readlink(link)) == old:
        moved = link.with_name(APP_NAME)
        if not moved.exists() and not moved.is_symlink():
            moved.symlink_to(app, target_is_directory=True)
            link.unlink()
            data['desktop'] = str(moved)
        else:
            # The preferred Desktop name belongs to the user. Retarget our existing shortcut.
            link.unlink()
            link.symlink_to(app, target_is_directory=True)
        (root/MARKER).write_text(json.dumps(data, ensure_ascii=False, indent=2))
    # Finder/file-provider metadata can be attached while moving an App.
    # Strip only this generated App's attributes, then sign at its final location.
    subprocess.run(['/usr/bin/xattr', '-cr', str(app)], check=True)
    subprocess.run(['/usr/bin/codesign', '--force', '--sign', '-', '--identifier', 'local.livetrans.audio', str(app/'Contents/Helpers/LiveTransAudio')], check=True)
    subprocess.run(['/usr/bin/codesign', '--force', '--sign', '-', str(app)], check=True)
    subprocess.run(['/usr/bin/codesign', '--verify', '--deep', '--strict', str(app)], check=True)
    print(tr('app_created',path=app), flush=True)


def retarget_dock_tiles(preferences, old, app):
    """Update only file tiles for the missing pre-0.4.1 bundle."""
    if old is None or old.exists() or old.is_symlink() or not app.is_dir():
        return False
    tiles = preferences.get("persistent-apps", [])
    if not isinstance(tiles, list):
        return False
    changed = False
    for tile in tiles:
        data = tile.get("tile-data") if isinstance(tile, dict) else None
        file = data.get("file-data") if isinstance(data, dict) else None
        value = file.get("_CFURLString") if isinstance(file, dict) else None
        if not isinstance(value, str):
            continue
        if value.startswith("/"):
            path = value
        else:
            try:
                url = urlsplit(value)
            except ValueError:
                continue
            if url.scheme != "file" or url.netloc not in ("", "localhost") or url.query or url.fragment:
                continue
            path = unquote(url.path)
        if Path(path) != old:
            continue
        file.update(_CFURLString=app.as_uri() + "/", _CFURLStringType=15)
        if data.get("file-label") == old.stem:
            data["file-label"] = app.stem
        data.pop("book", None)  # A bookmark to the deleted bundle would take precedence over the new URL.
        changed = True
    return changed


def migrate_dock(root):
    install = read_config(root)
    app = Path(install["app"])
    old = legacy_app(app)
    if install.get("test") or old is None or old.exists() or old.is_symlink() or not app_owned(app, root):
        return
    defaults = ["/usr/bin/defaults"]
    domain = "com.apple.dock"
    with tempfile.TemporaryDirectory() as work:
        original = Path(work) / "dock.plist"
        exported = subprocess.run([*defaults, "export", domain, str(original)], capture_output=True)
        if exported.returncode != 0:
            return  # No Dock domain has been saved for this account.
        raw = original.read_bytes()
        preferences = plistlib.loads(raw)
        if not retarget_dock_tiles(preferences, old, app):
            return
        with tempfile.NamedTemporaryFile(dir=root, prefix="dock-before-livetrans-", suffix=".plist", delete=False) as backup:
            backup.write(raw)
        migrated = Path(work) / "dock-migrated.plist"
        migrated.write_bytes(plistlib.dumps(preferences))
        subprocess.run([*defaults, "import", domain, str(migrated)], check=True)
        subprocess.run(["/usr/bin/killall", "Dock"], capture_output=True)
        print(tr("dock_migrated", path=backup.name), flush=True)


def app_running(app):
    out = subprocess.run(['/bin/ps', '-axo', 'command='], capture_output=True, text=True).stdout
    return any(line.startswith(str(app) + '/Contents/MacOS/') for line in out.splitlines())


def permissions(root):
    """Ask macOS for every permission once, from the App itself, so the grants are filed under the App
    (not Terminal or Python). Runs `LiveTrans --request-permissions` through LaunchServices and waits."""
    import tempfile
    data = read_config(root)
    app = Path(data['app'])
    if not app_owned(app, root) or app_running(app):
        print(tr('permissions_deferred')); return
    with tempfile.TemporaryDirectory() as folder:
        report = Path(folder)/'permissions.json'
        try:
            subprocess.run(['/usr/bin/open', '-W', '-a', str(app), '--args', '--request-permissions', '--report', str(report)],
                           check=False, timeout=200)
            values = json.loads(report.read_text())
        except (OSError, ValueError, subprocess.TimeoutExpired):
            print(tr('permissions_deferred')); return
    word = lambda value: tr('perm_' + value) if value in ('granted', 'denied', 'restricted', 'not_determined', 'not_needed') else tr('perm_unknown')
    print(tr('permissions_summary', microphone=word(values.get('microphone')), system_audio=word(values.get('system_audio')),
             speech=word(values.get('speech'))), flush=True)


def desktop(root):
    data = read_config(root)
    link = Path.home()/'Desktop'/APP_NAME
    if link.exists() or link.is_symlink():
        print(tr('desktop_exists'))
        return
    link.symlink_to(data['app'], target_is_directory=True)
    data['desktop'] = str(link)
    (root/MARKER).write_text(json.dumps(data, ensure_ascii=False, indent=2))
    print(tr('desktop_created'))


def ask(text, yes=False, default=False):
    if yes:
        print(text + (tr('auto_yes') if default else tr('auto_no')))
        return default
    answer = input(text + (' [Y/n] ' if default else ' [y/N] ')).strip().lower()
    return default if not answer else answer in ('y','yes','是')


def running_processes(root, app):
    """Processes started from this installation (App, backend, class, overlay), excluding this uninstaller."""
    out = subprocess.run(['/bin/ps', '-axo', 'pid=,command='], capture_output=True, text=True, check=True).stdout
    mine = {os.getpid(), os.getppid()}
    found = []
    for line in out.splitlines():
        pid, _, command = line.strip().partition(' ')
        if pid.isdigit() and int(pid) not in mine and (str(root) + '/' in command or str(app) + '/' in command) \
                and 'setup_install.py' not in command and '卸载.command' not in command:
            found.append(int(pid))
    return found


def archive_path(root):
    from session import load_config
    config = load_config(os.environ.get("LIVETRANS_CONFIG") or root / "config.json")
    return Path(config.get("archive_dir", Path.home() / "Documents/实时翻译记录")).expanduser()


def clean_after_install(root):
    from session import VERSION
    metadata = read_config(root)
    app = Path(metadata["app"])
    overlay = root / "overlay/实时字幕.app"
    for bundle in (app, overlay):
        info = plistlib.loads((bundle / "Contents/Info.plist").read_bytes())
        if info.get("CFBundleShortVersionString") != VERSION:
            raise RuntimeError(tr("operation_failed"))
        subprocess.run(["/usr/bin/codesign", "--verify", "--deep", str(bundle)], check=True)
    result = subprocess.run([str(root / "bin/livetrans"), "--version"], text=True, capture_output=True, check=True)
    if result.stdout.strip().split()[-1:] != [VERSION] or not os.access(root / "assist-runtime", os.X_OK):
        raise RuntimeError(tr("operation_failed"))
    archive = archive_path(root)
    clean_install_cache(root, archive)
    if not metadata["test"] and not running_processes(root, app):
        clean_bundle_data(Path.home() / "Library", archive)


def check_uninstall_tree(folder, archive):
    """Refuse to remove current or former class data, including --archive-dir records."""
    if folder.is_symlink():
        raise RuntimeError(tr('security_stop'))
    if not folder.is_dir():
        return
    if archive.is_relative_to(folder.resolve()) and archive.is_dir():
        raise RuntimeError(tr('uninstall_archive', path=archive))
    # Changing the configured folder leaves earlier records in place. Walk only
    # the actual removal tree, never following directory links out of it.
    record = re.compile(r'\d{4}-\d{2}-\d{2}_\d{4}_.*\.(?:md(?:\.pre-v020)?|jsonl|wav|srt)')

    def unreadable(error):
        raise RuntimeError(tr('unsafe_path', path=error.filename)) from error

    for parent, _, files in os.walk(folder, onerror=unreadable):
        glossary = Path(parent).name == '术语表'
        if any(record.fullmatch(name) or (glossary and name.endswith('.txt')) for name in files):
            raise RuntimeError(tr('uninstall_archive', path=parent))


def uninstall(root, args):
    if any(a not in ('--yes', '--delete-model', '--delete-key') for a in args):
        raise RuntimeError(tr('unknown_argument'))
    data = read_config(root)
    yes = '--yes' in args
    app = Path(data['app'])
    if app.exists() and not app_owned(app, root):
        raise RuntimeError(tr('security_stop'))
    if os.environ.get('LIVETRANS_TEST_MODE') == '1' and (
        not data['test'] or data['service'] == 'anthropic-api-key' or data['account'] == 'livetrans'
    ):
        raise RuntimeError(tr('test_guard'))
    if running_processes(root, app):
        raise RuntimeError(tr('uninstall_running'))
    archive = archive_path(root).resolve()
    check_uninstall_tree(root, archive)
    check_uninstall_tree(app, archive)
    old = legacy_app(app)
    if old is not None and old.is_dir() and not old.is_symlink() and app_owned(old, root):
        check_uninstall_tree(old, archive)
    print(tr('uninstall_plan',path=root,app=app))
    if not ask(tr('uninstall_ask'), yes, True):
        print(tr('cancelled')); return
    # The Keychain entry may be shared with other tools, so it is kept unless explicitly confirmed.
    remove_key = '--delete-key' in args or ask(tr('key_delete_ask'), yes, False)
    remove_model = '--delete-model' in args or ask(tr('model_delete_ask'), yes, False)
    if data['test'] and remove_model:
        raise RuntimeError(tr('test_guard'))
    # Check every optional deletion before touching the keychain or the first model.
    models = [Path(data['model_cache']) / repo_dir(name) for name in KNOWN_MODELS] if remove_model else []
    for model in models:
        check_uninstall_tree(model, archive)
    if remove_key:
        result = subprocess.run(['/usr/bin/security', 'delete-generic-password', '-s', data['service'], '-a', data['account']], capture_output=True, text=True)
        if result.returncode not in (0, 44):
            raise RuntimeError(tr('key_delete_failed') + result.stderr.strip())
        print(tr('key_deleted') if result.returncode == 0 else tr('key_absent'))
    else:
        print(tr('key_kept'))
    if remove_model:
        # Both architectures' models: a Time Machine restore can move an install between Apple silicon and Intel.
        for model in models:
            if model.is_dir():
                shutil.rmtree(model)
        print(tr('model_deleted'))
    link = Path(data['desktop']) if data.get('desktop') else None
    if link and link.is_symlink() and link.resolve() == app.resolve():
        link.unlink()
    if app.exists():
        shutil.rmtree(app)
    if old is not None and old.is_dir() and not old.is_symlink() and app_owned(old, root):
        shutil.rmtree(old)
    if not data["test"]:
        clean_bundle_data(Path.home() / "Library", archive, uninstall=True)
    shutil.rmtree(root)
    print(tr('uninstalled'))


if __name__ == '__main__':
    if '--ui-smoke' in sys.argv:
        print(tr('install_configured')); print(tr('uninstall_ask')); raise SystemExit(0)
    action = sys.argv[1]
    root = root_path(sys.argv[2])
    if action == 'configure': configure(root, *sys.argv[3:])
    elif action == 'app': make_app(root)
    elif action == 'clean-install-cache': clean_after_install(root)
    elif action == 'desktop': desktop(root)
    elif action == 'dock': migrate_dock(root)
    elif action == 'permissions': permissions(root)
    elif action == 'uninstall':
        try:
            uninstall(root, sys.argv[3:])
        except RuntimeError as error:
            raise SystemExit(str(error)) from None
    else: raise RuntimeError(tr('unknown_action'))

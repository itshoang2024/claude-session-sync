#!/usr/bin/env python3
"""
Keep Claude Desktop "Claude Code" session lists visible across multiple accounts (macOS).

Claude Desktop stores one session-index file per conversation at:
    ~/Library/Application Support/Claude/claude-code-sessions/<accountId>/<orgId>/local_<sessionId>.json
The actual transcripts live at:
    ~/.claude/projects/<encoded-cwd>/<cliSessionId>.jsonl
Transcripts are shared by every account; only the index is per-account. So after
switching accounts the conversations still exist on disk but are not listed.

This script mirrors the small index files into every account folder, so all
accounts see all conversations. It never touches transcripts.

The index also says WHICH transcript is current: a rewind (or a new CLI
session) forks a new <cliSessionId>.jsonl and only the index of the account
that did it moves its cliSessionId forward. So an existing entry is refreshed
whenever another account's copy has newer activity; otherwise the other
accounts keep opening the old transcript, which ends at the rewind point.

Unofficial tool, not affiliated with Anthropic. It relies on an undocumented
on-disk layout that can change with any app update.

Modes:
  list     show accounts, orgs and sessions (no writes)
  sync     mirror index files into every account folder (default)
  backup   snapshot the whole session-index tree
  restore  restore the newest (or --backup-name) snapshot
  watch    stay running and sync a few seconds after any change

Examples:
  python3 claude-session-sync.py list
  python3 claude-session-sync.py sync --dry-run
  python3 claude-session-sync.py sync --restart-app
"""

import argparse
import datetime as dt
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# ---------------------------------------------------------------- paths ----

HOME = Path.home()
CLAUDE_DATA_DIR = HOME / 'Library' / 'Application Support' / 'Claude'
SESSION_ROOT = CLAUDE_DATA_DIR / 'claude-code-sessions'
BACKUP_ROOT = CLAUDE_DATA_DIR / 'claude-code-sessions-backups'

CLAUDE_HOME = Path(os.environ['CLAUDE_CONFIG_DIR']) if os.environ.get('CLAUDE_CONFIG_DIR') else HOME / '.claude'
PROJECTS_ROOT = CLAUDE_HOME / 'projects'

APP_BUNDLE_ID = 'com.anthropic.claudefordesktop'
AGENT_LABEL = 'local.claude-session-sync'
AGENT_PLIST = HOME / 'Library' / 'LaunchAgents' / f'{AGENT_LABEL}.plist'
AGENT_LOG = HOME / 'Library' / 'Logs' / 'claude-session-sync.log'

args = None  # parsed CLI options, set in main()

# ------------------------------------------------------------- logging ----

_TTY = sys.stdout.isatty()


def _c(code, m):
    return f'\033[{code}m{m}\033[0m' if _TTY else m


def info(m): print(f'[sync] {m}', flush=True)
def ok(m):   print(_c('32', f'[ ok ] {m}'), flush=True)
def warn(m): print(_c('33', f'[warn] {m}'), flush=True)
def err(m):  print(_c('31', f'[fail] {m}'), flush=True)

# --------------------------------------------------------------- writing ----


def write_file(dst, raw, like, times=False):
    # Write next to dst and rename, so dst is always the old or the new file,
    # never half of one (full disk, crash, power loss). The random temp name
    # keeps two syncs running at once out of each other's way.
    fd, tmp = tempfile.mkstemp(prefix='.sync-', suffix='.tmp', dir=str(Path(dst).parent))
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        (shutil.copystat if times else shutil.copymode)(like, tmp)
        os.replace(tmp, dst)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def copy_file(src, dst):
    write_file(dst, Path(src).read_bytes(), like=src, times=True)
    return dst

# ------------------------------------------------------------ discovery ----


def get_transcript_ids():
    # Basenames of every transcript on disk, e.g. "caddca28-....". Used to skip
    # index entries that point at a transcript that was deleted.
    if not PROJECTS_ROOT.is_dir():
        return set()
    return {p.stem.lower() for p in PROJECTS_ROOT.rglob('*.jsonl') if p.is_file()}


def has_transcript(ids, cli_session_id):
    return cli_session_id.lower() in ids


def read_session_index(path):
    try:
        raw = path.read_bytes()
        data = json.loads(raw.decode('utf-8'))
        if not isinstance(data, dict) or not isinstance(data.get('cliSessionId') or '', str):
            raise ValueError('not a session index')
        stamp = int(data.get('lastActivityAt') or data.get('lastFocusedAt') or data.get('createdAt')
                    or path.stat().st_mtime * 1000)
        activity = int(data.get('lastActivityAt') or 0)
    except (OSError, ValueError, TypeError, OverflowError):
        warn(f'unreadable, skipped: {path}')
        return None

    return {
        'session_id': data.get('sessionId') or path.stem,
        'cli_session_id': data.get('cliSessionId') or '',
        'title': data.get('title') or '(untitled)',
        'cwd': data.get('cwd') or '',
        'archived': bool(data.get('isArchived')),
        'stamp': stamp,
        # Last turn in the conversation. Unlike stamp, focusing a session in
        # the app does not move it, so it says whose copy is further along.
        'activity': activity,
        'file_name': path.name,
        'full_name': path,
        'raw': raw,
    }


def get_accounts():
    if not SESSION_ROOT.is_dir():
        raise RuntimeError(f'session store not found: {SESSION_ROOT}')

    accounts = []
    for acc in sorted(p for p in SESSION_ROOT.iterdir() if p.is_dir()):
        orgs = sorted((p for p in acc.iterdir() if p.is_dir()),
                      key=lambda p: p.stat().st_mtime, reverse=True)
        sessions = []
        unreadable = set()
        for org in orgs:
            for f in sorted(org.glob('local_*.json')):
                if not f.is_file():
                    continue
                s = read_session_index(f)
                if s:
                    s['org_id'] = org.name
                    s['account_id'] = acc.name
                    sessions.append(s)
                else:
                    unreadable.add(f.name)
        accounts.append({
            'account_id': acc.name,
            'path': acc,
            'orgs': orgs,
            'target_org': orgs[0] if orgs else None,   # most recently used org
            'sessions': sessions,
            'unreadable': unreadable,
        })
    return accounts


def get_active_account_id():
    # Claude Desktop records the signed-in account in its own config.
    cfg = CLAUDE_DATA_DIR / 'config.json'
    try:
        uuid = json.loads(cfg.read_text(encoding='utf-8')).get('lastKnownAccountUuid')
        if uuid:
            return uuid
    except (OSError, ValueError):
        pass
    # Fallback: most recently written index file (inaccurate right after a sync).
    files = [p for p in SESSION_ROOT.rglob('local_*.json') if p.is_file()]
    if not files:
        return None
    return max(files, key=lambda p: p.stat().st_mtime).parent.parent.name

# --------------------------------------------------------------- backup ----


def get_snapshots():
    # Newest first. Only names this script makes: an unfinished snapshot
    # (.partial-*) or a folder the user put here is never restored or pruned.
    found = []
    for p in BACKUP_ROOT.iterdir():
        m = re.fullmatch(r'(\d{8}-\d{6})(?:-(\d+))?', p.name)
        if m and p.is_dir():
            found.append((m.group(1), int(m.group(2) or 0), p))
    return [p for _, _, p in sorted(found, reverse=True)]


def new_backup(protect=None):
    """Snapshot the index tree. protect is a snapshot that must not be pruned."""
    if not SESSION_ROOT.is_dir():
        return None
    BACKUP_ROOT.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime('%Y%m%d-%H%M%S')
    dest, n = BACKUP_ROOT / stamp, 1
    while dest.exists():              # never merge into the snapshot being restored
        dest, n = BACKUP_ROOT / f'{stamp}-{n}', n + 1
    partial = tempfile.mkdtemp(prefix='.partial-', dir=str(BACKUP_ROOT))
    try:
        shutil.copytree(SESSION_ROOT, partial, dirs_exist_ok=True)
        os.rename(partial, dest)      # only a complete snapshot gets a real name
    except BaseException as e:
        shutil.rmtree(partial, ignore_errors=True)
        if isinstance(e, OSError):
            raise RuntimeError(f'backup failed, so nothing was changed: {e}')
        raise
    ok(f'backup -> {dest}')

    for o in get_snapshots()[max(args.keep_backups, 1):]:     # never the one just taken
        if o != protect:
            shutil.rmtree(o, ignore_errors=True)
    return dest


def restore_backup():
    if not BACKUP_ROOT.is_dir():
        raise RuntimeError(f'no backups at {BACKUP_ROOT}')
    if args.backup_name:
        src = BACKUP_ROOT / args.backup_name
    else:
        snaps = get_snapshots()
        if not snaps:
            raise RuntimeError(f'no backups at {BACKUP_ROOT}')
        src = snaps[0]
    if not src.is_dir():
        raise RuntimeError(f'backup not found: {src}')

    warn(f'restoring {src} over {SESSION_ROOT}')
    if args.dry_run:
        info('dry run, nothing written')
        return
    new_backup(protect=src)      # safety net for the current state
    shutil.copytree(src, SESSION_ROOT, copy_function=copy_file, dirs_exist_ok=True)
    ok('restored. restart Claude Desktop.')

# ----------------------------------------------------------------- list ----


def show_list():
    accounts = get_accounts()
    active = get_active_account_id()
    ids = get_transcript_ids()

    for a in accounts:
        tag = '  <-- signed in now' if a['account_id'] == active else ''
        print()
        print(_c('36', f"account {a['account_id']}{tag}"))
        print(f"  orgs     : {', '.join(o.name for o in a['orgs'])}")
        print(f"  sessions : {len(a['sessions'])}")

        for s in sorted(a['sessions'], key=lambda s: s['stamp'], reverse=True):
            when = dt.datetime.fromtimestamp(s['stamp'] / 1000).strftime('%Y-%m-%d %H:%M')
            mark = '!' if s['cli_session_id'] and not has_transcript(ids, s['cli_session_id']) else ' '
            print(f"   {mark} {when}  {s['title']:<46} {s['cwd']}")
    print()
    info(f"'!' = transcript file missing under {PROJECTS_ROOT}")

# ----------------------------------------------------------------- sync ----

# Index keys that describe the signed-in account's connectors and tools rather
# than the conversation. An update keeps the target account's own values.
ACCOUNT_KEYS = ('remoteMcpServersConfig', 'enabledMcpTools', 'toolSurfaceSnapshot')


def is_newer(src, mine):
    # The conversation moved on in another account (new turns, or a rewind that
    # switched cliSessionId). --force also takes copies that only differ in
    # focus time or title.
    return src['activity'] > mine['activity'] or (args.force and src['stamp'] > mine['stamp'])


# Both writers read the files again right before writing: the app may have changed,
# created or deleted an entry since the scan. They return False if they left dst alone.

def update_index(src_path, dst_path):
    src, mine = read_session_index(Path(src_path)), read_session_index(Path(dst_path))
    if not src or not mine or not is_newer(src, mine):
        return False
    data, own = json.loads(src['raw']), json.loads(mine['raw'])
    for k in ACCOUNT_KEYS:
        if k in own:
            data[k] = own[k]
        else:
            data.pop(k, None)
    try:
        raw = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    except UnicodeEncodeError:        # half an emoji, from a title cut by length
        raw = json.dumps(data, separators=(',', ':')).encode('ascii')
    write_file(dst_path, raw, like=dst_path)
    return True


def copy_index(src_path, dst_path):
    src = read_session_index(Path(src_path))
    if not src or os.path.lexists(dst_path):
        return False
    write_file(dst_path, src['raw'], like=src_path, times=True)
    return True


def invoke_sync():
    """Returns the number of entries that could not be written."""
    accounts = get_accounts()
    if len(accounts) < 2:
        warn(f'only {len(accounts)} account folder(s) found - nothing to mirror yet.')
        info('Sign in with the second account once, then run this again.')
        return 0

    ids = get_transcript_ids()

    # Newest copy of each session across all accounts.
    best = {}
    for a in accounts:
        for s in a['sessions']:
            if s['cli_session_id'] and not has_transcript(ids, s['cli_session_id']) and not args.include_orphans:
                continue
            cur = best.get(s['file_name'])
            if cur is None or (s['activity'], s['stamp']) > (cur['activity'], cur['stamp']):
                best[s['file_name']] = s
    info(f'{len(accounts)} accounts, {len(best)} distinct sessions')

    copied = updated = skipped = tombstoned = failed = 0
    backup_done = False

    def ensure_backup():
        nonlocal backup_done
        if not backup_done and not args.no_backup:
            new_backup()
            backup_done = True

    def write(action, src, dst):
        nonlocal failed
        ensure_backup()
        try:
            return action(src, dst)
        except OSError as e:
            warn(f'could not write {dst}: {e.strerror or e}')
            failed += 1
            return None

    for a in accounts:
        if not a['target_org']:
            warn(f"account {a['account_id']} has no org folder yet - open Claude once with it, then re-run.")
            continue
        have = {s['file_name']: s for s in a['sessions']}
        # The app leaves a deleted_<sessionId> tombstone when a conversation is
        # deleted. Do not resurrect it in that account from another account's copy.
        deleted = {p.name[len('deleted_'):] for org in a['orgs'] for p in org.glob('deleted_*')}

        for name, src in best.items():
            dst = a['target_org'] / name

            if name in have:
                mine = have[name]
                if is_newer(src, mine) and src['full_name'] != mine['full_name']:
                    moved = ''
                    if src['cli_session_id'] != mine['cli_session_id']:
                        moved = f"   [transcript {mine['cli_session_id'][:8]} -> {src['cli_session_id'][:8]}]"
                    info(f"update  {a['account_id']}: {src['title']}{moved}")
                    done = args.dry_run or write(update_index, src['full_name'], mine['full_name'])
                    updated += done is True
                    skipped += done is False
                else:
                    skipped += 1
                continue

            if name in a['unreadable']:       # warned about above; may be mid-write
                skipped += 1
                continue

            if name[len('local_'):-len('.json')] in deleted:
                tombstoned += 1
                continue

            info(f"copy    {a['account_id']}: {src['title']}   [{src['cwd']}]")
            done = args.dry_run or write(copy_index, src['full_name'], dst)
            copied += done is True
            skipped += done is False

    extra = f', deleted-here {tombstoned}' if tombstoned else ''
    if failed:
        extra += f', failed {failed}'
    if args.dry_run:
        ok(f'dry run: would copy {copied}, update {updated}, leave {skipped}{extra}')
    else:
        (warn if failed else ok)(f'copied {copied}, updated {updated}, unchanged {skipped}{extra}')

    if (copied or updated) and not args.restart_app and not args.dry_run:
        info('Restart Claude Desktop (Cmd+Q, not just closing the window) to see them.')
    return failed

# -------------------------------------------------------------- restart ----


def app_running():
    r = subprocess.run(['osascript', '-e', f'application id "{APP_BUNDLE_ID}" is running'],
                       capture_output=True, text=True)
    return r.stdout.strip() == 'true'


def quit_claude_desktop(timeout=30):
    if not app_running():
        info('Claude Desktop not running.')
        return
    # A normal Cmd+Q, so the app flushes its own index files before we touch them.
    subprocess.run(['osascript', '-e', f'tell application id "{APP_BUNDLE_ID}" to quit'],
                   capture_output=True)
    deadline = time.time() + timeout
    while time.time() < deadline and app_running():
        time.sleep(0.5)
    if app_running():
        raise RuntimeError('Claude Desktop did not quit (unsaved prompt?). Quit it yourself and re-run.')
    ok('quit Claude Desktop')
    time.sleep(1)


def launch_claude_desktop():
    r = subprocess.run(['open', '-b', APP_BUNDLE_ID], capture_output=True, text=True)
    if r.returncode == 0:
        ok('relaunched Claude Desktop')
    else:
        warn('could not launch Claude Desktop - start it yourself.')

# ---------------------------------------------------------------- watch ----


def snapshot():
    out = {}
    for p in SESSION_ROOT.rglob('local_*.json'):
        try:
            st = p.stat()
            out[str(p)] = (st.st_mtime_ns, st.st_size)
        except OSError:
            pass
    return out


def invoke_watch():
    # macOS has no FileSystemWatcher equivalent in the stdlib; the index tree is
    # a few hundred small files, so polling once a second is cheap.
    info(f'watching {SESSION_ROOT} (Ctrl+C to stop)')
    last = snapshot()
    try:
        while True:
            time.sleep(1)
            cur = snapshot()
            if cur == last:
                continue
            time.sleep(args.debounce)     # let the app finish writing
            # Taken before the sync, so a change the app makes during it is seen
            # next time. Our own copies cause one more run, which finds nothing.
            last = snapshot()
            try:
                invoke_sync()
            except Exception as e:
                err(str(e))
    except KeyboardInterrupt:
        print()
        info('stopped')

# --------------------------------------------------------- launch agent ----


def install_agent():
    script = Path(__file__).resolve()
    AGENT_PLIST.parent.mkdir(parents=True, exist_ok=True)
    AGENT_LOG.parent.mkdir(parents=True, exist_ok=True)
    plist = {
        'Label': AGENT_LABEL,
        'ProgramArguments': ['/usr/bin/python3', str(script), 'sync'],
        'RunAtLoad': True,
        'StandardOutPath': str(AGENT_LOG),
        'StandardErrorPath': str(AGENT_LOG),
    }
    with open(AGENT_PLIST, 'wb') as f:
        plistlib.dump(plist, f)
    domain = f'gui/{os.getuid()}'
    subprocess.run(['launchctl', 'bootout', domain, str(AGENT_PLIST)], capture_output=True)
    r = subprocess.run(['launchctl', 'bootstrap', domain, str(AGENT_PLIST)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f'launchctl bootstrap failed: {r.stderr.strip()}')
    ok(f"launch agent '{AGENT_LABEL}' installed (runs sync at login, log: {AGENT_LOG})")


def uninstall_agent():
    subprocess.run(['launchctl', 'bootout', f'gui/{os.getuid()}', str(AGENT_PLIST)], capture_output=True)
    if AGENT_PLIST.exists():
        AGENT_PLIST.unlink()
    ok(f"launch agent '{AGENT_LABEL}' removed")

# ----------------------------------------------------------------- main ----


def parse_args(argv):
    p = argparse.ArgumentParser(
        description='Mirror Claude Desktop "Claude Code" session indexes across accounts (macOS).')
    p.add_argument('mode', nargs='?', default='sync', type=str.lower,
                   choices=['list', 'sync', 'backup', 'restore', 'watch'])
    p.add_argument('--dry-run', action='store_true', help='print what sync would copy, write nothing')
    p.add_argument('--force', action='store_true',
                   help='also update an entry whose newer copy differs only in focus time or title '
                        '(entries with newer conversation activity are always updated)')
    p.add_argument('--include-orphans', action='store_true',
                   help='also mirror sessions whose transcript .jsonl no longer exists')
    p.add_argument('--restart-app', action='store_true',
                   help='quit Claude Desktop before sync and relaunch it after '
                        '(kills any Claude Code session running inside the app)')
    p.add_argument('--no-backup', action='store_true', help='skip the pre-write snapshot')
    p.add_argument('--install-agent', action='store_true', help='install a launch agent that runs sync at login')
    p.add_argument('--uninstall-agent', action='store_true', help='remove that launch agent')
    p.add_argument('--backup-name', help='snapshot to restore, e.g. 20260727-102953')
    p.add_argument('--keep-backups', type=int, default=20)
    p.add_argument('--debounce', type=int, default=5, help='watch: seconds to wait after a change')
    return p.parse_args(argv)


def main(argv=None):
    global args
    args = parse_args(argv)
    sys.stdout.reconfigure(errors='backslashreplace')    # a title must not stop a run

    if sys.platform != 'darwin':
        err('this script is for macOS; on Windows use claude-session-sync.ps1')
        return 1

    info(f'index : {SESSION_ROOT}')
    info(f'trans : {PROJECTS_ROOT}')

    try:
        if args.uninstall_agent:
            uninstall_agent()
        elif args.install_agent:
            install_agent()
        elif args.mode == 'list':
            show_list()
        elif args.mode == 'backup':
            new_backup()
        elif args.mode == 'restore':
            restore_backup()
        elif args.mode == 'watch':
            invoke_watch()
        elif args.mode == 'sync':
            if args.restart_app:
                # Quit first: the app may rewrite index files on exit.
                if not args.dry_run:
                    quit_claude_desktop()
            elif app_running():
                warn('Claude Desktop is running; it may rewrite the index on exit. Restart it after this sync.')
            failed = invoke_sync()
            if args.restart_app and not args.dry_run:
                launch_claude_desktop()
            if failed:
                return 1
    except (RuntimeError, OSError) as e:
        err(str(e))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())

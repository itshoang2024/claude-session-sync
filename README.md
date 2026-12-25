# claude-session-sync

Keeps your Claude Code conversation list in the Claude Desktop app visible after you
switch between Anthropic accounts on the same computer.

> **Unofficial.** This project is not affiliated with, endorsed by, or supported by
> Anthropic. "Claude" is a trademark of Anthropic. The tool reads and writes files that
> belong to the Claude Desktop app and relies on an on-disk layout that is not documented
> and can change with any app update. Use it at your own risk.

## The problem

Claude Desktop stores two separate things for every Claude Code conversation:

| What | Per account? |
|---|---|
| The transcript (the real conversation) | No, shared by every account |
| A small index file (title, working folder, model, pointer to the transcript) | **Yes** |

When you sign in with another account, the app reads that account's index folder. The
conversations you created under the first account are still on disk, but they are no
longer listed.

This tool copies the index files into every account's folder, so every account lists
every conversation. It never modifies or deletes a transcript.

## Read this first

- **Conversations cross account boundaries.** After a sync, a conversation started under
  one account (for example a work or organisation account) is listed under every other
  account signed in on this computer, and can be continued there. Continuing it sends the
  earlier content of that conversation through the other account. If your employer or
  organisation requires its data to stay inside its own account, do not use this tool on
  that computer. There is no option to exclude an account.
- **You are responsible for your own accounts.** Check that the way you use several
  accounts is allowed by Anthropic's terms and by your organisation's policy. This tool
  does not sign in, switch accounts, share credentials, or change any usage limit. It
  only copies local index files.
- **It can break.** The folder layout below was worked out by observation. If an app
  update changes it, the tool may stop working or do nothing. Run `list` and a dry run
  first, and keep the automatic backups on.
- **Windows is less tested than macOS.** The automated tests cover the macOS script only.

## Requirements

| Platform | Needs |
|---|---|
| macOS | The system Python at `/usr/bin/python3` (installed with the Xcode Command Line Tools). No extra packages. |
| Windows 10 / 11 | Windows PowerShell 5.1, which is built in. |

On both: Claude Desktop, with every account signed in at least once. An account's folder
only exists after its first sign-in.

## Install

Download or clone this repository into any folder. There is nothing to build.

On macOS, a downloaded `.command` file may be blocked the first time you double-click
it. Allow it in System Settings > Privacy & Security, or run the commands from Terminal
instead. If the file is not executable, run `chmod +x *.command` once.

## Use

Do not start a sync that restarts the app from inside the app itself: the restart closes
the Claude Code session you are typing in.

The app only reads the index when it starts, so newly mirrored conversations appear after
a restart.

### macOS

Double-click **`sync-sessions.command`** in Finder. It quits Claude Desktop (a normal
Cmd+Q), mirrors the index, and opens the app again.

From Terminal:

```bash
python3 claude-session-sync.py list
```

```bash
python3 claude-session-sync.py sync --dry-run
```

```bash
python3 claude-session-sync.py sync --restart-app
```

### Windows

Double-click **`sync-sessions.cmd`** in File Explorer. It mirrors the index, then closes
and reopens Claude Desktop.

From a terminal:

```bash
powershell -ExecutionPolicy Bypass -File .\claude-session-sync.ps1 -Mode List
```

```bash
powershell -ExecutionPolicy Bypass -File .\claude-session-sync.ps1 -Mode Sync -DryRun
```

```bash
powershell -ExecutionPolicy Bypass -File .\claude-session-sync.ps1 -Mode Sync -RestartApp
```

## Modes

| macOS | Windows | Does |
|---|---|---|
| `list` | `-Mode List` | Show every account, organisation and session. `!` marks an entry whose transcript is gone. Writes nothing. |
| `sync` | `-Mode Sync` | Mirror index files into every account folder. This is the default. |
| `backup` | `-Mode Backup` | Snapshot the whole index tree. |
| `restore` | `-Mode Restore` | Restore the newest snapshot, or the one you name. |
| `watch` | `-Mode Watch` | Keep running and sync a few seconds after the app writes an index file. |

## Options

| macOS | Windows | Does |
|---|---|---|
| `--dry-run` | `-DryRun` | Print what would happen, write nothing. |
| `--restart-app` | `-RestartApp` | Restart Claude Desktop around the sync. |
| `--force` | `-Force` | Also update an entry whose newer copy differs only in focus time or title. |
| `--include-orphans` | `-IncludeOrphans` | Also mirror entries whose transcript file is missing. They open empty. |
| `--no-backup` | `-NoBackup` | Skip the snapshot taken before the first write. |
| `--backup-name NAME` | `-BackupName NAME` | Snapshot to restore, for example `20260727-102953`. |
| `--keep-backups N` | `-KeepBackups N` | Number of snapshots to keep. Default 20. |
| `--debounce N` | `-DebounceSeconds N` | `watch`: seconds to wait after a change. Default 5. |
| `--install-agent` | `-InstallTask` | Run a sync automatically at login. |
| `--uninstall-agent` | `-UninstallTask` | Remove that automatic run. |

## What a sync does

- **Copies** an entry into every account that does not have it.
- **Updates** an entry that already exists when another account's copy has newer
  conversation activity. This matters after a rewind: the app starts a new transcript
  file, and only the account that rewound points its index at it. Without the update, the
  other accounts keep opening the old transcript, which stops at the rewound turn. The
  update keeps the target account's own connector and tool settings
  (`remoteMcpServersConfig`, `enabledMcpTools`, `toolSurfaceSnapshot`).
- **Skips** an entry whose transcript file no longer exists, unless you ask for orphans.
- **Does not bring back a deleted conversation.** When you delete a conversation, the app
  leaves a `deleted_<sessionId>` marker in that account's folder. Sync will not copy the
  conversation back into that account (reported as `deleted-here`). The deletion is not
  propagated: other accounts keep their entry.
- **Never deletes** an index file or a transcript.
- **Backs up** the whole index tree before the first write of a run, and keeps the newest
  20 snapshots.

If an account belongs to several organisations, new entries go into that account's most
recently used organisation folder.

## Undo

Every run that writes something takes a snapshot first. To go back to the newest one:

```bash
python3 claude-session-sync.py restore
```

```bash
powershell -ExecutionPolicy Bypass -File .\claude-session-sync.ps1 -Mode Restore
```

Restore copies the snapshot over the current index. It does not remove entries that were
added after the snapshot was taken. Restart the app afterwards.

## Automate it

Pick one.

**At login.** This is the lightest option and covers the usual flow of switching account
and restarting the app.

```bash
python3 claude-session-sync.py --install-agent
```

```bash
powershell -ExecutionPolicy Bypass -File .\claude-session-sync.ps1 -InstallTask
```

On macOS this installs a per-user launch agent at
`~/Library/LaunchAgents/local.claude-session-sync.plist` and logs to
`~/Library/Logs/claude-session-sync.log`. On Windows it registers a scheduled task named
`ClaudeSessionSync`. Both run a sync without a backup and both point at the script's
current location, so install again after you move the folder.

**Live.** Leave `watch-sessions.command` (macOS) or `watch-sessions.cmd` (Windows)
running. New conversations are mirrored within seconds, so they are already in the other
account's folder before you switch.

## Where the files are

### macOS

| What | Where |
|---|---|
| Transcripts | `~/.claude/projects/<encoded-cwd>/<cliSessionId>.jsonl`, or `$CLAUDE_CONFIG_DIR/projects` when that variable is set |
| Session index | `~/Library/Application Support/Claude/claude-code-sessions/<accountId>/<orgId>/local_<sessionId>.json` |
| Backups | `~/Library/Application Support/Claude/claude-code-sessions-backups/<yyyyMMdd-HHmmss>` |

### Windows

| What | Where |
|---|---|
| Transcripts | `%USERPROFILE%\.claude\projects\<encoded-cwd>\<cliSessionId>.jsonl`, or `%CLAUDE_CONFIG_DIR%\projects` when that variable is set |
| Session index | `<ClaudeData>\claude-code-sessions\<accountId>\<orgId>\local_<sessionId>.json` |
| Backups | `<ClaudeData>\claude-code-sessions-backups\<yyyyMMdd-HHmmss>` |

`<ClaudeData>` depends on how Claude Desktop was installed. When it is installed as an
MSIX package, Windows redirects the app's writes to `%APPDATA%\Claude` into the package's
own storage, so the same folder has two names:

- From inside the package, for example a Claude Code session started by the app:
  `%APPDATA%\Claude`
- From outside it, for example File Explorer, a normal terminal or Task Scheduler:
  `%LOCALAPPDATA%\Packages\Claude_<publisherId>\LocalCache\Roaming\Claude`

The script finds the right one by itself and prefers the second form, so it behaves the
same inside and outside the package. `-Mode List` prints the path it used. The `.claude`
folder is not redirected.

## Differences between the two scripts

| | macOS | Windows |
|---|---|---|
| Restart order | Quits the app first (waits up to 30 s), syncs, then reopens it | Syncs, then force-closes every app process and reopens it |
| `watch` | Polls the index once a second | Uses a file-system watcher |
| Run at login | Launch agent | Scheduled task |

## Caveats

- Sync skips an account that has no organisation folder yet. Sign in with it once.
- Claude Desktop may rewrite index files when it exits. Sync after closing it, or use the
  restart option.
- A conversation started under one account and continued under another is one shared
  transcript. Do not open the same conversation in two app windows at once.

## Tests

The macOS script has a test suite that runs against a temporary fake home folder. It does
not touch your real Claude data.

```bash
python3 -m unittest discover -s tests -v
```

## License

[MIT](LICENSE)

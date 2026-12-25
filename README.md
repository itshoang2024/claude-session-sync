# claude-session-sync

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Platform: macOS and Windows](https://img.shields.io/badge/platform-macOS%20%7C%20Windows-lightgrey.svg)
![Dependencies: none](https://img.shields.io/badge/dependencies-none-brightgreen.svg)

**English** | [Tiếng Việt](README.vi.md)

Keeps your Claude Code conversation list in the Claude Desktop app visible after you
switch between Anthropic accounts on the same computer.

> [!WARNING]
> **Conversations cross account boundaries.** After a sync, a conversation started under
> one account (for example a work account) can be opened and continued under any other
> account signed in on this computer. Continuing it sends its earlier content through
> that other account. If your organisation requires its data to stay in its own account,
> do not use this tool there. There is no option to exclude an account.

> [!NOTE]
> **Unofficial.** Not affiliated with, endorsed by, or supported by Anthropic. "Claude" is
> a trademark of Anthropic. The tool relies on an undocumented on-disk layout that can
> change with any app update, so it may stop working. Use it at your own risk.

## Quick start

1. Sign in to Claude Desktop at least once with each of your accounts.
2. Download this repository (**Code > Download ZIP**) and unzip it, or clone it:

   ```bash
   git clone https://github.com/itshoang2024/claude-session-sync.git
   ```

3. Double-click the file for your system. Do this from Finder or File Explorer, not from
   inside Claude Desktop, because the app is restarted.

   | System | Double-click |
   |---|---|
   | macOS | `sync-sessions.command` |
   | Windows | `sync-sessions.cmd` |

4. Claude Desktop restarts. Every account now lists every conversation.

> [!TIP]
> To see what would change without writing anything, run a [dry run](#use-it-from-a-terminal)
> first. Every real run takes a backup before it writes, and you can [undo](#undo) it.

Nothing to install: macOS uses the system Python (`/usr/bin/python3`, part of the Xcode
Command Line Tools) and Windows uses the built-in Windows PowerShell 5.1.

## How it works

Claude Desktop keeps two things for each Claude Code conversation. The transcript is
shared by every account. The index entry, which is what the conversation list is built
from, is stored once per account.

```mermaid
flowchart LR
    S(["claude-session-sync"]) -.->|"copies missing entries"| A["Index for account A<br/>titles and pointers"]
    S -.->|"copies missing entries"| B["Index for account B<br/>titles and pointers"]
    A -->|points to| T[("Transcripts<br/>shared by every account")]
    B -->|points to| T
```

When you sign in with another account, the app reads that account's index. Your other
conversations are still on disk, but they are not listed. This tool copies the index
entries into every account's folder. It never modifies or deletes a transcript.

| | Account A lists | Account B lists |
|---|---|---|
| Before | 12 conversations | 3 conversations |
| After a sync and an app restart | 15 conversations | 15 conversations |

## What a run looks like

A dry run on a computer with two accounts. The names and IDs here are made up, and the
account IDs are shortened.

```text
$ python3 claude-session-sync.py sync --dry-run
[sync] index : ~/Library/Application Support/Claude/claude-code-sessions
[sync] trans : ~/.claude/projects
[sync] 2 accounts, 4 distinct sessions
[sync] copy    a1b2c3d4-...: Draft release notes   [/Users/you/code/webshop]
[sync] copy    e5f6a7b8-...: Fix login redirect loop   [/Users/you/code/webshop]
[sync] update  e5f6a7b8-...: Refactor payment tests   [transcript c3000000 -> c9000000]
[ ok ] dry run: would copy 2, update 1, leave 4, deleted-here 1
```

| Word | Meaning |
|---|---|
| `copy` | The account did not have this conversation. It gets the index entry. |
| `update` | The account had an older entry. Another account continued or rewound the conversation, so the entry is refreshed. |
| `leave` / `unchanged` | Already up to date. |
| `deleted-here` | You deleted this conversation in that account, so it is not copied back there. |

## Use it from a terminal

The app only reads the index when it starts, so mirrored conversations appear after a
restart. A run that restarts the app closes any Claude Code session open inside it.

### macOS

Show accounts and conversations, without writing anything:

```bash
python3 claude-session-sync.py list
```

Preview a sync:

```bash
python3 claude-session-sync.py sync --dry-run
```

Sync and restart the app:

```bash
python3 claude-session-sync.py sync --restart-app
```

### Windows

Show accounts and conversations, without writing anything:

```bash
powershell -ExecutionPolicy Bypass -File .\claude-session-sync.ps1 -Mode List
```

Preview a sync:

```bash
powershell -ExecutionPolicy Bypass -File .\claude-session-sync.ps1 -Mode Sync -DryRun
```

Sync and restart the app:

```bash
powershell -ExecutionPolicy Bypass -File .\claude-session-sync.ps1 -Mode Sync -RestartApp
```

### Modes

| macOS | Windows | Does |
|---|---|---|
| `list` | `-Mode List` | Show every account, organisation and session. `!` marks an entry whose transcript is gone. Writes nothing. |
| `sync` | `-Mode Sync` | Mirror index entries into every account folder. This is the default. |
| `backup` | `-Mode Backup` | Snapshot the whole index tree. |
| `restore` | `-Mode Restore` | Restore the newest snapshot, or the one you name. |
| `watch` | `-Mode Watch` | Keep running and sync a few seconds after the app writes an index entry. |

### Options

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
  update keeps the target account's own connector and tool settings.
- **Skips** an entry whose transcript file no longer exists, unless you ask for orphans.
- **Does not bring back a deleted conversation.** The deletion is not propagated either:
  other accounts keep their entry.
- **Never deletes** an index entry or a transcript.
- **Backs up** the whole index tree before the first write of a run, and keeps the newest
  20 snapshots.

## Undo

Every run that writes something takes a snapshot first. To go back to the newest one,
run the command for your system, then restart the app.

**macOS**

```bash
python3 claude-session-sync.py restore
```

**Windows**

```bash
powershell -ExecutionPolicy Bypass -File .\claude-session-sync.ps1 -Mode Restore
```

Restore copies the snapshot over the current index. It does not remove entries that were
added after the snapshot was taken.

## Automate it

Pick one of the two.

### Option 1: sync at login

The lightest option. It covers the usual flow of switching account and restarting the app.

**macOS**

```bash
python3 claude-session-sync.py --install-agent
```

**Windows**

```bash
powershell -ExecutionPolicy Bypass -File .\claude-session-sync.ps1 -InstallTask
```

This points at the script's current location, so run it again after you move the folder.
Remove it with `--uninstall-agent` (macOS) or `-UninstallTask` (Windows).

### Option 2: sync live

Leave `watch-sessions.command` (macOS) or `watch-sessions.cmd` (Windows) running. New
conversations are mirrored within seconds, so they are already in the other account's
folder before you switch.

## Troubleshooting

| What you see | What to do |
|---|---|
| The sync reported copies, but the list in the app did not change. | The app reads the index only at startup. Quit it completely (Cmd+Q on macOS, the tray icon on Windows) and open it again, or use the restart option. |
| `only 1 account folder(s) found` | An account's folder exists only after its first sign-in. Sign in once with the other account, then run the sync again. |
| `account ... has no org folder yet` | Open Claude Desktop once with that account, then run the sync again. |
| macOS refuses to open the `.command` file. | Allow it in System Settings > Privacy & Security, or run the commands from Terminal. If the file is not executable, run `chmod +x *.command` once. |
| `Claude Desktop did not quit` | The app is waiting on something. Quit it yourself and run the sync again. |
| A conversation opens empty. | Its transcript file is gone. `list` marks these with `!`. They are only mirrored when you ask for orphans. |
| A deleted conversation did not come back. | Intended. See `deleted-here` above. |
| A conversation stops at an older point in one account. | It was rewound or continued in another account. Run the sync again to refresh the entry. |
| `session store not found` | Claude Code has not been used in Claude Desktop on this computer, or an app update changed the layout. |
| A synced entry went back to its old state after you quit the app. | Claude Desktop may rewrite index entries when it exits. Sync after closing it, or use the restart option. |

Do not open the same conversation in two app windows at once: both accounts write to one
shared transcript.

## Reference

<details>
<summary>Where the files are</summary>

### macOS

| What | Where |
|---|---|
| Transcripts | `~/.claude/projects/<encoded-cwd>/<cliSessionId>.jsonl`, or `$CLAUDE_CONFIG_DIR/projects` when that variable is set |
| Session index | `~/Library/Application Support/Claude/claude-code-sessions/<accountId>/<orgId>/local_<sessionId>.json` |
| Deleted marker | `deleted_<sessionId>` next to the index entries |
| Backups | `~/Library/Application Support/Claude/claude-code-sessions-backups/<yyyyMMdd-HHmmss>` |
| Launch agent | `~/Library/LaunchAgents/local.claude-session-sync.plist`, log in `~/Library/Logs/claude-session-sync.log` |

### Windows

| What | Where |
|---|---|
| Transcripts | `%USERPROFILE%\.claude\projects\<encoded-cwd>\<cliSessionId>.jsonl`, or `%CLAUDE_CONFIG_DIR%\projects` when that variable is set |
| Session index | `<ClaudeData>\claude-code-sessions\<accountId>\<orgId>\local_<sessionId>.json` |
| Deleted marker | `deleted_<sessionId>` next to the index entries |
| Backups | `<ClaudeData>\claude-code-sessions-backups\<yyyyMMdd-HHmmss>` |
| Scheduled task | `ClaudeSessionSync` |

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

</details>

<details>
<summary>Differences between the macOS and Windows scripts</summary>

| | macOS | Windows |
|---|---|---|
| Restart order | Quits the app first (waits up to 30 s), syncs, then reopens it | Syncs, then force-closes every app process and reopens it |
| `watch` | Polls the index once a second | Uses a file-system watcher |
| Run at login | Launch agent | Scheduled task |
| Automated tests | Yes | No |

</details>

<details>
<summary>Details of an update</summary>

An entry is updated when another account's copy has a later `lastActivityAt`. The whole
entry is replaced, except for three keys that describe the signed-in account rather than
the conversation: `remoteMcpServersConfig`, `enabledMcpTools` and `toolSurfaceSnapshot`.
Those keep the target account's own values.

If an account belongs to several organisations, new entries go into that account's most
recently used organisation folder.

</details>

## Limits

- It does not sign in, switch accounts, share credentials, or change any usage limit. It
  only copies local index entries.
- Checking that your use of several accounts is allowed by Anthropic's terms and by your
  organisation's policy is up to you.
- The Windows script is less tested than the macOS one.

## Tests

The macOS script has a test suite that runs against a temporary fake home folder. It does
not touch your real Claude data.

```bash
python3 -m unittest discover -s tests -v
```

## License

[MIT](LICENSE)

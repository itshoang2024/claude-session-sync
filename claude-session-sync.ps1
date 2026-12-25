<#
.SYNOPSIS
  Keep Claude Desktop "Claude Code" session lists visible across multiple accounts.

.DESCRIPTION
  Claude Desktop stores one session-index file per conversation at:
      %APPDATA%\Claude\claude-code-sessions\<accountId>\<orgId>\local_<sessionId>.json
  The actual transcripts live at:
      %USERPROFILE%\.claude\projects\<encoded-cwd>\<cliSessionId>.jsonl
  Transcripts are shared by every account; only the index is per-account. So after
  switching accounts the conversations still exist on disk but are not listed.

  This script mirrors the small index files into every account folder, so all
  accounts see all conversations. It never touches transcripts.

  A conversation deleted in one account (the app leaves a deleted_<sessionId>
  marker) is not copied back into that account.

  Unofficial tool, not affiliated with Anthropic. It relies on an undocumented
  on-disk layout that can change with any app update.

.PARAMETER Mode
  List    - show accounts, orgs and sessions (no writes)
  Sync    - mirror index files into every account folder (default)
  Backup  - snapshot the whole session-index tree
  Restore - restore the newest (or -BackupName) snapshot
  Watch   - stay running and Sync a few seconds after any change

.PARAMETER DryRun
  Print what Sync would copy, write nothing.

.PARAMETER Force
  Also update an existing index file whose newer copy differs only in focus time or title.
  Entries with newer conversation activity (new turns, or a rewind that switched
  cliSessionId to a new transcript) are always updated.

.PARAMETER IncludeOrphans
  Also mirror sessions whose transcript .jsonl no longer exists (they open empty).

.PARAMETER RestartApp
  After Sync, close Claude Desktop (tray included) and relaunch it.
  WARNING: this kills any Claude Code session running inside the app, including
  the one you may be reading this from. Run it from a plain terminal instead.

.PARAMETER InstallTask / -UninstallTask
  Register / remove a per-user scheduled task that runs Sync at logon.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\claude-session-sync.ps1 -Mode List
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\claude-session-sync.ps1 -Mode Sync -DryRun
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\claude-session-sync.ps1 -Mode Sync -RestartApp
#>

[CmdletBinding()]
param(
    [ValidateSet('List', 'Sync', 'Backup', 'Restore', 'Watch')]
    [string]$Mode = 'Sync',

    [switch]$DryRun,
    [switch]$Force,
    [switch]$IncludeOrphans,
    [switch]$RestartApp,
    [switch]$NoBackup,
    [switch]$InstallTask,
    [switch]$UninstallTask,
    [string]$BackupName,
    [int]$KeepBackups = 20,
    [int]$DebounceSeconds = 5
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0

# ---------------------------------------------------------------- paths ----

# Claude Desktop ships as an MSIX package, so its writes to %APPDATA%\Claude are
# redirected into the package's own storage. A process running INSIDE the package
# container sees them at %APPDATA%\Claude; anything outside (Explorer, a normal
# terminal, Task Scheduler) only sees them under LocalCache. Same bytes, two names.
# Resolve the un-redirected path when it exists so this script works either way.
function Resolve-ClaudeDataDir {
    $pkgs = Join-Path $env:LOCALAPPDATA 'Packages'
    if (Test-Path $pkgs) {
        $hit = Get-ChildItem $pkgs -Directory -Force -Filter 'Claude_*' -ErrorAction SilentlyContinue |
                 ForEach-Object { Join-Path $_.FullName 'LocalCache\Roaming\Claude' } |
                 Where-Object { Test-Path (Join-Path $_ 'claude-code-sessions') } |
                 Select-Object -First 1
        if ($hit) { return $hit }
    }
    return (Join-Path $env:APPDATA 'Claude')
}

$ClaudeDataDir = Resolve-ClaudeDataDir
$SessionRoot   = Join-Path $ClaudeDataDir 'claude-code-sessions'
$BackupRoot    = Join-Path $ClaudeDataDir 'claude-code-sessions-backups'

if ($env:CLAUDE_CONFIG_DIR) { $ClaudeHome = $env:CLAUDE_CONFIG_DIR }
else { $ClaudeHome = Join-Path $env:USERPROFILE '.claude' }
$ProjectsRoot = Join-Path $ClaudeHome 'projects'

$TaskName = 'ClaudeSessionSync'

# ------------------------------------------------------------- logging ----

function Write-Info ($m) { Write-Host "[sync] $m" }
function Write-Ok   ($m) { Write-Host "[ ok ] $m" -ForegroundColor Green }
function Write-Warn ($m) { Write-Host "[warn] $m" -ForegroundColor Yellow }
function Write-Err  ($m) { Write-Host "[fail] $m" -ForegroundColor Red }

# ------------------------------------------------------------ discovery ----

function Get-TranscriptIds {
    # Basenames of every transcript on disk, e.g. "caddca28-....". Used to skip
    # index entries that point at a transcript that was deleted.
    $set = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
    if (Test-Path $ProjectsRoot) {
        Get-ChildItem $ProjectsRoot -Recurse -Filter '*.jsonl' -File -ErrorAction SilentlyContinue |
            ForEach-Object { [void]$set.Add($_.BaseName) }
    }
    return $set
}

function Read-SessionIndex ($file) {
    try { $json = Get-Content $file.FullName -Raw -ErrorAction Stop | ConvertFrom-Json }
    catch { Write-Warn "unreadable, skipped: $($file.FullName)"; return $null }

    $get = {
        param($obj, $name, $default)
        if ($obj.PSObject.Properties.Name -contains $name -and $null -ne $obj.$name) { $obj.$name } else { $default }
    }

    $stamp = & $get $json 'lastActivityAt' 0
    if (-not $stamp) { $stamp = & $get $json 'lastFocusedAt' 0 }
    if (-not $stamp) { $stamp = & $get $json 'createdAt' 0 }
    if (-not $stamp) { $stamp = [int64]($file.LastWriteTimeUtc - [datetime]'1970-01-01Z').TotalMilliseconds }

    [pscustomobject]@{
        SessionId    = & $get $json 'sessionId' $file.BaseName
        CliSessionId = & $get $json 'cliSessionId' ''
        Title        = & $get $json 'title' '(untitled)'
        Cwd          = & $get $json 'cwd' ''
        Archived     = [bool](& $get $json 'isArchived' $false)
        Stamp        = [int64]$stamp
        # Last turn in the conversation; focusing a session does not move it.
        Activity     = [int64](& $get $json 'lastActivityAt' 0)
        FileName     = $file.Name
        FullName     = $file.FullName
    }
}

function Get-Accounts {
    if (-not (Test-Path $SessionRoot)) { throw "session store not found: $SessionRoot" }

    $accounts = @()
    foreach ($acc in (Get-ChildItem $SessionRoot -Directory -ErrorAction SilentlyContinue)) {
        $orgs = @(Get-ChildItem $acc.FullName -Directory -ErrorAction SilentlyContinue |
                    Sort-Object LastWriteTime -Descending)

        $sessions = @()
        foreach ($org in $orgs) {
            foreach ($f in (Get-ChildItem $org.FullName -Filter 'local_*.json' -File -ErrorAction SilentlyContinue)) {
                $s = Read-SessionIndex $f
                if ($s) {
                    Add-Member -InputObject $s -NotePropertyName OrgId -NotePropertyValue $org.Name
                    Add-Member -InputObject $s -NotePropertyName AccountId -NotePropertyValue $acc.Name
                    $sessions += $s
                }
            }
        }

        $target = $null
        if ($orgs.Count -gt 0) { $target = $orgs[0] }   # most recently used org

        $accounts += [pscustomobject]@{
            AccountId = $acc.Name
            Path      = $acc.FullName
            Orgs      = $orgs
            TargetOrg = $target
            Sessions  = $sessions
        }
    }
    return $accounts
}

function Get-ActiveAccountId {
    # Claude Desktop records the signed-in account in its own config.
    $cfg = Join-Path $ClaudeDataDir 'config.json'
    if (Test-Path $cfg) {
        try {
            $json = Get-Content $cfg -Raw | ConvertFrom-Json
            if ($json.PSObject.Properties.Name -contains 'lastKnownAccountUuid') {
                return $json.lastKnownAccountUuid
            }
        } catch { }
    }
    # Fallback: most recently written index file (inaccurate right after a sync).
    $newest = Get-ChildItem $SessionRoot -Recurse -Filter 'local_*.json' -File -ErrorAction SilentlyContinue |
                Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $newest) { return $null }
    return $newest.Directory.Parent.Name
}

# --------------------------------------------------------------- backup ----

function New-Backup {
    if (-not (Test-Path $SessionRoot)) { return $null }
    $stamp = (Get-Date).ToString('yyyyMMdd-HHmmss')
    $dest  = Join-Path $BackupRoot $stamp
    $n = 1
    while (Test-Path $dest) {          # never merge into an existing snapshot
        $dest = Join-Path $BackupRoot "$stamp-$n"
        $n++
    }
    New-Item -ItemType Directory -Path $dest -Force | Out-Null
    Copy-Item -Path (Join-Path $SessionRoot '*') -Destination $dest -Recurse -Force -ErrorAction SilentlyContinue
    Write-Ok "backup -> $dest"

    $old = @(Get-ChildItem $BackupRoot -Directory | Sort-Object Name -Descending | Select-Object -Skip $KeepBackups)
    foreach ($o in $old) { Remove-Item $o.FullName -Recurse -Force -ErrorAction SilentlyContinue }
    return $dest
}

function Restore-Backup {
    if (-not (Test-Path $BackupRoot)) { throw "no backups at $BackupRoot" }
    if ($BackupName) { $src = Join-Path $BackupRoot $BackupName }
    else {
        $pick = Get-ChildItem $BackupRoot -Directory | Sort-Object Name -Descending | Select-Object -First 1
        if (-not $pick) { throw "no backups at $BackupRoot" }
        $src = $pick.FullName
    }
    if (-not (Test-Path $src)) { throw "backup not found: $src" }

    Write-Warn "restoring $src over $SessionRoot"
    if ($DryRun) { Write-Info 'dry run, nothing written'; return }
    New-Backup | Out-Null      # safety net for the current state
    Copy-Item -Path (Join-Path $src '*') -Destination $SessionRoot -Recurse -Force
    Write-Ok 'restored. restart Claude Desktop.'
}

# ----------------------------------------------------------------- list ----

function Show-List {
    $accounts = Get-Accounts
    $active   = Get-ActiveAccountId
    $ids      = Get-TranscriptIds

    foreach ($a in $accounts) {
        $tag = ''
        if ($a.AccountId -eq $active) { $tag = '  <-- signed in now' }
        Write-Host ''
        Write-Host ("account {0}{1}" -f $a.AccountId, $tag) -ForegroundColor Cyan
        Write-Host ("  orgs     : {0}" -f (($a.Orgs | ForEach-Object { $_.Name }) -join ', '))
        Write-Host ("  sessions : {0}" -f $a.Sessions.Count)

        foreach ($s in ($a.Sessions | Sort-Object Stamp -Descending)) {
            $when = ([datetimeoffset]::FromUnixTimeMilliseconds($s.Stamp)).LocalDateTime.ToString('yyyy-MM-dd HH:mm')
            $mark = ' '
            if ($s.CliSessionId -and -not $ids.Contains($s.CliSessionId)) { $mark = '!' }   # transcript missing
            Write-Host ("   {0} {1}  {2,-46} {3}" -f $mark, $when, $s.Title, $s.Cwd)
        }
    }
    Write-Host ''
    Write-Info "'!' = transcript file missing under $ProjectsRoot"
}

# ----------------------------------------------------------------- sync ----

# Index keys that describe the signed-in account's connectors and tools rather
# than the conversation. An update keeps the target account's own values.
$AccountKeys = @('remoteMcpServersConfig', 'enabledMcpTools', 'toolSurfaceSnapshot')

function Update-Index ($srcPath, $dstPath) {
    try {
        $data = Get-Content $srcPath -Raw -Encoding UTF8 -ErrorAction Stop | ConvertFrom-Json
        $mine = Get-Content $dstPath -Raw -Encoding UTF8 -ErrorAction Stop | ConvertFrom-Json
        foreach ($k in $AccountKeys) {
            if ($data.PSObject.Properties.Name -contains $k) { $data.PSObject.Properties.Remove($k) }
            if ($mine.PSObject.Properties.Name -contains $k) {
                Add-Member -InputObject $data -NotePropertyName $k -NotePropertyValue $mine.$k
            }
        }
        $text = $data | ConvertTo-Json -Depth 100 -Compress
        $tmp = "$dstPath.sync-tmp"
        [IO.File]::WriteAllText($tmp, $text, (New-Object Text.UTF8Encoding $false))
        Move-Item $tmp $dstPath -Force
    } catch {
        Copy-Item $srcPath $dstPath -Force
    }
}

function Invoke-Sync {
    $accounts = @(Get-Accounts)
    if ($accounts.Count -lt 2) {
        Write-Warn "only $($accounts.Count) account folder(s) found - nothing to mirror yet."
        Write-Info 'Sign in with the second account once, then run this again.'
        return
    }

    $ids = Get-TranscriptIds

    # Newest copy of each session across all accounts.
    $best = @{}
    foreach ($a in $accounts) {
        foreach ($s in $a.Sessions) {
            if ($s.CliSessionId -and -not $ids.Contains($s.CliSessionId) -and -not $IncludeOrphans) { continue }
            $cur = $best[$s.FileName]
            if ((-not $cur) -or ($s.Activity -gt $cur.Activity) -or
                ($s.Activity -eq $cur.Activity -and $s.Stamp -gt $cur.Stamp)) {
                $best[$s.FileName] = $s
            }
        }
    }
    Write-Info ("$($accounts.Count) accounts, $($best.Count) distinct sessions")

    $copied = 0; $updated = 0; $skipped = 0; $tombstoned = 0
    $backupDone = $false

    foreach ($a in $accounts) {
        if (-not $a.TargetOrg) {
            Write-Warn "account $($a.AccountId) has no org folder yet - open Claude once with it, then re-run."
            continue
        }
        $have = @{}
        foreach ($s in $a.Sessions) { $have[$s.FileName] = $s }

        # The app leaves a deleted_<sessionId> tombstone when a conversation is
        # deleted. Do not resurrect it in that account from another account's copy.
        $deleted = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
        foreach ($org in $a.Orgs) {
            Get-ChildItem $org.FullName -Filter 'deleted_*' -Force -ErrorAction SilentlyContinue |
                ForEach-Object { [void]$deleted.Add($_.Name.Substring('deleted_'.Length)) }
        }

        foreach ($name in $best.Keys) {
            $src = $best[$name]
            $dst = Join-Path $a.TargetOrg.FullName $name

            if ($have.ContainsKey($name)) {
                $mine = $have[$name]
                # The conversation moved on in another account (new turns, or a
                # rewind that switched cliSessionId). -Force also takes copies
                # that only differ in focus time or title.
                $newer = ($src.Activity -gt $mine.Activity) -or ($Force -and $src.Stamp -gt $mine.Stamp)
                if ($newer -and $src.FullName -ne $mine.FullName) {
                    $moved = ''
                    if ($src.CliSessionId -ne $mine.CliSessionId) {
                        $moved = "   [transcript $($mine.CliSessionId) -> $($src.CliSessionId)]"
                    }
                    Write-Info "update  $($a.AccountId): $($src.Title)$moved"
                    if (-not $DryRun) {
                        if (-not $backupDone -and -not $NoBackup) { New-Backup | Out-Null; $backupDone = $true }
                        Update-Index $src.FullName $mine.FullName
                    }
                    $updated++
                } else { $skipped++ }
                continue
            }

            # local_<sessionId>.json -> <sessionId>
            $sid = ($name -replace '^local_', '') -replace '\.json$', ''
            if ($deleted.Contains($sid)) { $tombstoned++; continue }

            Write-Info "copy   $($a.AccountId): $($src.Title)   [$($src.Cwd)]"
            if (-not $DryRun) {
                if (-not $backupDone -and -not $NoBackup) { New-Backup | Out-Null; $backupDone = $true }
                Copy-Item $src.FullName $dst -Force
            }
            $copied++
        }
    }

    $extra = ''
    if ($tombstoned -gt 0) { $extra = ", deleted-here $tombstoned" }
    if ($DryRun) { Write-Ok  "dry run: would copy $copied, update $updated, leave $skipped$extra" }
    else         { Write-Ok  "copied $copied, updated $updated, unchanged $skipped$extra" }

    if (-not $DryRun -and ($copied -gt 0 -or $updated -gt 0)) {
        Write-Info 'Restart Claude Desktop (quit the tray icon too) to see them.'
    }
}

# -------------------------------------------------------------- restart ----

function Restart-ClaudeDesktop {
    $self = $PID
    $procs = @(Get-Process -Name 'claude' -ErrorAction SilentlyContinue |
               Where-Object { $_.Id -ne $self -and $_.Path -and $_.Path -notlike '*\claude-code\*' })
    if ($procs.Count -eq 0) { Write-Info 'Claude Desktop not running.' }

    $exe = $null
    if ($procs.Count -gt 0) { $exe = ($procs | Select-Object -First 1).Path }

    foreach ($p in $procs) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
    if ($procs.Count -gt 0) {
        Write-Ok "stopped $($procs.Count) Claude Desktop process(es)"
        Start-Sleep -Seconds 3
    }

    # MSIX install -> launch through the Start menu entry, not the exe path.
    $app = Get-StartApps -ErrorAction SilentlyContinue | Where-Object { $_.Name -eq 'Claude' } | Select-Object -First 1
    if ($app) {
        Start-Process "shell:AppsFolder\$($app.AppID)"
        Write-Ok 'relaunched Claude Desktop'
    } elseif ($exe) {
        Start-Process $exe
        Write-Ok 'relaunched Claude Desktop'
    } else {
        Write-Warn 'could not find the Claude app entry - start it yourself.'
    }
}

# ---------------------------------------------------------------- watch ----

function Invoke-Watch {
    Write-Info "watching $SessionRoot (Ctrl+C to stop)"
    $fsw = New-Object System.IO.FileSystemWatcher $SessionRoot, 'local_*.json'
    $fsw.IncludeSubdirectories = $true
    $fsw.EnableRaisingEvents = $true

    $script:pending = $false
    $act = { $script:pending = $true }
    Register-ObjectEvent $fsw Created -Action $act | Out-Null
    Register-ObjectEvent $fsw Changed -Action $act | Out-Null
    Register-ObjectEvent $fsw Renamed -Action $act | Out-Null

    try {
        while ($true) {
            Start-Sleep -Seconds 1
            if ($script:pending) {
                Start-Sleep -Seconds $DebounceSeconds     # let the app finish writing
                $script:pending = $false
                try { Invoke-Sync } catch { Write-Err $_.Exception.Message }
            }
        }
    } finally {
        $fsw.EnableRaisingEvents = $false
        Get-EventSubscriber | Where-Object { $_.SourceObject -eq $fsw } | Unregister-Event
        $fsw.Dispose()
    }
}

# ------------------------------------------------------ scheduled task ----

function Install-Task {
    $ps  = (Get-Command powershell.exe).Source
    $arg = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$PSCommandPath`" -Mode Sync -NoBackup"
    $action  = New-ScheduledTaskAction -Execute $ps -Argument $arg
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    $set     = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $set -Force | Out-Null
    Write-Ok "scheduled task '$TaskName' installed (runs Sync at logon)"
}

function Uninstall-Task {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Ok "scheduled task '$TaskName' removed"
}

# ----------------------------------------------------------------- main ----

Write-Info "index : $SessionRoot"
Write-Info "trans : $ProjectsRoot"

if ($UninstallTask) { Uninstall-Task; return }
if ($InstallTask)   { Install-Task;   return }

switch ($Mode) {
    'List'    { Show-List }
    'Backup'  { New-Backup | Out-Null }
    'Restore' { Restore-Backup }
    'Watch'   { Invoke-Watch }
    'Sync'    {
        $running = @(Get-Process -Name 'claude' -ErrorAction SilentlyContinue |
                     Where-Object { $_.Path -and $_.Path -notlike '*\claude-code\*' })
        if ($running.Count -gt 0 -and -not $RestartApp) {
            Write-Warn 'Claude Desktop is running; it may rewrite the index on exit. Restart it after this sync.'
        }
        Invoke-Sync
        if ($RestartApp) { Restart-ClaudeDesktop }
    }
}

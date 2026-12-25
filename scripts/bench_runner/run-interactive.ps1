# Runs the benchmark folders as INTERACTIVE pure-claude sessions (never -p),
# $Concurrency windows at a time. Each folder gets its own console window
# (launch-session.ps1). When a session's turn is over its window is closed and
# the next folder starts.
#
# Finished  = last transcript entry is an assistant message that ended its turn,
#             and the transcript has been quiet for $QuietSeconds.
# Limit     = the session stopped on a usage limit: its window is closed, nothing
#             new starts until the limit has reset, then that same session is
#             reopened with --resume and a "continue" message, ahead of the queue.
# Stop time = stop-at.txt ("yyyy-MM-dd HH:mm"): after it no NEW folder starts;
#             sessions already started run to the end.
# Resumable = folders with done.json are skipped; pending-resume ones are resumed.
param(
    [string]$Root = '',
    [string]$Model = 'claude-opus-5-6',
    [string]$Effort = 'xhigh',
    [int]$Concurrency = 4,
    [int]$QuietSeconds = 60,
    [int]$StallMinutes = 25,
    [int]$TimeoutMinutes = 90
)
$ErrorActionPreference = 'Stop'
$root     = if ($Root) { (Resolve-Path -LiteralPath $Root).Path } else { Split-Path -Parent $PSScriptRoot }
# Guard: never run benchmark sessions inside a project repo containing CLAUDE.md
$probeDir = $root
while ($probeDir) {
    if (Test-Path -LiteralPath (Join-Path $probeDir 'CLAUDE.md')) {
        throw "Refusing to run benchmark inside project repo ($probeDir contains CLAUDE.md). Move benchmark folders to a separate standalone directory."
    }
    $nextDir = Split-Path -Parent $probeDir
    if (-not $nextDir -or $nextDir -eq $probeDir) { break }
    $probeDir = $nextDir
}
$logRoot  = Join-Path $root '_bench-logs'
New-Item -ItemType Directory -Force $logRoot | Out-Null
$status   = Join-Path $logRoot 'status.log'
$stopFile = Join-Path $logRoot 'stop-at.txt'
$launcher = Join-Path $PSScriptRoot 'launch-session.ps1'
$projects = Join-Path $env:USERPROFILE '.claude\projects'
$inv      = [cultureinfo]::InvariantCulture
$resumeMessage = 'Continue from where you left off.'

function Write-Status([string]$msg) {
    $line = '{0}  {1}' -f (Get-Date).ToString('yyyy-MM-dd HH:mm:ss', $inv), $msg
    Add-Content -LiteralPath $status -Value $line -Encoding utf8
    Write-Output $line
}

function Get-ResetTime([string]$text) {
    $now = Get-Date; $t = $null
    if ($text -match '\|(\d{10})\b') { $t = [DateTimeOffset]::FromUnixTimeSeconds([long]$Matches[1]).LocalDateTime }
    elseif ($text -match '(?i)resets?\s+in\s+((?:\d+\s*[hm]\w*\s*)+)') {
        $span = $Matches[1]; $mins = 0
        if ($span -match '(\d+)\s*h') { $mins += 60 * [int]$Matches[1] }
        if ($span -match '(\d+)\s*m') { $mins += [int]$Matches[1] }
        if ($mins -gt 0) { $t = $now.AddMinutes($mins) }
    }
    elseif ($text -match '(?i)resets?\b(.{1,60})') {
        $tail = $Matches[1]
        if ($tail -match '(?i)(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m') {
            $h = [int]$Matches[1] % 12; if ($Matches[3] -match '(?i)p') { $h += 12 }
            $m = if ($Matches[2]) { [int]$Matches[2] } else { 0 }
            if ($tail -match '(?i)\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})\b') {
                $mon = [array]::IndexOf(@('jan','feb','mar','apr','may','jun','jul','aug','sep','oct','nov','dec'), $Matches[1].ToLower()) + 1
                $day = [datetime]::new($now.Year, $mon, [int]$Matches[2])
                if ($day -lt $now.Date.AddDays(-1)) { $day = $day.AddYears(1) }
                $t = $day.AddHours($h).AddMinutes($m)
            }
            else { $t = $now.Date.AddHours($h).AddMinutes($m); if ($t -le $now) { $t = $t.AddDays(1) } }
        }
    }
    if ($t -and $t -gt $now -and $t -lt $now.AddDays(8)) { return $t }
    return $null
}

function Get-State([string]$path) {
    $s = [ordered]@{ Last = $null; Stop = $null; Text = ''; Assistant = 0; Thinking = 0; ThinkingChars = 0; ToolUse = 0
                     ApiError = $false; RateLimit = $false; TurnEnd = $false; Models = @{} }
    $fs = [IO.File]::Open($path, 'Open', 'Read', 'ReadWrite')
    try { $lines = ([IO.StreamReader]::new($fs, [Text.Encoding]::UTF8)).ReadToEnd() -split "`n" } finally { $fs.Dispose() }
    foreach ($line in $lines) {
        if (-not $line.Trim()) { continue }
        try { $o = $line | ConvertFrom-Json -AsHashtable -Depth 64 } catch { continue }
        if ($o.isSidechain) { continue }
        switch ($o.type) {
            'user'      { $s.Last = 'user'; $s.TurnEnd = $false }
            'assistant' {
                $s.Last = 'assistant'; $s.Assistant++; $s.TurnEnd = $false
                $s.Stop = $o.message.stop_reason
                $s.ApiError  = [bool]$o.isApiErrorMessage
                $s.RateLimit = ([string]$o.error) -match 'rate_limit'
                if ($o.message.model -and -not $s.ApiError) { $s.Models[[string]$o.message.model] = 1 }
                $txt = ''
                foreach ($b in @($o.message.content)) {
                    if ($b -isnot [hashtable]) { continue }
                    if ($b.type -eq 'thinking') { $s.Thinking++; $s.ThinkingChars += ([string]$b.thinking).Length }
                    elseif ($b.type -eq 'tool_use') { $s.ToolUse++; $s.Last = 'tool_use' }
                    elseif ($b.type -eq 'text') { $txt += [string]$b.text }
                }
                if ($txt) { $s.Text = $txt }
            }
            'system'    { if ($o.subtype -match 'turn_duration') { $s.TurnEnd = $true } }
        }
    }
    return $s
}

function Test-LimitCleared {
    # Throwaway probe in its own folder (not a benchmark session): does $Model accept a request yet?
    $d = Join-Path $logRoot '_probe'; New-Item -ItemType Directory -Force $d | Out-Null
    [IO.File]::WriteAllText((Join-Path $d 'p.txt'), 'Reply with OK only.')
    $o = Join-Path $d 'out.json'; $e = Join-Path $d 'err.log'
    Remove-Item -LiteralPath $o, $e -Force -ErrorAction SilentlyContinue
    $claudeDir = Join-Path $HOME '.claude'
    $mcpFile = Join-Path $claudeDir 'gsq-empty-mcp.json'
    $setFile = Join-Path $claudeDir 'pure-claude-settings.json'
    if (-not (Test-Path -LiteralPath $mcpFile)) { New-Item -ItemType Directory -Force $claudeDir | Out-Null; [IO.File]::WriteAllText($mcpFile, '{"mcpServers":{}}') }
    if (-not (Test-Path -LiteralPath $setFile)) { New-Item -ItemType Directory -Force $claudeDir | Out-Null; [IO.File]::WriteAllText($setFile, '{"disableAllHooks":true}') }
    $probeArgs = @('--model', $Model, '--strict-mcp-config', '--mcp-config', $mcpFile, '--settings', $setFile, '-p', '--no-session-persistence', '--output-format', 'json')
    $p = Start-Process -FilePath 'claude' -ArgumentList $probeArgs `
        -WorkingDirectory $d -RedirectStandardInput (Join-Path $d 'p.txt') -RedirectStandardOutput $o -RedirectStandardError $e -PassThru -WindowStyle Hidden
    $null = $p.Handle
    if (-not $p.WaitForExit(180000)) { & taskkill /PID $p.Id /T /F | Out-Null; return @{ Ok = $false; Text = 'probe timed out' } }
    $text = ''; $ok = $false
    try { $j = Get-Content -LiteralPath $o -Raw | ConvertFrom-Json; $text = [string]$j.result; $ok = (-not $j.is_error) -and $text -notmatch '(?i)hit your .{0,30}limit|limit reached' } catch { }
    if (Test-Path -LiteralPath $e) { $text += ' ' + (Get-Content -LiteralPath $e -Raw) }
    return @{ Ok = $ok; Text = $text }
}

function Close-Window($job) {
    # End claude (and anything it spawned); the launcher then exits 0 and its window closes.
    $kids = @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$($job.WinPid)" -ErrorAction SilentlyContinue)
    foreach ($k in $kids) { if ($k.Name -ne 'conhost.exe') { & taskkill /PID $k.ProcessId /T /F 2>&1 | Out-Null } }
    for ($i = 0; $i -lt 20 -and (Get-Process -Id $job.WinPid -ErrorAction SilentlyContinue); $i++) { Start-Sleep -Milliseconds 500 }
    if (Get-Process -Id $job.WinPid -ErrorAction SilentlyContinue) { & taskkill /PID $job.WinPid /T /F 2>&1 | Out-Null }
}

function Start-Attempt($job) {
    New-Item -ItemType Directory -Force $job.LogDir | Out-Null
    $job.Attempt++
    $sidFile = Join-Path $job.LogDir 'session.txt'
    $argv = @('-NoProfile', '-File', "`"$launcher`"", '-Root', "`"$root`"", '-Id', $job.Id, '-Model', $Model, '-Effort', $Effort)
    if ($job.Resume) {
        $job.Sid = (Get-Content -LiteralPath $sidFile -Raw).Trim()
        $argv += @('-SessionId', $job.Sid, '-ResumeMessage', "`"$resumeMessage`"")
    }
    else {
        $job.Sid = [guid]::NewGuid().ToString()
        [IO.File]::WriteAllText($sidFile, $job.Sid)
        [IO.File]::WriteAllText((Join-Path $job.LogDir 'first-start.txt'), (Get-Date).ToString('o'))
        $argv += @('-SessionId', $job.Sid)
    }
    $p = Start-Process pwsh -ArgumentList $argv -PassThru
    $job.WinPid = $p.Id; $job.Start = Get-Date; $job.Path = $null
    [IO.File]::WriteAllText((Join-Path $job.LogDir 'window.pid'), "$($p.Id)")
    Remove-Item -LiteralPath (Join-Path $job.LogDir 'pending-resume') -Force -ErrorAction SilentlyContinue
    Write-Status ('{0} {1} pid={2} attempt={3} sid={4}' -f ($(if ($job.Resume) { 'RESUME' } else { 'START' })), $job.Id, $p.Id, $job.Attempt, $job.Sid)
}

function Get-Transcript($job) {
    # The session's own file; after a resume, whichever transcript in that project folder is being written.
    if (-not $job.SidPath) {
        $f = Get-ChildItem $projects -Recurse -Filter "$($job.Sid).jsonl" -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($f) { $job.SidPath = $f.FullName }
    }
    if (-not $job.SidPath) { return $null }
    $newest = Get-ChildItem -LiteralPath (Split-Path -Parent $job.SidPath) -Filter '*.jsonl' | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($newest -and $newest.LastWriteTime -ge $job.Start) { return $newest.FullName }
    return $job.SidPath
}

function Test-StopTime {
    if (-not (Test-Path -LiteralPath $stopFile)) { return $false }
    $t = [datetime]::MinValue
    $raw = (Get-Content -LiteralPath $stopFile -Raw).Trim()
    if (-not [datetime]::TryParseExact($raw, 'yyyy-MM-dd HH:mm', $inv, [Globalization.DateTimeStyles]::None, [ref]$t)) { return $false }
    return ((Get-Date) -ge $t)
}

function Get-Concurrency {
    # concurrency.txt (a number) overrides the parameter and is re-read every pass.
    $f = Join-Path $logRoot 'concurrency.txt'
    if (Test-Path -LiteralPath $f) { $n = 0; if ([int]::TryParse((Get-Content -LiteralPath $f -Raw).Trim(), [ref]$n) -and $n -ge 1 -and $n -le 16) { return $n } }
    return $Concurrency
}

function Get-NextQueued($queue) {
    # order.txt lists folder ids in priority order (one per line, re-read every pass);
    # ids it does not name go last, in name order.
    $rank = @{}; $f = Join-Path $logRoot 'order.txt'
    if (Test-Path -LiteralPath $f) { $i = 0; foreach ($l in Get-Content -LiteralPath $f) { $k = $l.Trim(); if ($k -and -not $rank.ContainsKey($k)) { $rank[$k] = $i++ } } }
    return ($queue | Sort-Object @{ Expression = { if ($rank.ContainsKey($_.Id)) { $rank[$_.Id] } else { 100000 } } }, Id | Select-Object -First 1)
}

# ---- build state -----------------------------------------------------------
$queue   = [System.Collections.Generic.List[object]]::new()
$resumeQ = [System.Collections.Generic.List[object]]::new()
$running = @()

# sessions a previous runner left open (START/RESUME in status.log with no closing line)
$open = [ordered]@{}
if (Test-Path -LiteralPath $status) {
    foreach ($line in Get-Content -LiteralPath $status) {
        if ($line -match '^(\S+ \S+)\s+(START|RESUME) ([a-z]+\d+) pid=(\d+) attempt=(\d+) sid=(\S+)') {
            $open[$Matches[3]] = @{ Pid = [int]$Matches[4]; Attempt = [int]$Matches[5]; Sid = $Matches[6]; Resume = ($Matches[2] -eq 'RESUME')
                                    Start = [datetime]::ParseExact($Matches[1], 'yyyy-MM-dd HH:mm:ss', $inv) }
        }
        elseif ($line -match '\s(DONE|LIMIT|RETRY|STALLED|TIMEOUT|CLOSED|REFUSED)\s+([a-z]+\d+)\b') { $open.Remove($Matches[2]) }
    }
}
Get-ChildItem -LiteralPath $root -Directory |
    Where-Object { $_.Name -match '^[a-z]+\d+ ' -and (Test-Path -LiteralPath (Join-Path $_.FullName 'PROMPT.txt')) } |
    Sort-Object Name |
    ForEach-Object {
        $id = ($_.Name -split ' ')[0]
        $job = [pscustomobject]@{ Id = $id; Dir = $_.FullName; LogDir = (Join-Path $logRoot $id); Attempt = 0; Resume = $false
                                  Sid = $null; SidPath = $null; Path = $null; WinPid = 0; Start = $null; Transient = 0 }
        if (Test-Path -LiteralPath (Join-Path $job.LogDir 'done.json')) { return }
        if ($open.Contains($id)) {
            # a session an earlier runner opened and never closed out: take it over
            $a = $open[$id]
            $job.WinPid = $a.Pid; $job.Sid = $a.Sid; $job.Attempt = $a.Attempt; $job.Resume = $a.Resume; $job.Start = $a.Start
            $running += $job
        }
        elseif (Test-Path -LiteralPath (Join-Path $job.LogDir 'pending-resume')) { $job.Resume = $true; $job.Attempt = 1; $resumeQ.Add($job) }
        else { $queue.Add($job) }
    }
Write-Status "runner start (interactive): $($queue.Count) queued, $($resumeQ.Count) to resume, $($running.Count) adopted, concurrency $(Get-Concurrency)"

$limited = $false; $gateUntil = [datetime]::MinValue; $stopped = $false; $doneCount = 0

# ---- main loop -------------------------------------------------------------
while ($resumeQ.Count -gt 0 -or $running.Count -gt 0 -or ($queue.Count -gt 0 -and -not $stopped)) {

    if (-not $stopped -and (Test-StopTime)) {
        $stopped = $true
        Write-Status "STOP time reached: no new folders; waiting for $($running.Count) running + $($resumeQ.Count) parked session(s); $($queue.Count) left in queue"
    }

    $conc = Get-Concurrency
    if ($limited -and (Get-Date) -ge $gateUntil -and $running.Count -lt $conc) {
        $probe = Test-LimitCleared
        if ($probe.Ok) { $limited = $false; Write-Status 'limit cleared: resuming work' }
        else {
            $reset = Get-ResetTime $probe.Text
            $gateUntil = if ($reset) { $reset.AddMinutes(1) } else { (Get-Date).AddMinutes(10) }
            Write-Status ('still limited, next check {0} :: {1}' -f $gateUntil.ToString('yyyy-MM-dd HH:mm', $inv), ($probe.Text -replace '\s+', ' '))
        }
    }

    if (-not $limited -and (Get-Date) -ge $gateUntil) {
        while ($running.Count -lt $conc -and ($resumeQ.Count -gt 0 -or ($queue.Count -gt 0 -and -not $stopped))) {
            if ($resumeQ.Count -gt 0) { $job = $resumeQ[0]; $resumeQ.RemoveAt(0) } else { $job = Get-NextQueued $queue; [void]$queue.Remove($job) }
            Start-Attempt $job
            $running += $job
            Start-Sleep -Seconds 3
        }
    }

    Start-Sleep -Seconds 10

    $still = @()
    foreach ($job in $running) {
        try {
            $mins  = ((Get-Date) - $job.Start).TotalMinutes
            $alive = [bool](Get-Process -Id $job.WinPid -ErrorAction SilentlyContinue)
            $path  = Get-Transcript $job
            $fresh = $false; $idle = 0
            if ($path) {
                $lw = (Get-Item -LiteralPath $path).LastWriteTime
                $fresh = $lw -ge $job.Start.AddSeconds(-2)
                $idle  = ((Get-Date) - $lw).TotalSeconds
            }
            if ($alive -and -not $fresh) {
                if ($mins -gt 4) { Close-Window $job; Write-Status "STALLED $($job.Id) no transcript activity 4 min after opening (attempt $($job.Attempt))" }
                else { $still += $job }
                continue
            }
            if ($alive -and $idle -lt $QuietSeconds) {
                if ($mins -gt $TimeoutMinutes) { Close-Window $job; Write-Status ('TIMEOUT {0} closed after {1} min' -f $job.Id, $mins.ToString('N1', $inv)) }
                else { $still += $job }
                continue
            }
            if (-not $path) { Write-Status "CLOSED $($job.Id) window gone before any transcript"; continue }

            $s = Get-State $path
            $lastWrite = (Get-Item -LiteralPath $path).LastWriteTime
            $work = ($lastWrite - $job.Start).TotalMinutes
            $sum  = 'attempt_min={0} assistant_msgs={1} tool_calls={2} thinking_blocks={3} thinking_chars={4} stop={5} models={6}' -f $work.ToString('N1', $inv), $s.Assistant, $s.ToolUse, $s.Thinking, $s.ThinkingChars, $s.Stop, ($s.Models.Keys -join '+')
            $tail = ($s.Text -replace '\s+', ' '); if ($tail.Length -gt 200) { $tail = $tail.Substring(0, 200) }
            $isLimit = $s.Last -eq 'assistant' -and ($s.RateLimit -or (($s.ApiError -or $s.Text.Length -lt 300) -and $s.Text -match '(?i)hit your .{0,30}limit|usage limit reached|limit reached|out of usage credits' -and $s.Text -notmatch '(?i)context limit'))

            if ($isLimit -and $job.Attempt -lt 12) {
                Close-Window $job
                $reset = Get-ResetTime $s.Text
                $until = if ($reset) { $reset.AddMinutes(1) } else { (Get-Date).AddMinutes(10) }
                if ($until -gt $gateUntil) { $gateUntil = $until }
                $limited = $true; $job.Resume = $true
                [IO.File]::WriteAllText((Join-Path $job.LogDir 'pending-resume'), $tail)
                $resumeQ.Add($job)
                Write-Status ('LIMIT {0} {1} :: waiting until {2} :: {3}' -f $job.Id, $sum, $gateUntil.ToString('yyyy-MM-dd HH:mm', $inv), $tail)
            }
            elseif ($s.Last -eq 'assistant' -and $s.ApiError -and $job.Transient -lt 3) {
                Close-Window $job
                $job.Transient++; $job.Resume = $true
                $until = (Get-Date).AddMinutes(2); if ($until -gt $gateUntil) { $gateUntil = $until }
                [IO.File]::WriteAllText((Join-Path $job.LogDir 'pending-resume'), $tail)
                $resumeQ.Add($job)
                Write-Status "RETRY $($job.Id) $sum :: $tail"
            }
            elseif ($s.Last -eq 'assistant' -and -not $s.ApiError -and ($s.TurnEnd -or $s.Stop -in 'end_turn', 'stop_sequence')) {
                if ($alive) { Close-Window $job }
                $isRefusal = ($s.ToolUse -eq 0 -and $s.Text.Length -lt 600 -and $s.Text -match "(?i)\b(I cannot|I can't|I'm unable to|cannot assist|unable to fulfill|violates? .*policy|safeguard)\b")
                if ($isRefusal) {
                    [IO.File]::WriteAllText((Join-Path $job.LogDir 'refused.txt'), $s.Text)
                    Write-Status "REFUSED $($job.Id) $sum :: $tail"
                    continue
                }
                $first = $job.Start; $ff = Join-Path $job.LogDir 'first-start.txt'
                if (Test-Path -LiteralPath $ff) { $first = [datetime]::Parse((Get-Content -LiteralPath $ff -Raw).Trim(), $inv, [Globalization.DateTimeStyles]::RoundtripKind) }
                [ordered]@{ id = $job.Id; session_id = $job.Sid; transcript = $path; attempts = $job.Attempt
                            started = $first.ToString('o'); finished = $lastWrite.ToString('o'); wall_minutes = [math]::Round(($lastWrite - $first).TotalMinutes, 1)
                            assistant_msgs = $s.Assistant; tool_calls = $s.ToolUse; thinking_blocks = $s.Thinking; thinking_chars = $s.ThinkingChars
                            models = @($s.Models.Keys); final_text = $s.Text } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $job.LogDir 'done.json') -Encoding utf8
                $doneCount++
                Write-Status "DONE  $($job.Id) $sum :: $tail"
            }
            elseif (-not $alive) { Write-Status "CLOSED $($job.Id) window closed before the turn ended, last=$($s.Last) $sum" }
            elseif ($idle -ge 60 * $StallMinutes) { Close-Window $job; Write-Status "STALLED $($job.Id) idle $([int]($idle / 60)) min, last=$($s.Last) $sum :: $tail" }
            elseif ($mins -gt $TimeoutMinutes)    { Close-Window $job; Write-Status ('TIMEOUT {0} closed after {1} min, last={2} {3}' -f $job.Id, $mins.ToString('N1', $inv), $s.Last, $sum) }
            else { $still += $job }
        }
        catch { Write-Status "WARN $($job.Id) check failed: $($_.Exception.Message)"; $still += $job }
    }
    $running = $still
    if ($resumeQ.Count -gt 1) { $sorted = @($resumeQ | Sort-Object Id); $resumeQ.Clear(); $sorted | ForEach-Object { $resumeQ.Add($_) } }
}
Write-Status "runner finished: $doneCount done this run, $($queue.Count) folder(s) never started"

# Watches one interactive session's transcript and exits when the turn is over:
# the last conversation entry is an assistant message that ended its turn (no
# tool call pending) and the transcript has been quiet for $QuietSeconds.
# Prints a one-line verdict: DONE / LIMIT / WINDOW-CLOSED / STALLED.
param(
    [Parameter(Mandatory)][string]$Id,
    [string]$LogRoot = '',
    [int]$QuietSeconds = 60,
    [int]$StallMinutes = 25,
    [int]$MaxMinutes = 120
)
$baseLog = if ($LogRoot) { $LogRoot } else { $PSScriptRoot }
$logDir  = Join-Path $baseLog $Id
$sid    = (Get-Content -LiteralPath (Join-Path $logDir 'session.txt') -Raw).Trim()
$winPid = [int](Get-Content -LiteralPath (Join-Path $logDir 'window.pid') -Raw).Trim()
$inv    = [cultureinfo]::InvariantCulture
$start  = Get-Date

function Get-State([string]$path) {
    $s = [ordered]@{ Last = $null; Stop = $null; Text = ''; Assistant = 0; Thinking = 0; ThinkingChars = 0; ToolUse = 0; ApiError = $false; TurnEnd = $false }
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
                $s.ApiError = [bool]$o.isApiErrorMessage
                $txt = ''
                foreach ($b in @($o.message.content)) {
                    if ($b -isnot [hashtable]) { continue }
                    if ($b.type -eq 'thinking') { $s.Thinking++; $s.ThinkingChars += ([string]$b.thinking).Length }
                    elseif ($b.type -eq 'tool_use') { $s.ToolUse++; $s.Last = 'tool_use' }
                    elseif ($b.type -eq 'text') { $txt += [string]$b.text }
                }
                if ($txt) { $s.Text = $txt }
            }
            'system'    { if ($o.subtype -match 'turn_duration|turn_end|stop_hook') { $s.TurnEnd = $true } }
        }
    }
    return $s
}

$path = $null
while ($true) {
    Start-Sleep -Seconds 10
    $mins = ((Get-Date) - $start).TotalMinutes
    if (-not $path) {
        $f = Get-ChildItem (Join-Path $env:USERPROFILE '.claude\projects') -Recurse -Filter "$sid.jsonl" -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($f) { $path = $f.FullName } elseif ($mins -gt 3) { "STALLED $Id no transcript after 3 min (dialog on screen?)"; exit 3 } else { continue }
    }
    $idle  = ((Get-Date) - (Get-Item -LiteralPath $path).LastWriteTime).TotalSeconds
    $alive = [bool](Get-Process -Id $winPid -ErrorAction SilentlyContinue)
    if ($alive -and $idle -lt $QuietSeconds) { continue }

    $s = Get-State $path
    $sum = 'min={0} assistant_msgs={1} tool_calls={2} thinking_blocks={3} thinking_chars={4} stop={5}' -f $mins.ToString('N1', $inv), $s.Assistant, $s.ToolUse, $s.Thinking, $s.ThinkingChars, $s.Stop
    $tail = ($s.Text -replace '\s+', ' '); if ($tail.Length -gt 300) { $tail = $tail.Substring(0, 300) }
    $isLimit = ($s.ApiError -or $s.Last -eq 'assistant') -and $s.Text -match '(?i)^\s*(You.ve hit your .{0,30}limit|.{0,30}usage limit reached|.{0,40}limit reached)' -and $s.Text -notmatch '(?i)context limit'
    if ($isLimit)                  { "LIMIT $Id $sum :: $tail"; exit 10 }
    if (-not $alive)               { "WINDOW-CLOSED $Id $sum :: $tail"; exit 4 }
    if ($s.Last -eq 'assistant' -and -not $s.ApiError -and ($s.TurnEnd -or $s.Stop -in 'end_turn', 'stop_sequence' -or $idle -ge 3 * $QuietSeconds)) {
        "DONE $Id $sum :: $tail"; exit 0
    }
    if ($idle -ge 60 * $StallMinutes) { "STALLED $Id idle $([int]($idle/60)) min, last=$($s.Last) $sum :: $tail"; exit 3 }
    if ($mins -ge $MaxMinutes)        { "TIMEOUT $Id still running after $MaxMinutes min, last=$($s.Last) $sum"; exit 5 }
}

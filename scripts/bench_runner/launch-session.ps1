# Opens ONE interactive pure-claude session (no -p) for a benchmark folder, in
# this console window. Captures readable thinking summaries via interactive mode.
param(
    [Parameter(Mandatory)][string]$Id,          # e.g. u01, a01, o06, f01, c01
    [Parameter(Mandatory)][string]$SessionId,
    [string]$Root = '',
    [string]$ResumeMessage,                     # set = resume that session with this message
    [string]$Model = 'claude-opus-5-6',
    [string]$Effort = 'xhigh'
)
$root = if ($Root) { (Resolve-Path -LiteralPath $Root).Path } else { Split-Path -Parent $PSScriptRoot }
$dir  = (Get-ChildItem -LiteralPath $root -Directory | Where-Object { $_.Name -like "$Id - *" } | Select-Object -First 1).FullName
if (-not $dir) { Write-Error "no folder for $Id under $root"; exit 2 }
Set-Location -LiteralPath $dir
$Host.UI.RawUI.WindowTitle = "bench $Id ($Model $Effort)"

$env:ENABLE_CLAUDEAI_MCP_SERVERS   = 'false'
$env:CLAUDE_CODE_NO_MODEL_FALLBACK = '1'      # a one-model benchmark must not switch model on a limit

$claudeDir = Join-Path $HOME '.claude'
$mcpFile   = Join-Path $claudeDir 'gsq-empty-mcp.json'
$setFile   = Join-Path $claudeDir 'pure-claude-settings.json'
if (-not (Test-Path -LiteralPath $mcpFile)) { New-Item -ItemType Directory -Force $claudeDir | Out-Null; [IO.File]::WriteAllText($mcpFile, '{"mcpServers":{}}') }
if (-not (Test-Path -LiteralPath $setFile)) { New-Item -ItemType Directory -Force $claudeDir | Out-Null; [IO.File]::WriteAllText($setFile, '{"disableAllHooks":true}') }

$pure = @('--model', $Model, '--effort', $Effort,
          '--strict-mcp-config', '--mcp-config', $mcpFile, '--no-chrome',
          '--disable-slash-commands', '--settings', $setFile,
          '--permission-mode', 'auto')

if ($ResumeMessage) {
    claude @pure --resume $SessionId $ResumeMessage
}
else {
    $prompt = (Get-Content -LiteralPath (Join-Path $dir 'PROMPT.txt') -Raw).Trim()
    claude @pure --session-id $SessionId $prompt
}
exit 0   # so the window closes once claude has ended

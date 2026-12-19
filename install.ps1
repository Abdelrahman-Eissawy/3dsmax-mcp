# 3ds Max MCP installer for Claude Desktop (Windows).
# Run it by double-clicking install.bat, or with the one-line command in the README.
# It installs uv if missing, adds the bridge to every 3ds Max version (2021 and newer) on this PC,
# installs the small MCP server and adds it to Claude Desktop's config (with a backup).
$ErrorActionPreference = 'Stop'
$Name    = '3dsmax'
$Repo    = 'Abdelrahman-Eissawy/3dsmax-mcp'
$Branch  = 'main'
$Target  = Join-Path $env:USERPROFILE 'mcp-servers\3dsmax-mcp'

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }

# 1. uv (sets up Python and the packages)
Step 'Checking uv'
$uvCmd = Get-Command uv -ErrorAction SilentlyContinue
if ($uvCmd) { $uv = $uvCmd.Source }
else {
    Write-Host 'uv not found. Installing it from astral.sh ...'
    Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
    $uv = Join-Path $env:USERPROFILE '.local\bin\uv.exe'
    if (-not (Test-Path $uv)) { throw 'uv was installed but uv.exe was not found. Close this window, open a new one and run the installer again.' }
}
Write-Host "uv: $uv"

# 2. Files: from this folder if the script sits next to them, otherwise downloaded from GitHub
Step "Copying the files to $Target"
New-Item -ItemType Directory -Force -Path $Target | Out-Null
$here = if ($PSScriptRoot) { $PSScriptRoot } else { '' }
if ($here -and (Test-Path (Join-Path $here 'bridge'))) { $src = $here }
else {
    $zip = Join-Path $env:TEMP '3dsmax-mcp.zip'
    $tmp = Join-Path $env:TEMP '3dsmax-mcp-unzip'
    Invoke-WebRequest "https://github.com/$Repo/archive/refs/heads/$Branch.zip" -OutFile $zip -UseBasicParsing
    if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
    Expand-Archive $zip -DestinationPath $tmp
    $src = (Get-ChildItem $tmp -Directory | Select-Object -First 1).FullName
}
if ((Resolve-Path $src).Path.TrimEnd('\') -ne (Resolve-Path $Target).Path.TrimEnd('\')) {
    Copy-Item (Join-Path $src 'server'), (Join-Path $src 'bridge') -Destination $Target -Recurse -Force
}
try { Get-ChildItem $Target -Recurse -File | Unblock-File -ErrorAction SilentlyContinue } catch { }

# 3. Python packages
Step 'Installing Python packages (mcp)'
& $uv sync --directory (Join-Path $Target 'server')
if ($LASTEXITCODE -ne 0) { throw 'uv sync failed. Read the message above, then run the installer again.' }

# 4. A small startup script in every 3ds Max found on this PC. It starts the bridge when 3ds Max opens.
Step 'Adding the bridge to 3ds Max'
$bridgePy = Join-Path $Target 'bridge\max_mcp_bridge.py'
$ms = [IO.File]::ReadAllText((Join-Path $Target 'bridge\claude_mcp_bridge.ms.template')).Replace('__BRIDGE_PY__', $bridgePy)
$count = 0
Get-ChildItem (Join-Path $env:LOCALAPPDATA 'Autodesk\3dsMax') -Directory -Filter '20* - 64bit' -ErrorAction SilentlyContinue | ForEach-Object {
    $year = [int]$_.Name.Substring(0, 4)
    if ($year -lt 2021) { Write-Host "$($_.Name) : skipped (needs 3ds Max 2021 or newer)"; return }
    foreach ($lang in (Get-ChildItem $_.FullName -Directory | Where-Object { $_.Name -match '^[A-Z]{3}$' })) {
        $startup = Join-Path $lang.FullName 'scripts\startup'
        New-Item -ItemType Directory -Force -Path $startup | Out-Null
        [IO.File]::WriteAllText((Join-Path $startup 'claude_mcp_bridge.ms'), $ms, (New-Object Text.UTF8Encoding($false)))
        Write-Host "3ds Max $year ($($lang.Name)) : installed"
        $count++
    }
}
if ($count -eq 0) { Write-Host 'No 3ds Max 2021 or newer was found for this Windows user. Open 3ds Max once, close it, then run this installer again.' -ForegroundColor Yellow }

# 5. Claude Desktop config. The Microsoft Store / MSIX build keeps its own copy, so both places are updated.
Step 'Adding the server to Claude Desktop'
$configs = @((Join-Path $env:APPDATA 'Claude\claude_desktop_config.json'))
Get-ChildItem (Join-Path $env:LOCALAPPDATA 'Packages') -Directory -Filter 'Claude_*' -ErrorAction SilentlyContinue | ForEach-Object {
    $configs += (Join-Path $_.FullName 'LocalCache\Roaming\Claude\claude_desktop_config.json')
}
$entry = [pscustomobject]@{ command = $uv; args = @('--directory', (Join-Path $Target 'server'), 'run', 'server.py') }
$done = 0
foreach ($path in $configs) {
    $dir = Split-Path $path
    if (-not (Test-Path $dir)) { continue }   # that build of Claude Desktop isn't installed
    $cfg = [pscustomobject]@{}
    if (Test-Path $path) {
        $raw = [IO.File]::ReadAllText($path)
        if ($raw.Trim()) {
            try { $cfg = $raw | ConvertFrom-Json } catch { throw "Could not read $path (it is not valid JSON). Fix or delete it, then run the installer again." }
            Copy-Item $path "$path.backup-$(Get-Date -Format yyyyMMdd-HHmmss)"
        }
    }
    if (-not $cfg.PSObject.Properties['mcpServers']) { $cfg | Add-Member -NotePropertyName mcpServers -NotePropertyValue ([pscustomobject]@{}) }
    if ($cfg.mcpServers.PSObject.Properties[$Name]) { $cfg.mcpServers.PSObject.Properties.Remove($Name) }
    $cfg.mcpServers | Add-Member -NotePropertyName $Name -NotePropertyValue $entry
    [IO.File]::WriteAllText($path, ($cfg | ConvertTo-Json -Depth 32), (New-Object Text.UTF8Encoding($false)))
    Write-Host "Updated $path"
    $done++
}
if ($done -eq 0) {
    Write-Host 'Claude Desktop was not found on this PC. Install it from https://claude.ai/download, open it once, then run this installer again.' -ForegroundColor Yellow
    exit 1
}

Step 'Done'
Write-Host '1) Close 3ds Max if it is open, then start it. The MAXScript Listener (F11) shows: 3ds Max MCP Bridge ... listening.'
Write-Host '2) Quit Claude Desktop fully (right-click its icon near the clock, Quit) and open it again.'
Write-Host '3) In a Claude chat, ask: "Check the 3ds Max connection."'

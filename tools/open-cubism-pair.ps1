param(
    [Parameter(Mandatory)][string]$Reference,
    [Parameter(Mandatory)][string]$Work,
    [string]$Editor
)
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSHOME 'Modules\Microsoft.PowerShell.Utility\Microsoft.PowerShell.Utility.psd1')
Import-Module (Join-Path $PSHOME 'Modules\Microsoft.PowerShell.Security\Microsoft.PowerShell.Security.psd1')
. (Join-Path $PSScriptRoot 'cubism-window-status.ps1')
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$referenceFile = Get-Item -LiteralPath $Reference
$workFile = Get-Item -LiteralPath $Work
if ($referenceFile.Extension -ne '.cmo3' -or $workFile.Extension -notin @('.psd','.cmo3')) {
    throw 'Die Referenz muss eine CMO3 sein. Das Arbeitsfenster benötigt eine eigene PSD oder CMO3.'
}
$referenceHash = (Get-FileHash -LiteralPath $referenceFile.FullName).Hash
if ($referenceHash -eq (Get-FileHash -LiteralPath $workFile.FullName).Hash) {
    throw 'Referenz und Arbeitsmaterial sind identisch.'
}
if (-not $Editor) {
    # A configured Master is authoritative for both windows. Keep the
    # standalone launcher available on machines without a registered Master.
    $master = $env:APEX_CUBISM_MCP_SERVER
    $node = 'node.exe'
    if (-not $master) {
        $codex = Get-Command 'codex.cmd','codex.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($codex) {
            # Windows PowerShell can surface native stderr as a terminating
            # error when Codex has no registration on this machine.
            $raw = try { & $codex.Source mcp get cubism --json 2>$null } catch { $null }
            if ($LASTEXITCODE -eq 0 -and $raw) {
                $config = ($raw -join [Environment]::NewLine) | ConvertFrom-Json
                $transport = $config.transport
                if ($config.enabled -ne $false -and $transport.type -eq 'stdio' -and @($transport.args).Count -eq 1 -and
                    [IO.Path]::GetFileNameWithoutExtension($transport.command) -eq 'node') {
                    $master = $transport.args[0]
                    $node = $transport.command
                }
            }
        }
    }
    if ($master) {
        if (-not [IO.Path]::IsPathRooted($master) -or -not (Test-Path -LiteralPath $master -PathType Leaf)) {
            throw 'Der konfigurierte Cubism-Master wurde nicht gefunden.'
        }
        & $node (Join-Path $PSScriptRoot 'cubism-master-pair.mjs') $master $referenceFile.FullName $workFile.FullName
        if ($LASTEXITCODE -ne 0) {throw 'Der Cubism-Master konnte den Arbeitsplatz nicht öffnen.'}
        return
    }
}
if (-not $Editor) {
    $Editor = Get-ChildItem -LiteralPath $env:ProgramFiles -Directory -Filter 'Live2D Cubism *' |
        Sort-Object Name -Descending | ForEach-Object {Join-Path $_.FullName 'CubismEditor5.exe'} |
        Where-Object {Test-Path -LiteralPath $_ -PathType Leaf} | Select-Object -First 1
}
$launcher = Get-Item -LiteralPath $Editor
$signature = Get-AuthenticodeSignature -LiteralPath $launcher.FullName
if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch '(^|, )O=Live2D Inc\.,') {
    throw 'Der installierte Cubism-Editor konnte nicht verifiziert werden.'
}
$java = Join-Path $launcher.DirectoryName 'app\jre\bin\java.exe'
function Find-DocumentWindow([System.IO.FileInfo]$file) {
    $pending = $null
    $other = $false
    foreach ($candidate in Get-CimInstance Win32_Process -Filter "Name='java.exe'") {
        if ($candidate.ExecutablePath -ne $java -or -not $candidate.CommandLine) {continue}
        $argsText = $candidate.CommandLine.TrimEnd().Replace('/','\')
        $quoted = '"' + $file.FullName + '"'
        if (-not ($argsText.EndsWith($quoted, [StringComparison]::OrdinalIgnoreCase) -or
                  $argsText.EndsWith(' '+$file.FullName,[StringComparison]::OrdinalIgnoreCase))) {continue}
        $appProcess = Get-Process -Id $candidate.ProcessId -ErrorAction SilentlyContinue
        if ($appProcess -and $appProcess.MainWindowHandle -ne 0) {
            $status = Get-CubismDocumentStatus $appProcess.MainWindowTitle $file
            if ($status -eq 'document-visible') {return $appProcess}
            if ($status -eq 'different-document') {$other = $true}
            else {$pending = $appProcess}
        }
    }
    if ($pending) {return $pending}
    if ($other) {throw "Das gestartete Cubism-Fenster zeigt inzwischen ein anderes Dokument als $($file.Name)."}
}
function Open-DocumentWindow([System.IO.FileInfo]$file) {
    $existing = Find-DocumentWindow $file
    if ($existing -and ($file.Extension -eq '.psd' -or
            (Get-CubismDocumentStatus $existing.MainWindowTitle $file) -eq 'document-visible')) {return $existing}
    if (-not $existing) {Start-Process -FilePath $launcher.FullName -ArgumentList ('"'+$file.FullName+'"') -WindowStyle Normal}
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        Start-Sleep -Milliseconds 700
        $opened = Find-DocumentWindow $file
        if ($opened -and ($file.Extension -eq '.psd' -or
                (Get-CubismDocumentStatus $opened.MainWindowTitle $file) -eq 'document-visible')) {return $opened}
    } while ($timer.Elapsed.TotalSeconds -lt 75)
    throw "Kein eigenes Editorfenster für $($file.Name) bestätigt."
}
$refWindow = Open-DocumentWindow $referenceFile
$workWindow = Open-DocumentWindow $workFile
if ($refWindow.Id -eq $workWindow.Id -or $refWindow.MainWindowHandle -eq $workWindow.MainWindowHandle) {
    throw 'Cubism hat beide Dokumente demselben Fenster zugeordnet.'
}
if ($referenceHash -ne (Get-FileHash -LiteralPath $referenceFile.FullName).Hash) {
    throw 'Der Dateiinhalt der Referenz hat sich während des Öffnens geändert.'
}
[ordered]@{
    reference = @{file=$referenceFile.FullName; pid=$refWindow.Id; title=$refWindow.MainWindowTitle; hwnd=$refWindow.MainWindowHandle.ToInt64(); sha256=$referenceHash; status=(Get-CubismDocumentStatus $refWindow.MainWindowTitle $referenceFile)}
    work = @{file=$workFile.FullName; pid=$workWindow.Id; title=$workWindow.MainWindowTitle; hwnd=$workWindow.MainWindowHandle.ToInt64(); sha256=(Get-FileHash -LiteralPath $workFile.FullName).Hash; status=(Get-CubismDocumentStatus $workWindow.MainWindowTitle $workFile)}
} | ConvertTo-Json -Depth 3

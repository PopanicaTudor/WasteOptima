$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true

# Load the native helper without starting Docker or reading deployment settings.
$startup = Join-Path (Split-Path -Parent $PSScriptRoot) 'start-wasteoptima.ps1'
$tokens = $null
$parseErrors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($startup, [ref]$tokens, [ref]$parseErrors)
if ($parseErrors) { throw 'The startup script has PowerShell parse errors.' }
$helper = $ast.Find({
    param($node)
    $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
        $node.Name -eq 'Invoke-StartupNative'
}, $false)
if (-not $helper) { throw 'The startup native command helper was not found.' }
. ([scriptblock]::Create($helper.Extent.Text))

$engine = if ($PSVersionTable.PSEdition -eq 'Desktop') { 'powershell.exe' } else { 'pwsh.exe' }
$child = Join-Path $PSHOME $engine
$switches = @('-NoLogo', '-NoProfile', '-NonInteractive', '-EncodedCommand')

function Encode-TestCommand([string]$Source) {
    [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($Source))
}

$command = Encode-TestCommand '[Console]::Error.WriteLine("synthetic progress"); exit 0'
$errorCount = $Error.Count
$result = @(Invoke-StartupNative $child ($switches + $command))
if ($result.Count -or $Error.Count -ne $errorCount) { throw 'Successful stderr should be discarded.' }
Write-Output 'PASS native stderr with exit code 0'

$command = Encode-TestCommand '[Console]::Error.WriteLine("synthetic failure"); exit 7'
$message = $null
try {
    $null = Invoke-StartupNative $child ($switches + $command)
} catch {
    $message = $_.Exception.Message
}
if ($message -cne 'Native command exited with code 7.') { throw 'Expected a sanitized exit-code failure.' }
Write-Output 'PASS native stderr with nonzero exit code'

$command = Encode-TestCommand @'
[Console]::Error.WriteLine("synthetic progress")
[Console]::WriteLine('{"ready":true}')
exit 0
'@
$result = Invoke-StartupNative $child ($switches + $command)
if ($result -cne '{"ready":true}') { throw 'The native JSON stdout was changed.' }
Write-Output 'PASS stdout capture with simultaneous stderr'

$command = Encode-TestCommand @'
$first = [Console]::ReadLine()
$second = [Console]::ReadLine()
[Console]::Error.WriteLine("synthetic probe progress")
[Console]::WriteLine("$first/$second")
exit 0
'@
$result = Invoke-StartupNative $child ($switches + $command) -StandardInput "first`nsecond"
if ($result -cne 'first/second') { throw 'The native process did not receive both stdin lines.' }
Write-Output 'PASS native stdin pipeline'

$continued = $false
try {
    Write-Error 'synthetic strict PowerShell error'
    $continued = $true
} catch {
    if ($_.Exception.Message -cne 'synthetic strict PowerShell error') { throw }
}
if ($continued -or $ErrorActionPreference -ne 'Stop' -or -not $PSNativeCommandUseErrorActionPreference) {
    throw 'The native helper changed the caller preferences.'
}
Write-Output 'PASS strict PowerShell errors outside native execution'

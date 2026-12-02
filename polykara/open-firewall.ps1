# Let other computers reach PolyKara in a browser (polykara-cli web --host 0.0.0.0):
# adds a Windows Firewall rule for its TCP port. Run it once; it asks for
# administrator rights when it needs them, and running it again replaces the rule.
#   -Port      the web port (default 8765, as polykara-cli web --port)
#   -Anywhere  allow every address, not only computers on this computer's own network
#   -Public    also on networks Windows calls Public (by default only Private and Domain)
#   -Remove    take the rule away again
# Examples:
#   powershell -ExecutionPolicy Bypass -File open-firewall.ps1
#   powershell -ExecutionPolicy Bypass -File open-firewall.ps1 -Port 9000
#   powershell -ExecutionPolicy Bypass -File open-firewall.ps1 -Remove
param(
    [ValidateRange(1, 65535)][int]$Port = 8765,
    [switch]$Anywhere,
    [switch]$Public,
    [switch]$Remove
)
$ErrorActionPreference = "Stop"

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    # Run again as administrator with the same choices, and wait for it.
    $again = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$PSCommandPath`"", "-Port", $Port)
    if ($Anywhere) { $again += "-Anywhere" }
    if ($Public) { $again += "-Public" }
    if ($Remove) { $again += "-Remove" }
    $run = Start-Process powershell -Verb RunAs -ArgumentList $again -Wait -PassThru
    exit $run.ExitCode
}

$name = "PolyKara web (TCP $Port)"
Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
if ($Remove) {
    Write-Host "Removed the firewall rule '$name' (if there was one)."
    exit 0
}

$profiles = if ($Public) { "Domain", "Private", "Public" } else { "Domain", "Private" }
$from = if ($Anywhere) { "Any" } else { "LocalSubnet" }
New-NetFirewallRule -DisplayName $name -Description "PolyKara in a browser from other computers (polykara-cli web --host 0.0.0.0)." `
    -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port `
    -Profile $profiles -RemoteAddress $from | Out-Null

Write-Host "Opened TCP port $Port for PolyKara: networks $($profiles -join ', '); from $(if ($Anywhere) { 'any address' } else { 'this network only' })."
$network = Get-NetConnectionProfile -ErrorAction SilentlyContinue | Where-Object { $_.NetworkCategory -eq "Public" }
if ($network -and -not $Public) {
    Write-Host "Note: '$($network.Name -join ', ')' is a Public network, where this rule does not apply. Make it Private in Windows Settings > Network, or run again with -Public."
}
Write-Host "Start the server with: polykara-cli web --host 0.0.0.0 --password <a password>"
Write-Host "Then open http://$($env:COMPUTERNAME):$Port/ on the other computer."

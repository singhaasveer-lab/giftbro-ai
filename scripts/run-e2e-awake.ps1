# Run the browser tests while asking Windows not to idle into sleep (Modern Standby stops the tests and makes them time out).
#
# It only makes a temporary request for THIS process (SetThreadExecutionState), changes no power setting or permission, and releases the request
# when the tests end. It cannot stop sleep that a person causes (closing the lid, the power button, "Sleep" in the Start menu, a flat battery).
#
#   powershell -File scripts\run-e2e-awake.ps1                 # the whole suite (build the frontend first: npm run build)
#   powershell -File scripts\run-e2e-awake.ps1 e2e/csp.spec.ts # any Playwright arguments
$ErrorActionPreference = "Stop"
Add-Type -Namespace GiftBro -Name Power -MemberDefinition '[System.Runtime.InteropServices.DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint esFlags);'
$continuous = [uint32]"0x80000000"
$keep = [uint32]"0x80000003"   # continuous + system required + display required (Modern Standby begins when the display turns off)
$code = 1
if ([GiftBro.Power]::SetThreadExecutionState($keep) -eq 0) { Write-Warning "Could not ask Windows to stay awake; the tests will run anyway." }
try {
    Push-Location (Join-Path $PSScriptRoot "..\frontend")
    try {
        & npx.cmd playwright test @args
        $code = $LASTEXITCODE
    } finally { Pop-Location }
} finally {
    [void][GiftBro.Power]::SetThreadExecutionState($continuous)
}
exit $code

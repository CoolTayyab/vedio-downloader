# Puts everything back: stops the site, removes auto-start, restores the plugged-in power settings
# that were in place on 2026-12-23 (lid closed = sleep, sleep after 30 minutes).
$task = 'Tayyab Downloader Site'
$powercfg = "$env:SystemRoot\System32\powercfg.exe"
Stop-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
Get-Process cloudflared -ErrorAction SilentlyContinue | Where-Object Path -eq (Join-Path $PSScriptRoot 'tools\cloudflared\cloudflared.exe') | Stop-Process -Force
Unregister-ScheduledTask -TaskName $task -Confirm:$false -ErrorAction SilentlyContinue
& $powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 1
& $powercfg /setacvalueindex SCHEME_CURRENT SUB_SLEEP STANDBYIDLE 1800
& $powercfg /setactive SCHEME_CURRENT
'Done. The site no longer starts by itself and the old power settings are back.'

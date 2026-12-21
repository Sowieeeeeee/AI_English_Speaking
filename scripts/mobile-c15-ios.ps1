$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$plist = Join-Path $root 'mobile\ios\Runner\Info.plist'
$delegate = Join-Path $root 'mobile\ios\Runner\AppDelegate.swift'
if (-not (Test-Path $plist) -or -not (Test-Path $delegate)) {
    throw 'iOS Runner files are incomplete'
}
$plistText = Get-Content -Raw -LiteralPath $plist
$delegateText = Get-Content -Raw -LiteralPath $delegate
$checks = [ordered]@{
    info_plist_microphone = $plistText -match 'NSMicrophoneUsageDescription'
    audio_channel = $delegateText -match 'speaking_coach/audio'
    frame_channel = $delegateText -match 'speaking_coach/audio_frames'
    keychain = $delegateText -match 'SecItem(Add|CopyMatching|Delete)'
    pcm16_conversion = $delegateText -match 'pcmFormatInt16' -and $delegateText -match '16_000'
    xcodebuild_available = [bool](Get-Command xcodebuild -ErrorAction SilentlyContinue)
}
if ($checks.info_plist_microphone -eq $false -or $checks.audio_channel -eq $false -or
    $checks.frame_channel -eq $false -or $checks.keychain -eq $false -or
    $checks.pcm16_conversion -eq $false) {
    throw 'iOS source readiness checks failed'
}
[pscustomobject]@{ status = 'ready'; checks = $checks } | ConvertTo-Json -Compress

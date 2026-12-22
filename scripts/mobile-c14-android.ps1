param(
    [string]$ApkPath = "$PSScriptRoot\..\mobile\build\app\outputs\flutter-apk\app-debug.apk",
    [string]$BackendUrl = "",
    [switch]$Install,
    [switch]$RequireHttps
)

$ErrorActionPreference = "Stop"
$apk = [System.IO.Path]::GetFullPath($ApkPath)
if (-not (Test-Path -LiteralPath $apk -PathType Leaf)) {
    throw "APK not found: $apk"
}

if ($RequireHttps -and $BackendUrl.Trim()) {
    $backendUri = [Uri]::new($BackendUrl.Trim())
    if ($backendUri.Scheme -ne 'https' -or [string]::IsNullOrWhiteSpace($backendUri.Host) -or
        $backendUri.UserInfo -or $backendUri.Query -or $backendUri.Fragment) {
        throw "-RequireHttps requires a complete HTTPS backend URL without credentials, query, or fragment"
    }
}

$aapt = Get-ChildItem "$env:ANDROID_SDK_ROOT\build-tools" -Recurse -Filter aapt.exe -ErrorAction SilentlyContinue |
    Sort-Object FullName -Descending | Select-Object -First 1
if (-not $aapt) { throw "Android build-tools aapt.exe was not found" }

$badging = (& $aapt.FullName dump badging $apk 2>&1 | Out-String)
$package = [regex]::Match($badging, "package: name='([^']+)'").Groups[1].Value
$version = [regex]::Match($badging, "versionName='([^']+)'").Groups[1].Value
$permissions = @(
    [regex]::Matches($badging, "uses-permission: name='([^']+)'") |
        ForEach-Object { $_.Groups[1].Value }
)
foreach ($required in @('android.permission.INTERNET', 'android.permission.RECORD_AUDIO')) {
    if ($permissions -notcontains $required) { throw "APK is missing permission: $required" }
}

$hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $apk).Hash
$adb = Get-Command adb -ErrorAction SilentlyContinue
$devices = @()
if ($adb) {
    $devices = @(adb devices | Select-Object -Skip 1 | Where-Object { $_ -match "\S+\s+device$" })
}
if ($Install) {
    if ($devices.Count -ne 1) { throw "-Install requires exactly one authorized Android device" }
    adb install -r $apk | Out-Host
}

$health = $null
if ($BackendUrl.Trim()) {
    $health = Invoke-RestMethod -Uri ($BackendUrl.TrimEnd('/') + '/api/health') -TimeoutSec 20
}

[pscustomobject]@{
    status = 'ready'
    apk = $apk
    package = $package
    version = $version
    sha256 = $hash
    permissions = $permissions
    adb_available = [bool]$adb
    authorized_devices = $devices.Count
    backend_url = if ($BackendUrl.Trim()) { $BackendUrl.Trim() } else { $null }
    https_required = [bool]$RequireHttps
    backend_status = if ($health) { $health.status } else { 'not_checked' }
    backend_mock_mode = if ($health) { $health.mock_mode } else { $null }
} | ConvertTo-Json -Compress

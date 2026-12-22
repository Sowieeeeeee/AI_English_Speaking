param(
    [Parameter(Mandatory = $true)]
    [string]$BackendUrl,
    [switch]$Install
)

$ErrorActionPreference = 'Stop'
$root = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$backendUri = [Uri]::new($BackendUrl.Trim())
if ($backendUri.Scheme -ne 'https' -or [string]::IsNullOrWhiteSpace($backendUri.Host) -or
    $backendUri.UserInfo -or $backendUri.Query -or $backendUri.Fragment) {
    throw 'BackendUrl must be a complete HTTPS URL without credentials, query, or fragment'
}

Push-Location (Join-Path $root 'mobile')
try {
    flutter build apk --debug --no-pub "--dart-define=COACH_BACKEND_URL=$($BackendUrl.Trim())"
} finally {
    Pop-Location
}

& (Join-Path $PSScriptRoot 'mobile-c14-android.ps1') `
    -ApkPath (Join-Path $root 'mobile\build\app\outputs\flutter-apk\app-debug.apk') `
    -BackendUrl $BackendUrl `
    -RequireHttps `
    -Install:$Install

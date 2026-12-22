$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$apk = Join-Path $root 'mobile\build\app\outputs\flutter-apk\app-debug.apk'
$status = @(git -C $root status --porcelain=v1)
$branch = (git -C $root branch --show-current).Trim()
$sha = (git -C $root rev-parse HEAD).Trim()
$remote = ((git -C $root ls-remote origin "refs/heads/$branch") -split "`t")[0]
$apkInfo = $null
if (Test-Path -LiteralPath $apk) {
    $apkInfo = [pscustomobject]@{
        path = $apk
        sha256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $apk).Hash
        bytes = (Get-Item -LiteralPath $apk).Length
    }
}
$forbidden = @(
    git -C $root diff --name-only HEAD
    git -C $root diff --cached --name-only
) | Where-Object { $_ -match '(^|/)(\.env($|\.)|sessions|uploads|\.g1-pilot)(/|$)|\.(pem|p12|key|jks|keystore|wav|mp3|webm|pcm|sqlite3?|db)$' }
[pscustomobject]@{
    status = if ($forbidden.Count -eq 0) { 'deferred' } else { 'blocked_sensitive_path' }
    branch = $branch
    local_sha = $sha
    remote_sha = $remote
    remote_matches = $sha -eq $remote
    worktree_dirty = $status.Count -gt 0
    forbidden_paths = @($forbidden)
    android_apk = $apkInfo
    android_device_acceptance = 'pending_device'
    ios_build = 'deferred_no_macos'
    release_decision = 'Android 候选版等待 C14 HTTPS 重建和真机，iOS C15 无 macOS 无限期暂搁'
} | ConvertTo-Json -Depth 5

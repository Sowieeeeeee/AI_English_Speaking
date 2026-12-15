# Offline Windows voice synthesis. All PCM stays in the child/parent pipe.
param([switch]$Reply, [ValidateRange(-2, 2)][int]$Rate = 0)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $voice.SelectVoice('Microsoft Zira Desktop')
    $voice.Rate = $Rate
    $voice.Volume = 85
    $sampleRate = if ($Reply) { 24000 } else { 16000 }
    $format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(
        $sampleRate, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
        [System.Speech.AudioFormat.AudioChannel]::Mono
    )
    if ($Reply) { [Console]::WriteLine('READY') }
    $phrases = [Console]::In.ReadToEnd() | ConvertFrom-Json
    foreach ($phrase in $phrases) {
        $stream = New-Object System.IO.MemoryStream
        try {
            $voice.SetOutputToAudioStream($stream, $format)
            $voice.Speak($phrase)
            $voice.SetOutputToNull()
            [Console]::WriteLine([Convert]::ToBase64String($stream.ToArray()))
        } finally {
            $stream.Dispose()
        }
    }
} finally {
    $voice.Dispose()
}

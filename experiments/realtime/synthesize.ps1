# Offline Windows voice synthesis. All PCM stays in the child/parent pipe.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $voice.SelectVoice('Microsoft Zira Desktop')
    $voice.Rate = 0
    $voice.Volume = 85
    $format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(
        16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
        [System.Speech.AudioFormat.AudioChannel]::Mono
    )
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

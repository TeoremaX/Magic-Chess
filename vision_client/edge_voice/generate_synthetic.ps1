# Optional, local Windows speech synthesis. No real data is changed.
param([string]$Output = "results\synthetic_tts")
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $voices = @($synth.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq 'es' })
    if ($voices.Count -eq 0) {
        Write-Host "No hay voces espanolas System.Speech instaladas. Puedes entrenar sin TTS."
        exit 0
    }
    $fmt = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000,[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono)
    $words = @('alfa','bravo','charlie','delta','eco','foxtrot','golf','hotel','uno','dos','tres','cuatro','cinco','seis','siete','ocho','confirmar','cancelar')
    $unknown = @('hola','adios','nueve','diez','cero','peon','caballo','torre','reina','vamos','espera','ajedrez','blanco','negro')
    $root = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Output)
    $idx = 0
    foreach ($voice in $voices) {
        $idx++
        $synth.SelectVoice($voice.VoiceInfo.Name)
        Write-Host "Voz: $($voice.VoiceInfo.Name)"
        foreach ($rate in @(-2,0,2)) {
            $synth.Rate = $rate
            foreach ($word in ($words+$unknown)) {
                $label = if ($word -in $unknown) {'desconocido'} else {$word}
                $dir = Join-Path $root $label
                New-Item -ItemType Directory -Force $dir | Out-Null
                $dest = Join-Path $dir ("v{0}_r{1}_{2}.wav" -f $idx,$rate,$word)
                $synth.SetOutputToWaveFile($dest,$fmt)
                $synth.Speak($word)
                $synth.SetOutputToNull()
            }
        }
    }
    Write-Host "TTS guardado aparte en $root ; no cuenta como audio de participante."
} finally { $synth.Dispose() }

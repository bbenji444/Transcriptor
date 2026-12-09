<#
.SYNOPSIS
  Convierte en voz los guiones de prueba (tests/fixtures/guiones/*.json).

.DESCRIPTION
  Primer paso de `make audios-sinteticos`. Usa las voces de Windows
  (Windows.Media.SpeechSynthesis: Pablo, Laura y Helena, de español) para
  decir cada turno de cada guion y deja un WAV por turno en
  tests/fixtures/audios/raw/<guion>/<nn>.wav. El segundo paso
  (scripts/armar_audios.py, en Ubuntu) los junta en una llamada.

  Corre en Windows porque las voces son de Windows; en Ubuntu (WSL) se
  llama con powershell.exe. Los audios son sintéticos y no van a git
  (CLAUDE.md §7 y .gitignore).

  No hace: no junta los turnos ni toca la base; no manda nada a la red.

.PARAMETER Guiones
  Carpeta con los guiones JSON.

.PARAMETER Salida
  Carpeta donde quedan los WAV por turno (se reemplazan).
#>
param(
  [string]$Guiones = (Join-Path $PSScriptRoot '..\tests\fixtures\guiones'),
  [string]$Salida = (Join-Path $PSScriptRoot '..\tests\fixtures\audios\raw')
)

$ErrorActionPreference = 'Stop'

Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Media.SpeechSynthesis.SpeechSynthesizer, Windows.Media.SpeechSynthesis, ContentType = WindowsRuntime] | Out-Null
[Windows.Storage.Streams.DataReader, Windows.Storage.Streams, ContentType = WindowsRuntime] | Out-Null

# Las operaciones de WinRT son asíncronas; PowerShell 5.1 las espera
# convirtiéndolas en Task de .NET con AsTask.
$asTaskGeneric = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
  $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1

function Wait-WinRt($Operation, [Type]$ResultType) {
  $task = $asTaskGeneric.MakeGenericMethod($ResultType).Invoke($null, @($Operation))
  $task.Wait(-1) | Out-Null
  return $task.Result
}

function Get-Voice([string]$Name) {
  $voice = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices |
    Where-Object { $_.DisplayName -like "*$Name*" } | Select-Object -First 1
  if (-not $voice) { throw "No está instalada la voz «$Name» de Windows (Configuración > Hora e idioma > Voz)." }
  return $voice
}

$synth = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
$files = Get-ChildItem -Path $Guiones -Filter '*.json' | Sort-Object Name
if (-not $files) { throw "No hay guiones en $Guiones." }

foreach ($file in $files) {
  $guion = Get-Content -Raw -Encoding UTF8 -Path $file.FullName | ConvertFrom-Json
  $folder = Join-Path $Salida $guion.id
  if (Test-Path $folder) { Remove-Item -Recurse -Force -Path $folder }
  New-Item -ItemType Directory -Force -Path $folder | Out-Null
  $n = 0
  foreach ($turn in $guion.turns) {
    $n++
    $synth.Voice = Get-Voice $turn.voice
    $stream = Wait-WinRt ($synth.SynthesizeTextToStreamAsync($turn.text)) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])
    $reader = New-Object Windows.Storage.Streams.DataReader($stream.GetInputStreamAt(0))
    $size = [uint32]$stream.Size
    Wait-WinRt ($reader.LoadAsync($size)) ([uint32]) | Out-Null
    $bytes = New-Object byte[] $size
    $reader.ReadBytes($bytes)
    $reader.Dispose()
    $stream.Dispose()
    [IO.File]::WriteAllBytes((Join-Path $folder ('{0:D2}.wav' -f $n)), $bytes)
  }
  Write-Output ("{0}: {1} turnos" -f $guion.id, $n)
}

# Development tool, for 2560x1440 recordings.
# Cut two small, silent sample videos from a finished recording, for building the kill parser.
# round=up makes sample frame n show the source frame at exactly n/fps seconds.
param([Parameter(Mandatory)][string]$Source, [string]$OutDir = "$HOME\Videos\Valorant\samples")
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force $OutDir | Out-Null
$name = [IO.Path]::GetFileNameWithoutExtension($Source)
$feed = Join-Path $OutDir "${name}_killfeed_4fps.mp4"
$view = Join-Path $OutDir "${name}_overview_0.5fps.mp4"
$filter = '[0:v]split=2[a][b];' +
    '[a]fps=4:start_time=0:round=up,crop=1024:504:1536:0,format=yuv420p[feed];' +
    '[b]fps=1/2:start_time=0:round=up,scale=1280:720,format=yuv420p[view]'
$enc = '-c:v', 'libx264', '-preset', 'fast', '-movflags', '+faststart'
(Get-Process -Id $PID).PriorityClass = 'BelowNormal'  # ffmpeg inherits it
ffmpeg -v error -y -hwaccel d3d11va -i $Source -filter_complex $filter `
    -map '[feed]' @enc -crf 18 -g 8 $feed `
    -map '[view]' @enc -crf 20 -g 5 $view
if ($LASTEXITCODE) { throw "ffmpeg failed with exit code $LASTEXITCODE" }
foreach ($f in $feed, $view) {
    "$f  $([math]::Round((Get-Item $f).Length / 1MB, 1)) MB"
    ffprobe -v error -show_entries stream=width,height,r_frame_rate,nb_frames,duration -of csv=p=0 $f
}

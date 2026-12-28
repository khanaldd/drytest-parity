# Reads the words drawn in pictures with the text recognition that is part of Windows (no download, nothing leaves the PC).
# Input: one picture path per line. Output: "ready <language>", then for each picture one JSON line:
# {"lines": [["text", left, top, right, bottom], ...]}. Used by android_look.ScreenWords.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
[Console]::InputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Wait-Result($operation, $type) {
    $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation))
    $null = $task.Wait(-1)
    $task.Result
}
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) { [Console]::Out.WriteLine('none'); exit 1 }
[Console]::Out.WriteLine('ready ' + $engine.RecognizerLanguage.LanguageTag)
while ($null -ne ($path = [Console]::In.ReadLine())) {
    $lines = @()
    try {
        $file = Wait-Result ([Windows.Storage.StorageFile]::GetFileFromPathAsync($path)) ([Windows.Storage.StorageFile])
        $stream = Wait-Result ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
        try {
            $decoder = Wait-Result ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
            $picture = Wait-Result ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
            $read = Wait-Result ($engine.RecognizeAsync($picture)) ([Windows.Media.Ocr.OcrResult])
        } finally { $stream.Dispose() }
        foreach ($line in $read.Lines) {
            $left = 1e9; $top = 1e9; $right = 0; $bottom = 0
            foreach ($word in $line.Words) {
                $box = $word.BoundingRect
                $left = [Math]::Min($left, $box.X); $top = [Math]::Min($top, $box.Y)
                $right = [Math]::Max($right, $box.X + $box.Width); $bottom = [Math]::Max($bottom, $box.Y + $box.Height)
            }
            $lines += , @($line.Text, [int]$left, [int]$top, [int]$right, [int]$bottom)
        }
    } catch { $lines = @() }
    [Console]::Out.WriteLine((ConvertTo-Json -Compress -Depth 4 @{ lines = $lines }))
}

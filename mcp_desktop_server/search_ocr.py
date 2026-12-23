"""Local Windows OCR for the visible Best match area. No files or provider."""
import io
import json
import os
import subprocess

_OCR = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime]
$method = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetGenericArguments().Count -eq 1 -and
    $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation' + [char]96 + '1'
} | Select-Object -First 1
function Wait-OcrOperation($op, $type) {
    $task = $method.MakeGenericMethod($type).Invoke($null,@($op))
    $task.GetAwaiter().GetResult()
}
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if (!$engine) { exit 2 }
$bytes = New-Object System.IO.MemoryStream
[Console]::OpenStandardInput().CopyTo($bytes)
$bytes.Position=0
$stream = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($bytes)
$decoder = Wait-OcrOperation ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Wait-OcrOperation ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$data = Wait-OcrOperation ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
$words = New-Object System.Collections.ArrayList
foreach ($line in $data.Lines) {
    foreach ($word in $line.Words) {
        $r = $word.BoundingRect
        [void]$words.Add(@($word.Text,$r.X,$r.Y,$r.Width,$r.Height))
    }
}
[Console]::OutputEncoding = [Text.Encoding]::UTF8
[Console]::WriteLine((ConvertTo-Json -InputObject $words -Compress -Depth 3))
"""


def recognize(image):
    import win32api
    exe = os.path.join(win32api.GetSystemDirectory(),"WindowsPowerShell","v1.0","powershell.exe")
    env = {k:v for k,v in os.environ.items() if k.upper() in
           {"SYSTEMROOT","WINDIR","TEMP","TMP","SYSTEMDRIVE","PROGRAMFILES","USERPROFILE","LOCALAPPDATA","APPDATA"}}
    buf = io.BytesIO()
    image.convert("RGB").save(buf,format="PNG")
    result = subprocess.run([exe,"-NoProfile","-NonInteractive","-Command",_OCR],
        input=buf.getvalue(),capture_output=True,timeout=6,check=True,env=env,
        creationflags=subprocess.CREATE_NO_WINDOW)
    return json.loads(result.stdout.decode("utf-8-sig"))


def best_match(words, name, width):
    """Require three consecutive lines in one column, in doubled crop pixels."""
    lines = []
    for text,x,y,w,h in sorted(words,key=lambda row:row[2]+row[4]/2):
        if not text.strip() or min(w,h)<=0:
            continue
        if not lines or abs(y+h/2-lines[-1][1])>.6*max(h,lines[-1][2]):
            lines.append([[],y+h/2,h])
        lines[-1][0].append((x,text,x+w))
    rows = []
    for parts,mid,height in lines:
        parts.sort()
        rows.append((" ".join(p[1] for p in parts).casefold(),parts[0][0],mid,parts[-1][2],height))
    headings = [i for i,r in enumerate(rows) if r[0]=="best match"]
    if len(headings)!=1 or headings[0]+2>=len(rows):
        return None
    head,title,kind = rows[headings[0]:headings[0]+3]
    if title[0]!=" ".join(name.split()).casefold() or kind[0] not in ("app","desktop app","system app"):
        return None
    h = max(title[4],kind[4],head[4])
    if not (0<title[2]-head[2]<5*h and 0<kind[2]-title[2]<2.8*h and
            abs(title[1]-kind[1])<h and 0<=title[1]-head[1]<8*h):
        return None
    # Keep the pointer ring and label to the right of both strings for re-reading.
    x = max(title[3],kind[3])+max(50,2*h)
    if x>width-2*h:
        return None
    return round(x/2),round((title[2]+kind[2])/4)


def locate(image,name):
    return best_match(recognize(image.resize((image.width*2,image.height*2))),name,image.width*2)


def visible_match(hwnd,name,check,expected=None):
    """Only read the foreground Search panel's upper-left results column."""
    import win32gui as gui
    import mss
    from PIL import Image
    check()
    rect = gui.GetWindowRect(hwnd)
    l,t,r,b = rect
    w,h = round((r-l)*.43),round((b-t)*.52)
    if not (150<=w<=1400 and 120<=h<=1400):
        return None
    def grab():
        check()
        if gui.GetWindowRect(hwnd)!=rect:
            return None
        with mss.mss() as cap:
            raw = cap.grab((l,t,l+w,t+h))
            return Image.frombytes("RGB",raw.size,raw.rgb)
    image = grab()
    if image is None:
        return None
    original = image
    if expected:
        image = original.copy()
        edge = expected[0]-l-20
        if not 0<edge<w:
            return None
        # Exclude the assistant pointer without hiding it during the second read.
        image.paste(image.getpixel((0,0)),(edge,0,w,h))
    point = locate(image,name)
    if not point:
        return None
    x,y = point
    # Detect a result replacement while the OCR subprocess was working.
    fresh = grab()
    area = (0,max(0,y-36),x-20,min(h,y+36))
    if fresh is None or original.crop(area).tobytes()!=fresh.crop(area).tobytes():
        return None
    return l+x,t+y

import base64
import hashlib
import io
import os
import sys
from collections import deque


def compact(role, name, rect, window):
    x,y,w,h = map(round,rect)
    if w <= 0 or h <= 0:
        return None
    return dict(role=str(role)[:48], name=" ".join(str(name or "").split())[:100],
                x=x,y=y,width=w,height=h,cx=x+w//2,cy=y+h//2,window=str(window))


def windows_app_name(path, version_info):
    """Disambiguate the Codex desktop build hosted by ChatGPT.exe."""
    stem = os.path.splitext(os.path.basename(path))[0][:80]
    if stem.casefold() != "chatgpt":
        return stem
    try:
        for lang, page in version_info(path, r"\VarFileInfo\Translation"):
            prefix = f"\\StringFileInfo\\{lang:04x}{page:04x}\\"
            if (version_info(path, prefix+"ProductName")=="Codex" and
                    version_info(path, prefix+"CompanyName")=="OpenAI OpCo, LLC"):
                return "Codex"
    except (OSError, ValueError, TypeError):
        pass
    return stem


def process_identity(pid):
    """Local only. Never include a path or package ID in the model observation."""
    import ctypes
    from ctypes import wintypes as w
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.restype = w.HANDLE
    handle = kernel.OpenProcess(0x1000,False,pid)
    if not handle:
        return "",""
    try:
        size = w.DWORD(32768)
        path = ctypes.create_unicode_buffer(size.value)
        if not kernel.QueryFullProcessImageNameW(w.HANDLE(handle),0,path,ctypes.byref(size)):
            return "",""
        size = w.DWORD(512)
        appid = ctypes.create_unicode_buffer(size.value)
        code = kernel.GetApplicationUserModelId(w.HANDLE(handle),ctypes.byref(size),appid)
        return path.value,appid.value if code==0 else ""
    finally:
        kernel.CloseHandle(w.HANDLE(handle))


def application_name(pid):
    import win32api
    path,_ = process_identity(pid)
    try:
        return windows_app_name(path,win32api.GetFileVersionInfo)
    except win32api.error:
        return os.path.splitext(os.path.basename(path))[0][:80]


def window_owner(hwnd):
    import win32gui as gui
    import win32process
    pid = win32process.GetWindowThreadProcessId(hwnd)[1]
    if gui.GetClassName(hwnd)!="ApplicationFrameWindow":
        return pid
    children = set()
    def inspect(child,_):
        if gui.GetClassName(child)=="Windows.UI.Core.CoreWindow" and gui.IsWindowVisible(child):
            child_pid = win32process.GetWindowThreadProcessId(child)[1]
            if child_pid!=pid:
                children.add(child_pid)
    gui.EnumChildWindows(hwnd,inspect,None)
    return next(iter(children)) if len(children)==1 else None


def registered_owner(pid,registration):
    ident,path = registration
    actual,appid = process_identity(pid)
    if "!" in ident and appid:
        return appid.casefold()==ident.casefold()
    if path:
        return bool(actual and os.path.normpath(actual).casefold()==os.path.normpath(path).casefold())
    return bool(appid and appid.casefold()==ident.casefold())


def still_foreground(node,point=None):
    import win32gui as gui
    try:
        hwnd = int(node["window"])
        if gui.GetForegroundWindow()!=hwnd or window_owner(hwnd)!=node["pid"]:
            return False
        if point is not None:
            hit = gui.WindowFromPoint(tuple(point))
            if not hit or (hit!=hwnd and not gui.IsChild(hwnd,hit)):
                return False
            if gui.GetForegroundWindow()!=hwnd or window_owner(hwnd)!=node["pid"]:
                return False
        return True
    except (gui.error,OSError,ValueError):
        return False


def own_foreground():
    import win32gui as gui
    import win32process
    hwnd = gui.GetForegroundWindow()
    return bool(hwnd and win32process.GetWindowThreadProcessId(hwnd)[1]==os.getpid())


def focus_registered(job):
    """Recover a launch that left the previous window active. Never chase new focus."""
    import win32gui as gui
    if not job.launch_origin or gui.GetForegroundWindow()!=job.launch_origin:
        return False
    matches = []
    def inspect(hwnd,_):
        if not gui.IsWindowVisible(hwnd) or not gui.GetWindowText(hwnd) or gui.GetWindow(hwnd,4):
            return
        pid = window_owner(hwnd)
        if pid and registered_owner(pid,job.registration):
            matches.append((hwnd,pid))
    try:
        gui.EnumWindows(inspect,None)
        if len(matches)!=1:
            return False
        hwnd,pid = matches[0]
        job.check()
        if (gui.GetForegroundWindow()!=job.launch_origin or window_owner(hwnd)!=pid
                or not registered_owner(pid,job.registration)):
            return False
        focus(hwnd)
        return True
    except (gui.error,OSError):
        return False


# SearchHost can embed WebView controls below non-control containers.
# Collect only actionable rows and their own labels, never adjacent suggestions.
SEARCH_TREE = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]HANDLE_VALUE)
$scope = [System.Windows.Automation.TreeScope]::Descendants
$all = [System.Windows.Automation.Condition]::TrueCondition
$rows = New-Object System.Collections.ArrayList
$elements = $root.FindAll($scope,$all)
if ($elements.Count -gt 1800) { exit 2 }
foreach ($el in $elements) {
    $info = $el.Current
    if ($info.IsPassword -or $info.IsOffscreen -or !$info.IsEnabled) { continue }
    $role = $info.ControlType.ProgrammaticName.Split('.')[-1]
    if ($role -notin 'ListItem','Button','DataItem','Custom','Group') { continue }
    if ($role -in 'Custom','Group') {
        $pattern = $null
        if (!$el.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern,[ref]$pattern)) { continue }
    }
    $rect = $info.BoundingRectangle
    if ($rect.IsEmpty -or $rect.Width -le 0 -or $rect.Height -le 0) { continue }
    $label = [string]$info.Name
    if ($label.Length -gt 240) { continue }
    $parts = New-Object System.Collections.ArrayList
    $nested = $false
    foreach ($sub in $el.FindAll($scope,$all)) {
        $c = $sub.Current
        if ($c.IsOffscreen) { continue }
        $kind = $c.ControlType.ProgrammaticName.Split('.')[-1]
        if ($c.IsPassword -or $kind -in 'ListItem','Button','DataItem','Hyperlink','Edit') {
            $nested = $true
            break
        }
        if ($kind -eq 'Text' -and $c.Name) { [void]$parts.Add([string]$c.Name) }
    }
    if ($nested) { continue }
    [void]$rows.Add(@($role,$label,$rect.X,$rect.Y,$rect.Width,$rect.Height,$parts))
}
[Console]::OutputEncoding = [Text.Encoding]::UTF8
[Console]::WriteLine((ConvertTo-Json -InputObject $rows -Compress -Depth 4))
"""


def decode_search(rows,hwnd):
    results = []
    for role,label,x,y,w,h,parts in rows:
        row = compact(role+"Control",label,(x,y,w,h),hwnd)
        if row:
            row["name"] = " ".join(label.split())
            row["parts"] = [" ".join(p.split()) for p in parts]
            results.append(row)
    return results


def hosted_controls(hwnd,activation=None,*,search=False):
    """Read the Windows UI Automation tree with the inbox .NET bindings."""
    import subprocess
    import json
    import win32api
    # Fixed code and an integer handle only. Never interpolate planner or UI text.
    script = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
$queue = New-Object System.Collections.Queue
$queue.Enqueue([System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]HANDLE_VALUE))
$rows = New-Object System.Collections.ArrayList
$buttons = @{}
for ($i=0; $i -lt 450 -and $queue.Count -gt 0 -and $rows.Count -lt 110; $i++) {
    $node = $queue.Dequeue()
    $info = $node.Current
    if ($info.IsPassword) { continue }
    $child = $walker.GetFirstChild($node)
    while ($null -ne $child -and $queue.Count -lt 450) {
        $queue.Enqueue($child)
        $child = $walker.GetNextSibling($child)
    }
    if ($info.IsOffscreen) { continue }
    $role = $info.ControlType.ProgrammaticName.Split('.')[-1]
    if ($role -in 'Pane','Group','Window','Custom','Document') { continue }
    $rect = $info.BoundingRectangle
    if ($rect.IsEmpty -or $rect.Width -le 0 -or $rect.Height -le 0) { continue }
    $label = [string]$info.Name
    if ($role -eq 'Edit') { $label = '' }
    if ($role -eq 'Button' -and $info.IsEnabled -and $label.Length -le 100) {
        $pattern = $null
        if ($node.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern,[ref]$pattern)) {
            $buttons[$rows.Count] = @($node,$pattern,$label,$rect)
        }
    }
    [void]$rows.Add(@($role,$label.Substring(0,[Math]::Min(100,$label.Length)),$rect.X,$rect.Y,$rect.Width,$rect.Height))
}
[Console]::OutputEncoding = [Text.Encoding]::UTF8
[Console]::WriteLine((ConvertTo-Json -InputObject $rows -Compress -Depth 3))
if (ACTIVATE_BUTTON) {
    $idx = [int][Console]::ReadLine()
    if (-not $buttons.ContainsKey($idx)) { exit 3 }
    $button,$invoke,$name,$bounds = $buttons[$idx]
    [Console]::WriteLine('ready')
    if ([Console]::ReadLine() -ne 'invoke') { exit 4 }
    $now = $button.Current
    if ($now.IsOffscreen -or -not $now.IsEnabled -or $now.IsPassword -or
        $now.Name -cne $name -or -not $now.BoundingRectangle.Equals($bounds)) { exit 4 }
    $invoke.Invoke()
}
"""
    if search:
        script = SEARCH_TREE
    exe = os.path.join(win32api.GetSystemDirectory(),"WindowsPowerShell","v1.0","powershell.exe")
    env = {k:v for k,v in os.environ.items() if k.upper() in
           {"SYSTEMROOT","WINDIR","TEMP","TMP","SYSTEMDRIVE","PROGRAMFILES","USERPROFILE","LOCALAPPDATA","APPDATA"}}
    script = script.replace("HANDLE_VALUE",str(int(hwnd))).replace("ACTIVATE_BUTTON","$true" if activation else "$false")
    args = [exe,"-NoProfile","-NonInteractive","-Command",script]
    options = dict(env=env,creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    def decode(data):
        rows = json.loads(data.decode("utf-8-sig"))
        if search:
            return decode_search(rows,hwnd)
        return [compact(role+"Control",label,rect,hwnd) for role,label,*rect in rows]
    if activation:
        return invoke_button(args,options,decode,*activation)
    try:
        result = subprocess.run(args,**options,timeout=6 if search else 4,stdin=subprocess.DEVNULL,check=True)
        return decode(result.stdout)
    except (subprocess.SubprocessError,OSError,ValueError,TypeError,OverflowError):
        if search:
            raise RuntimeError("Search accessibility read failed") from None
        return []


def invoke_button(args,options,decode,job,node,point,check):
    """Only fall back before dispatch. A timeout after Invoke may mean success."""
    import subprocess
    import threading
    import queue
    import time
    from safety_guard import Interrupted
    sent = False
    try:
        with subprocess.Popen(args,stdin=subprocess.PIPE,**options) as child:
            replies = queue.Queue()
            def receive():
                for _ in range(2):
                    replies.put(child.stdout.readline(262144))
            threading.Thread(target=receive,daemon=True).start()
            deadline = time.monotonic()+4
            def read():
                while time.monotonic()<deadline:
                    job.check()
                    try:
                        return replies.get(timeout=.05)
                    except queue.Empty:
                        pass
                raise Interrupted()
            try:
                rows = decode(read())
                matches = [i for i,b in enumerate(rows) if b and b["role"]=="ButtonControl"
                           and all(b[k]==node[k] for k in ("window","name","x","y","width","height"))]
                if len(matches)!=1:
                    return False
                child.stdin.write(f"{matches[0]}\n".encode())
                child.stdin.flush()
                if read().strip()!=b"ready":
                    return False
                check(point)
                job.check()
                sent = True
                child.stdin.write(b"invoke\n")
                child.stdin.flush()
                if child.wait(timeout=2)!=0:
                    raise Interrupted()
                return True
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()
    except (subprocess.SubprocessError,OSError,ValueError,TypeError,OverflowError):
        if sent:
            job.stop_reason = "Button activation uncertain. Check the result"
            raise Interrupted() from None
        return False


def windows(active):
    import win32gui as gui
    import win32process
    import pythoncom
    pythoncom.CoInitialize()
    try:
        foreground = gui.GetForegroundWindow()
        handles = []
        gui.EnumWindows(lambda hwnd,_: handles.append(hwnd), None)
        handles.sort(key=lambda h:h != foreground)
        try:
            import uiautomation as auto
        except ImportError:
            auto = None
        for hwnd in handles:
            if (active and (hwnd != foreground or gui.IsIconic(hwnd))) or not gui.IsWindowVisible(hwnd):
                continue
            pid = window_owner(hwnd)
            if not pid or pid == os.getpid():
                continue
            if not gui.GetWindowText(hwnd):
                continue
            l,t,r,b = gui.GetWindowRect(hwnd)
            window = compact("window",gui.GetWindowText(hwnd),(l,t,r-l,b-t),hwnd)
            if window:
                window.update(app=application_name(pid),pid=pid,minimized=bool(gui.IsIconic(hwnd)),win32=True)
                yield window
            if not active and hwnd != foreground:
                continue
            if auto:
                queue = deque([auto.ControlFromHandle(hwnd)])
                for _ in range(600):
                    if not queue:
                        break
                    node = queue.popleft()
                    try:
                        if node.IsPassword:
                            continue
                        queue.extend(node.GetChildren()[:150])
                        if node.IsOffscreen:
                            continue
                        box = node.BoundingRectangle
                        role = node.ControlTypeName
                        if role not in {"PaneControl","GroupControl","WindowControl"}:
                            yield compact(role,node.Name,(box.left,box.top,box.right-box.left,box.bottom-box.top),hwnd)
                    except (OSError,RuntimeError,LookupError):
                        continue
            else:
                if gui.GetClassName(hwnd)=="ApplicationFrameWindow":
                    controls = hosted_controls(hwnd)
                    if controls:
                        yield from controls
                        continue
                children = []
                gui.EnumChildWindows(hwnd,lambda h,_: children.append(h),None)
                for h in children[:240]:
                    if not gui.IsWindowVisible(h):
                        continue
                    role = gui.GetClassName(h)
                    if role in {"Windows.UI.Core.CoreWindow","ApplicationFrameTitleBarWindow","ApplicationFrameInputSinkWindow"}:
                        continue
                    editable = "edit" in role.lower()
                    if editable and gui.GetWindowLong(h,-16) & 32:
                        continue
                    l,t,r,b = gui.GetWindowRect(h)
                    yield compact(role,"" if editable else gui.GetWindowText(h),(l,t,r-l,b-t),hwnd)
    finally:
        pythoncom.CoUninitialize()


def darwin(active):
    import ApplicationServices as ax
    from AppKit import NSWorkspace
    def attr(node,key):
        err,value = ax.AXUIElementCopyAttributeValue(node,key,None)
        return value if not err else None
    workspace = NSWorkspace.sharedWorkspace()
    front = workspace.frontmostApplication()
    apps = [front] if active else [front]+[a for a in workspace.runningApplications()
                                         if a != front and a.activationPolicy()==0]
    for app in apps:
        pid = app.processIdentifier()
        if pid==os.getpid():
            continue
        root = ax.AXUIElementCreateApplication(pid)
        window = attr(root,"AXFocusedWindow") or attr(root,"AXMainWindow")
        if not window:
            continue
        queue = deque([window])
        for _ in range(600):
            if not queue:
                break
            node = queue.popleft()
            if attr(node,"AXSubrole")=="AXSecureTextField":
                continue
            if app==front:
                queue.extend((attr(node,"AXChildren") or [])[:150])
            p,s = attr(node,"AXPosition"),attr(node,"AXSize")
            if not p or not s:
                continue
            ok,pos = ax.AXValueGetValue(p,ax.kAXValueCGPointType,None)
            valid,size = ax.AXValueGetValue(s,ax.kAXValueCGSizeType,None)
            if ok and valid:
                yield compact("window" if node==window else attr(node,"AXRole"),
                              attr(node,"AXTitle") or attr(node,"AXDescription"),
                              (pos.x,pos.y,size.width,size.height),pid)


def linux(active):
    import pyatspi as at
    from Xlib import display
    d = display.Display()
    try:
        root = d.screen().root
        prop = lambda obj,name: obj.get_full_property(d.intern_atom(name),0)
        focused = prop(root,"_NET_ACTIVE_WINDOW").value[0]
        ids = [focused] if active else [focused]+[i for i in prop(root,"_NET_CLIENT_LIST").value if i!=focused]
        for wid in ids:
            win = d.create_resource_object("window",int(wid))
            pid = prop(win,"_NET_WM_PID")
            if not pid or pid.value[0]==os.getpid():
                continue
            geo = win.get_geometry()
            pos = root.translate_coords(win,0,0)
            yield compact("window",win.get_wm_name(),(pos.x,pos.y,geo.width,geo.height),wid)
            if wid != focused:
                continue
            for app in at.Registry.getDesktop(0):
                if app.get_process_id()!=pid.value[0]:
                    continue
                queue = deque(w for w in app if w.getState().contains(at.STATE_ACTIVE))
                for _ in range(600):
                    if not queue:
                        break
                    node = queue.popleft()
                    if node.getRole()==at.ROLE_PASSWORD_TEXT:
                        continue
                    queue.extend(node[i] for i in range(min(node.childCount,150)))
                    if node.getState().contains(at.STATE_SHOWING):
                        try:
                            rect = node.queryComponent().getExtents(at.DESKTOP_COORDS)
                            yield compact(node.getRoleName(),node.name,(rect.x,rect.y,rect.width,rect.height),wid)
                        except NotImplementedError:
                            continue
    finally:
        d.close()


def tree(active=True):
    fn = windows if sys.platform=="win32" else darwin if sys.platform=="darwin" else linux
    nodes = []
    for node in fn(active):
        if node:
            nodes.append(node)
        if len(nodes)>=120:
            break
    return nodes


def focus(window):
    ident = int(window)
    if sys.platform=="win32":
        import win32gui as gui
        if gui.IsIconic(ident):
            gui.ShowWindow(ident,9)
        gui.SetForegroundWindow(ident)
    elif sys.platform=="darwin":
        from AppKit import NSRunningApplication, NSApplicationActivateIgnoringOtherApps
        NSRunningApplication.runningApplicationWithProcessIdentifier_(ident).activateWithOptions_(NSApplicationActivateIgnoringOtherApps)
    else:
        from Xlib import X,display
        from Xlib.protocol import event as xevent
        d = display.Display()
        try:
            event = xevent.ClientMessage(window=ident,client_type=d.intern_atom("_NET_ACTIVE_WINDOW"),
                                                 data=(32,[2,X.CurrentTime,0,0,0]))
            d.screen().root.send_event(event,event_mask=X.SubstructureRedirectMask|X.SubstructureNotifyMask)
            d.sync()
        finally:
            d.close()


class Crops:
    def __init__(self):
        self.previous = None

    def encode(self,image,origin,scale):
        from PIL import Image
        if not 0 < scale <= 1:
            raise ValueError("scale")
        w,h = image.size
        ratio = min(scale,768/w,432/h)
        image = image.resize((max(1,int(w*ratio)),max(1,int(h*ratio))),Image.Resampling.LANCZOS)
        stream = io.BytesIO()
        image.convert("RGB").save(stream,format="JPEG",quality=78)
        data = stream.getvalue()
        signature = (origin,w,h,hashlib.sha256(data).digest())
        result = dict(origin=origin,source=[w,h],size=image.size,changed=self.previous!=signature)
        if result["changed"]:
            result["jpeg"] = base64.b64encode(data).decode("ascii")
        self.previous = signature
        return result

    def capture(self,x,y,w,h,scale=1.0):
        import mss
        from PIL import Image
        if min(w,h)<1 or w*h>9000000:
            raise ValueError("crop bounds")
        with mss.mss() as grab:
            if not any(m["left"]<=x and m["top"]<=y and x+w<=m["left"]+m["width"]
                       and y+h<=m["top"]+m["height"] for m in grab.monitors[1:]):
                raise ValueError("outside monitor")
            raw = grab.grab((x,y,x+w,y+h))
            return self.encode(Image.frombytes("RGB",raw.size,raw.rgb),(x,y),scale)



def native_editor(pinned):
    """Return true only for visible, writable, non-password Win32 text controls."""
    import win32gui as gui
    import win32process
    window, field = int(pinned[0]),pinned[1]
    try:
        return (focus_id()==pinned and gui.IsChild(window,field)
                and win32process.GetWindowThreadProcessId(window)[1]==win32process.GetWindowThreadProcessId(field)[1]
                and gui.IsWindowVisible(field) and gui.IsWindowEnabled(field)
                and not gui.GetWindowLong(field,-16) & (0x20|0x800)
                and gui.GetClassName(field).lower() in {"edit","richedit","richedit20w","richeditd2dpt","richedit50w"})
    except (OSError,RuntimeError,gui.error):
        return False


def editor_matches(pinned, expected):
    """Compare locally, reading at most the dictated length from the pinned editor."""
    import ctypes
    import win32gui as gui
    from ctypes import wintypes as w
    field = pinned[1]
    try:
        if not native_editor(pinned):
            return False
        send = ctypes.WinDLL("user32").SendMessageTimeoutW
        result = ctypes.c_size_t()
        def query(message,size=0,buf=None):
            if not send(w.HWND(field),message,size,buf,2,400,ctypes.byref(result)):
                return -1
            return result.value
        if query(14)!=len(expected):  # WM_GETTEXTLENGTH
            return False
        if not expected:
            return True
        buf = ctypes.create_unicode_buffer(len(expected)+1)
        return (query(13,len(buf),buf)==len(expected) and buf.value==expected
                and focus_id()==pinned)  # WM_GETTEXT
    except (OSError,RuntimeError,gui.error):
        return False


def focus_id(*,allow_empty=False):
    """Read focus handles only. A browser may reuse one handle across fields."""
    if sys.platform=="win32":
        import win32gui
        import win32process
        import ctypes
        from ctypes import wintypes as w
        class Info(ctypes.Structure):
            _fields_ = [("size",w.DWORD),("flags",w.DWORD)]+[
                (name,w.HWND) for name in ("active","focus","capture","menu","move","caret")]+[("rect",w.RECT)]
        info = Info()
        info.size = ctypes.sizeof(info)
        if not ctypes.windll.user32.GetGUIThreadInfo(0,ctypes.byref(info)) or not info.active:
            raise RuntimeError("No focused window")
        if win32process.GetWindowThreadProcessId(info.active)[1]==os.getpid():
            raise RuntimeError("Select an external target")
        top = win32gui.GetForegroundWindow()
        if not top or (info.active!=top and not win32gui.IsChild(top,info.active)):
            raise RuntimeError("Active window changed")
        if not info.focus:
            if allow_empty and top==info.active and not (info.flags or info.capture or info.menu or info.move):
                return str(top),None
            raise RuntimeError("No focused control")
        if info.focus!=top and not win32gui.IsChild(top,info.focus):
            raise RuntimeError("Focus outside active window")
        return str(top),info.focus
    if sys.platform=="darwin":
        import ApplicationServices as ax
        root = ax.AXUIElementCreateSystemWide()
        err,field = ax.AXUIElementCopyAttributeValue(root,"AXFocusedUIElement",None)
        if err or not field:
            raise RuntimeError("No focused control")
        return str(ax.AXUIElementGetPid(field,None)[1]),field
    from Xlib import display
    d = display.Display()
    try:
        prop = d.screen().root.get_full_property(d.intern_atom("_NET_ACTIVE_WINDOW"),0)
        return str(prop.value[0]),d.get_input_focus().focus.id
    finally:
        d.close()

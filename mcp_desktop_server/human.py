"""Visible Windows shell navigation. No direct activation or blind Enter."""
import os
import time
import re
from . import perception
from .actuation import Controller, perform
from safety_guard import Interrupted


def stop(job, reason):
    job.stop_reason = reason
    raise Interrupted()


def hit(hwnd, point):
    import win32gui as gui
    child = gui.WindowFromPoint(tuple(point))
    return bool(child and (child == hwnd or gui.IsChild(hwnd, child)))


def search_window():
    import win32gui as gui
    hwnd = gui.GetForegroundWindow()
    if not hwnd:
        return None
    pid = perception.window_owner(hwnd)
    path, _ = perception.process_identity(pid) if pid else ("","")
    root = os.path.join(os.environ["SystemRoot"],"SystemApps","").casefold()
    if path.casefold().startswith(root) and os.path.basename(path).casefold() in {
            "searchhost.exe","searchapp.exe"}:
        return hwnd,pid
    return None


def taskbar():
    import win32gui as gui
    hwnd = gui.FindWindow("Shell_TrayWnd",None)
    if not hwnd:
        return 0,[]
    path,_ = perception.process_identity(perception.window_owner(hwnd))
    if os.path.normcase(path)!=os.path.normcase(os.path.join(os.environ["SystemRoot"],"explorer.exe")):
        return 0,[]
    return hwnd,[n for n in perception.hosted_controls(hwnd) if n and n["role"]=="ButtonControl"]


def ready(job):
    import win32api
    job.check()
    job.guard.check_listeners()
    if any(win32api.GetAsyncKeyState(k)&0x8000 for k in (1,2,16,17,18,91,92)):
        stop(job,"Release mouse buttons and modifier keys before starting")


def result_button(rows,name):
    # SearchHost may expose the category in a separate text descendant.
    # Never infer membership from mere proximity or a name-only match.
    sep = r"(?:\s*[,·:|–—-]\s*|\s+)"
    category = r"(?:App|Desktop app|Trusted Microsoft Store app|System app|Microsoft Store app)"
    label = re.escape(name)
    pattern = re.compile(r"(?:Best match"+sep+r")?(?:"+label+sep+category+
                         "|"+category+sep+label+")",re.I)
    matches = []
    for row in rows:
        if not row or row["role"] not in ("ListItemControl","ButtonControl","DataItemControl",
                                          "GroupControl","CustomControl"):
            continue
        title = re.sub(r"[, ]+Press (?:the )?right(?: arrow)? to (?:switch preview|open options)\.?$",
                       "",row["name"],flags=re.I)
        if pattern.fullmatch(title):
            matches.append(row)
            continue
        if title and title.casefold()!=name.casefold():
            continue
        parts = [p for p in row.get("parts",[]) if p.casefold()!="best match"]
        if title and not any(p.casefold()==name.casefold() for p in parts):
            parts.insert(0,title)
        if len(parts)==2 and pattern.fullmatch(", ".join(parts)):
            matches.append(row)
    if len(matches)>1:
        raise Interrupted("Multiple matching Search results")
    return matches[0] if matches else None


def caption_point(hwnd):
    import win32gui as gui
    if gui.IsIconic(hwnd):
        return None
    x,y,r,b = gui.GetWindowRect(hwnd)
    for offset in (22,14,30):
        for fraction in (.5,.35,.65,.2):
            point = int(x+(r-x)*fraction),y+offset
            if not hit(hwnd,point):
                continue
            packed = (point[0]&65535)|((point[1]&65535)<<16)
            if gui.SendMessageTimeout(hwnd,0x84,0,packed,2,150)[1]==2:  # WM_NCHITTEST / HTCAPTION
                return point
    return None


class Human:
    def __init__(self,desktop,job):
        self.job = job
        self.ui = desktop.ui
        self.speed = desktop.speed
        if desktop.driver is None:
            desktop.driver = Controller()
        self.driver = desktop.driver

    def click(self,point,label,check,validate):
        job = self.job
        ready(job)
        check()
        self.ui.status(label)
        self.ui.avoid(dict(x=point[0]-30,y=point[1]-25,width=60,height=50),[point])
        job.wait(.15)
        if getattr(job,"visual_point",None) is not None:
            self.ui.glide(job,tuple(self.driver.position()),"Shared mouse",self.speed)
            check()
        def verify():
            check()
            validate()
            ready(job)
            check()
            if tuple(self.driver.position())!=point:
                stop(job,"Pointer moved before click")
        try:
            job.check_pointer = lambda _:check()
            perform(self.driver,job,"mouse_click",dict(x=point[0],y=point[1],button="left"),
                    self.speed,verify,lambda p,l:self.ui.pointer(job,p,l))
        finally:
            job.expected = job.check_pointer = None

    def start_search(self,name):
        import win32gui as gui
        job = self.job
        origin = gui.GetForegroundWindow()
        if not origin or origin!=job.launch_origin or search_window():
            stop(job,"Close Windows Search before a new launch")
        def original():
            job.check()
            if gui.GetForegroundWindow()!=origin:
                stop(job,"Focus changed before Search")
        ready(job)
        bar,buttons = taskbar()
        matches = [b for b in buttons if b["name"].casefold()=="search"]
        if len(matches)==1 and hit(bar,(matches[0]["cx"],matches[0]["cy"])):
            button = matches[0]
            point = button["cx"],button["cy"]
            def validate():
                current,rows = taskbar()
                if current!=bar or button not in rows or not hit(bar,point):
                    stop(job,"Taskbar Search moved or is covered")
            self.click(point,"Opening taskbar Search",original,validate)
        else:
            self.ui.status("Opening Windows Search · Win+S")
            ready(job)
            perform(self.driver,job,"keyboard_hotkey",{"keys":["cmd","s"]},self.speed,original)
        deadline = time.monotonic()+4
        while time.monotonic()<deadline:
            job.wait(.08)
            window = search_window()
            if window:
                break
            if gui.GetForegroundWindow() not in (origin,bar,0):
                stop(job,"Unexpected focus while opening Search")
        else:
            stop(job,"Windows Search did not open")
        def check():
            ready(job)
            if search_window()!=window:
                stop(job,"Search lost focus")
        job.wait(.45)
        check()
        focus = perception.focus_id()
        def typing():
            check()
            if perception.focus_id()!=focus:
                stop(job,"Search field changed")
        self.ui.status("Typing app name in Windows Search · "+name)
        perform(self.driver,job,"keyboard_type",{"text":name},self.speed,typing)
        job.wait(.55)
        check()
        return window,check

    def launch(self,name,ident):
        import win32gui as gui
        job = self.job
        if not name or len(name)>96 or any(ord(c)<32 or ord(c)>65535 for c in name):
            stop(job,"Unsupported app display name")
        if gui.GetForegroundWindow()!=job.launch_origin:
            stop(job,"Foreground changed before app launch")
        window,check = self.start_search(name)
        reason = ["No verified app result"]
        def lookup():
            check()
            try:
                rows = perception.hosted_controls(window[0],search=True)
            except RuntimeError:
                check()
                reason[0] = "Search accessibility read failed"
                return None
            reason[0] = ("No accessible Search results" if not rows else
                         "No exact app category match among "+str(len(rows))+" controls")
            check()
            try:
                return result_button(rows,name)
            except Interrupted:
                stop(job,"Multiple matching Search results")
        result = lookup()
        if not result:
            job.wait(.35)
            result = lookup()
        if result:
            point = result["cx"],result["cy"]
            def validate():
                current = lookup()
                if current!=result or not hit(window[0],point):
                    stop(job,"Search result changed")
            self.click(point,"Selecting app · "+name,check,validate)
            return
        from .search_ocr import visible_match
        import subprocess
        self.ui.status("Reading Best match locally · "+name)
        def visual(expected=None):
            check()
            try:
                point = visible_match(window[0],name,check,expected)
            except (OSError,ValueError,subprocess.SubprocessError):
                stop(job,"Search left open · Windows OCR unavailable")
            check()
            if not point or not hit(window[0],point):
                stop(job,"Search left open · "+reason[0]+" · Best match unverified")
            return point
        point = visual()
        def recheck():
            current = visual(point)
            if any(abs(a-b)>2 for a,b in zip(current,point)) or not hit(window[0],point):
                stop(job,"Search result moved before click")
        self.click(point,"Selecting Best match · "+name,check,recheck)

    def focus(self,node):
        import win32gui as gui
        job = self.job
        hwnd = int(node["window"])
        origin = gui.GetForegroundWindow()
        def check():
            job.check()
            if gui.GetForegroundWindow()!=origin or perception.window_owner(hwnd)!=node["pid"]:
                stop(job,"Window changed before switching")
        check()
        if origin==hwnd:
            return
        point = caption_point(hwnd)
        if point:
            def validate():
                if caption_point(hwnd)!=point:
                    stop(job,"Title bar moved or is covered")
        else:
            bar,buttons = taskbar()
            matches = [b for b in buttons if b["name"] and b["name"]==node["name"]]
            if len(matches)!=1 or sum(w["name"]==node["name"] for w in perception.tree(False)
                                      if w["role"]=="window")!=1:
                stop(job,"No unique visible title bar or taskbar button")
            point = matches[0]["cx"],matches[0]["cy"]
            def validate():
                current,rows = taskbar()
                if current!=bar or matches[0] not in rows or not hit(bar,point):
                    stop(job,"Window button changed")
        self.click(point,"Switching window · "+node.get("app",""),check,validate)

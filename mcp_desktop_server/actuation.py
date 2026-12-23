import contextlib
import ctypes
import os
import re
import subprocess
import sys
from safety_guard import Interrupted
from pathlib import Path

SPEED = {"deliberate":.72,"balanced":.36,"fast":.16}


def match_app(entries,query):
    query = query.strip().casefold()
    if not re.fullmatch(r"[\w][\w +&'().-]{0,95}",query):
        return None
    exact,partial = [],[]
    for name,ident,path in entries:
        if not isinstance(ident,str) or not isinstance(name,str):
            continue
        if path:
            if not isinstance(path,str) or not re.fullmatch(r'[A-Za-z]:\\[^:*?"<>|\r\n]+\.exe',path,re.I):
                continue
        elif not re.fullmatch(r"[\w.-]+![\w.-]+",ident):
            continue
        if name.casefold()==query:
            exact.append((name,ident,path))
        elif " "+query+" " in " "+name.casefold()+" ":
            partial.append((name,ident,path))
    choices = exact or partial
    return choices[0] if len(choices)==1 else None


def open_app(query,job,status=None,human=None):
    """Only Windows registrations can supply the activation target."""
    import pythoncom
    import win32gui
    from win32com.client import Dispatch
    origin = win32gui.GetForegroundWindow() if human else None
    pythoncom.CoInitialize()
    try:
        folder = Dispatch("Shell.Application").NameSpace("shell:AppsFolder")
        def describe(item):
            ident = item.ExtendedProperty("System.AppUserModel.ID")
            if not ident or ident!=item.Path:
                return None
            return item.Name,ident,item.ExtendedProperty("System.Link.TargetParsingPath")
        entries = []
        for item in folder.Items():
            job.check()
            try:
                entry = describe(item)
                if entry:
                    entries.append(entry)
            except pythoncom.com_error:
                continue
        match = match_app(entries,query)
        if not match:
            job.stop_reason = "No unique Start menu match"
            raise Interrupted()
        name,ident,path = match
        routine = (job.hands_free and not getattr(job,"external",False) and
                   re.search(r"\b(open|start|launch|run)\b",job.goal,re.I) and
                   not re.search(r"\b(don['’]t|do not|never|avoid)\b",job.goal,re.I) and
                   re.search(r"(?<!\w)"+re.escape(query.strip())+r"(?!\w)",job.goal,re.I) and
                   not re.search(r"uninstall|reset|remove|shutdown|restart|install|setup|update|cleanup|delete|format|settings|security",name,re.I))
        if not routine:
            job.ask("Open this installed application?\n"+name+"\n"+ident)
        job.phase = "Before app launch"
        if status and not human:
            status("Opening directly through Windows · "+name[:96])
        job.guard.check_listeners()
        job.wait(1)
        selected = folder.ParseName(ident)
        if not selected or describe(selected)!=match:
            raise Interrupted()
        job.registration = (ident,path)
        job.launch_origin = origin if human else win32gui.GetForegroundWindow()
        job.check()
        if human:
            human.launch(name,ident)
        else:
            selected.InvokeVerb()
        job.phase = "App launch requested"
        return {"dispatched":True,"verified":False,"registered_name":name,
                "executable":Path(path).stem if path else ""}
    finally:
        pythoncom.CoUninitialize()


def path(start,end,duration):
    x,y = start
    dx,dy = end[0]-x,end[1]-y
    n = max(8,int(duration*80))
    for i in range(1,n+1):
        u = i/n
        t = u*u*(3-2*u)
        yield round(x+t*dx-.24*t*(1-t)*dy),round(y+t*dy+.24*t*(1-t)*dx)


class Controller:
    def __init__(self):
        try:
            from pynput import mouse, keyboard
        except ImportError:
            if sys.platform!="win32":
                raise
            import win32api
            self.native = win32api
        else:
            self.native = None
            self.mouse = mouse.Controller()
            self.buttons = mouse.Button
            self.keyboard = keyboard.Controller()
            self.keys = keyboard.Key

    def position(self):
        return self.native.GetCursorPos() if self.native else self.mouse.position

    def move(self, point):
        if self.native:
            self.native.SetCursorPos(point)
        else:
            self.mouse.position = point

    def button(self,button,down):
        if self.native:
            self.native.mouse_event((2 if button=="left" else 8)*(1 if down else 2),0,0,0)
        else:
            (self.mouse.press if down else self.mouse.release)(getattr(self.buttons,button))

    def scroll(self,steps):
        if self.native:
            self.native.mouse_event(0x0800,0,0,120*steps)
        else:
            self.mouse.scroll(0,steps)

    def key(self,key,down):
        if self.native:
            code = {"ctrl":17,"alt":18,"shift":16,"cmd":91,"enter":13,"tab":9,"esc":27,
                    "space":32,"left":37,"up":38,"right":39,"down":40,"backspace":8,
                    "delete":46,"home":36,"end":35}.get(key)
            self.native.keybd_event(code or ord(key.upper()),0,0 if down else 2,0)
        else:
            (self.keyboard.press if down else self.keyboard.release)(key if len(key)==1 else getattr(self.keys,key))

    def char(self,ch):
        if not self.native:
            self.keyboard.type(ch)
            return
        # Two Unicode KEYBDINPUT records in native INPUT unions.
        import struct
        unit = ch.encode("utf-16-le")
        if len(unit)!=2:
            raise ValueError("Unsupported Unicode scalar")
        width = ctypes.sizeof(ctypes.c_void_p)
        size = 40 if width==8 else 28
        chunk = b"".join((struct.pack("<I",1).ljust(width,b"\0")+b"\0\0"+unit+struct.pack("<I",flags)).ljust(size,b"\0")
                         for flags in (4,6))
        if ctypes.windll.user32.SendInput(2,chunk,size)!=2:
            raise OSError("Input blocked")


def perform(controller, job, name, args, speed, verify, track=None):
    duration = SPEED[speed]

    def move(end,label):
        start = controller.position()
        points = list(path(start,end,duration))
        previous = start
        changes = 0
        for point in points:
            job.check()
            if getattr(job,"check_pointer",None):
                job.check_pointer(point if label=="Drag" else None)
            # Do not let the polling thread compare the last physical position
            # with a new expected coordinate before SetCursorPos has run.
            with job.guard.pointer_lock:
                job.check()
                job.expected = point
                controller.move(point)
            if track:
                actual = controller.position()
                if actual!=previous:
                    changes += 1
                previous = actual
                track(actual,label)
            job.wait(duration/len(points))
        if any(abs(a-b)>2 for a,b in zip(controller.position(),end)):
            raise OSError("Pointer missed target")
        verify()
        if track:
            job.motion_samples = getattr(job,"motion_samples",0)+changes
            job.motion_paths = getattr(job,"motion_paths",0)+1

    if name.startswith("mouse_"):
        move((args["x"],args["y"]),"Move")
        if name=="mouse_scroll":
            if track:
                track(controller.position(),"Scroll")
            job.check()
            controller.scroll(args["steps"])
        if name in {"mouse_click","mouse_drag"}:
            button = args.get("button","left")
            if track:
                track(controller.position(),"Drag" if name=="mouse_drag" else
                      "Right click" if button=="right" else "Click")
            job.check()
            controller.button(button,True)
            try:
                if name=="mouse_click":
                    job.click_count = getattr(job,"click_count",0)+1
                if name=="mouse_drag":
                    move((args["to_x"],args["to_y"]),"Drag")
                else:
                    job.wait(.035)
            finally:
                controller.button(button,False)
    elif name=="keyboard_type":
        for ch in args["text"]:
            verify()
            controller.char(ch)
            job.wait(max(.025,duration/10))
        job.wait(.18)
    elif name=="keyboard_hotkey":
        with contextlib.ExitStack() as releases:
            for key in args["keys"]:
                verify()
                controller.key(key,True)
                releases.callback(controller.key,key,False)
            job.wait(.05)
    else:
        raise ValueError("Unknown action")


def execute(argv,job):
    # A child process inherits no API key. No implicit shell interpolation.
    env = {k:v for k,v in os.environ.items() if k.upper() in {
        "PATH","HOME","SYSTEMROOT","WINDIR","TEMP","TMP","LANG","DISPLAY","XAUTHORITY","USERPROFILE"}}
    job.check()
    child = subprocess.Popen(argv,cwd=Path(__file__).resolve().parents[1],env=env,
                             stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(200):
            if child.poll() is not None:
                return {"exit_code":child.returncode}
            job.wait(.05)
        return {"started":True,"exit_code":None}
    except BaseException:
        if child.poll() is None:
            child.terminate()
        raise

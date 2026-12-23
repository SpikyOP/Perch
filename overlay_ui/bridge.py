import queue
import threading
import sys

LIVE_NOTICE = ("Run / Enter shares your request, window titles and controls with OpenRouter and its providers "
               "for up to 12 turns. Start Live also shares continuous mic audio for up to 2 min. Usage may be billed. "
               "Routine actions run automatically unless Guide is on. Nearby voices can direct Live. "
               "Sensitive steps and images stop unless you choose Review text before Run."
               + (" Human Mode uses your mouse and Windows Search, which may send app names online. Search OCR reads pixels locally."
                  if sys.platform=="win32" else ""))


def placement(panel,areas,target,points):
    """All rectangles are desktop left, top, right, bottom, including negative origins."""
    x,y,r,b = panel
    w,h = r-x,b-y
    l,t,right,bottom = target
    if not points:
        points = [((l+right)//2,(t+bottom)//2)]
    xs,ys = zip(*points)
    protected = min(xs)-32,min(ys)-32,max(xs)+32,max(ys)+32
    def score(pos):
        a,c = pos
        def overlap(rect):
            u,v,s,d = rect
            return max(0,min(a+w,s)-max(a,u))*max(0,min(c+h,d)-max(c,v))
        return overlap(protected),overlap(target),(a-x)**2+(c-y)**2
    candidates = []
    for left,top,end,base in areas:
        if end-left<w or base-top<h:
            continue
        for a in (x,left+8,end-w-8,l-w-12,right+12):
            for c in (y,top+8,base-h-8,t-h-12,bottom+12):
                candidates.append((min(max(left,a),end-w),min(max(top,c),base-h)))
    return min(candidates,key=score,default=(x,y))


def pointer_layout(point,bounds):
    """Anchor the ring at the system hotspot and flip the badge at display edges."""
    x,y = point
    left,top,right,bottom = bounds
    flip = x+202>right and x-left>202
    above = y+65>bottom and y-top>65
    cx,cy = (200 if flip else 20),(60 if above else 20)
    return x-cx,y-cy,cx,cy,4 if flip else 46,4 if above else 30


class Bridge:
    def __init__(self):
        self.queue = queue.SimpleQueue()
        self.pending = None
        self.avoidance = None
        self.last_seconds = 0
        self.live_wait = 0

    def avoid(self,window,points=()):
        x,y = window["x"],window["y"]
        self.post(self.reposition,(x,y,x+window["width"],y+window["height"]),points)

    def reposition(self,target=None,points=()):
        if target:
            self.avoidance = target,points
        if not self.avoidance or self.pending:
            return
        target,points = self.avoidance
        if sys.platform=="win32":
            import win32gui as gui
            import win32api as api
            if hasattr(self,"root"):
                self.root.update_idletasks()
                hwnd = gui.GetParent(self.root.winfo_id())
            else:
                hwnd = int(self.winId())
            if not gui.IsWindowVisible(hwnd) or gui.IsIconic(hwnd):
                return
            rect = gui.GetWindowRect(hwnd)
            areas = [api.GetMonitorInfo(m)["Work"] for m,_,_ in api.EnumDisplayMonitors()]
            x,y = placement(rect,areas,target,points)
            if (x,y)!=rect[:2]:
                gui.SetWindowPos(hwnd,0,x,y,0,0,0x15)  # preserve size, z order and focus
        else:
            from PySide6.QtWidgets import QApplication
            def bounds(rect):
                return rect.x(),rect.y(),rect.x()+rect.width(),rect.y()+rect.height()
            areas = [bounds(s.availableGeometry()) for s in QApplication.screens()]
            self.move(*placement(bounds(self.frameGeometry()),areas,target,points))

    def finish_task(self,job):
        if getattr(self,"pointer_owner",job) is not job:
            return
        self.avoidance = None
        self.end_pointer(True)
        if (getattr(job,"motion_paths",0) and self.control.guard.job is job
                and getattr(job,"human_mode",False)):
            summary = (f"Pointer · {job.motion_paths} paths · {job.motion_samples} position changes"
                       f" · {getattr(job,'click_count',0)} clicks")
            label = self.message
            if hasattr(self,"root"):
                label.config(text=label.cget("text")+"\n"+summary)
            else:
                label.setText(label.text()+"\n"+summary)
                self.adjustSize()

    def aim(self,job,window,label):
        if job.guide:
            return
        last = getattr(job,"visual_point",None)
        if label=="Planning" and last is not None:
            point = last
        elif window:
            point = (window["x"]+min(32,window["width"]//2),window["y"]+min(48,window["height"]//2))
        elif sys.platform=="win32":
            import win32api
            point = win32api.GetCursorPos()
        else:
            return
        if label in {"Focus","Type","Shortcut"}:
            self.glide(job,point,label,self.control.desktop.speed)
        else:
            self.pointer(job,point,label)

    def glide(self,job,point,label,speed):
        """Animate only the overlay from a desktop worker, leaving OS input alone."""
        from math import dist
        from mcp_desktop_server.actuation import SPEED,path
        job.check()
        start = getattr(job,"visual_point",None)
        if start is None and sys.platform=="win32":
            import win32api
            start = win32api.GetCursorPos()
        if start is None or start==point:
            self.pointer(job,point,label)
            return
        duration = SPEED[speed]*min(1.6,.48+dist(start,point)/850)
        frames = list(path(start,point,duration))
        self.pointer(job,start,label)
        for frame in frames:
            job.wait(duration/len(frames))
            self.pointer(job,frame,label)

    def post(self,func,*args):
        self.queue.put((func,args))

    def drain(self):
        seconds = self.control.budget_seconds()
        live_wait = self.control.live_seconds()
        if (seconds,live_wait)!=(self.last_seconds,self.live_wait):
            self.last_seconds = seconds
            self.live_wait = live_wait
            self.show_budget(seconds)
        for _ in range(60):
            try:
                fn,args = self.queue.get_nowait()
            except queue.Empty:
                return
            fn(*args)

    def wait_message(self):
        if self.last_seconds:
            return f"Budget reserved · {self.last_seconds} s left · no automatic retry"
        if self.live_wait:
            return f"Live only · {self.live_wait} s left · no automatic retry"
        return "Wait complete · start a new request when ready"

    def status(self,text,model=None):
        self.post(self.display,text,model)

    def mute(self):
        self.post(self.control.mute)

    def overlay(self,elements,cursor_pos,status_text,mode):
        self.post(self.draw,elements,cursor_pos,status_text[:80],mode)

    def clear_target(self,job):
        """Dismiss the target annotation on the UI thread before hit testing."""
        ready = threading.Event()
        def clear():
            if self.glass is not None:
                if hasattr(self,"root"):
                    self.glass.withdraw()
                else:
                    self.glass.hide()
            ready.set()
        self.post(clear)
        while not ready.wait(.025):
            job.check()
        job.check()

    def pointer(self,job,point,label):
        # Only the UI thread may touch the transparent pointer window.
        if point is not None:
            job.visual_point = tuple(point)
            if not job.cancel.is_set():
                self.pointer_owner = job
        def render():
            if getattr(self,"pointer_owner",job) is not job:
                return
            if point is None or job.cancel.is_set():
                self.end_pointer(job.cancel.is_set())
            else:
                self.move_pointer(point,"Perch  ·  "+label)
        self.post(render)

    def confirm(self,text,job):
        event = threading.Event()
        result = []
        def finish(accepted):
            if self.pending is not finish:
                return
            self.pending = None
            self.hide_review()
            result.append(accepted and not job.cancel.is_set())
            event.set()
        def ask():
            if getattr(job,"live_session",False):
                if job.cancel.is_set() or self.pending or not self.control.live:
                    event.set()
                    return
                self.pending = finish
                self.show_review(text,finish)
                return
            try:
                if not job.cancel.is_set():
                    result.append(self.question(text))
            finally:
                event.set()
        self.post(ask)
        try:
            while not event.wait(.05):
                job.check()
        finally:
            if getattr(job,"live_session",False):
                self.post(finish,False)
        return bool(result and result[0])

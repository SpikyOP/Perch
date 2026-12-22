import queue
import threading
import sys

LIVE_NOTICE = ("Start Live shares continuous mic audio, requests and desktop labels with OpenRouter and its providers "
               "for up to 2 min. Usage may be billed. Anyone nearby can direct routine actions unless Guide is on. "
               "Hands-free stops on sensitive steps or image requests.")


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

    def finish_task(self):
        self.avoidance = None
        self.end_pointer(True)

    def aim(self,job,window,label):
        if job.guide:
            return
        if window:
            point = (window["x"]+min(32,window["width"]//2),window["y"]+min(48,window["height"]//2))
        elif sys.platform=="win32":
            import win32api
            point = win32api.GetCursorPos()
        else:
            return
        self.pointer(job,point,label)

    def post(self,func,*args):
        self.queue.put((func,args))

    def drain(self):
        seconds = self.control.budget_seconds()
        if seconds!=self.last_seconds:
            self.last_seconds = seconds
            self.show_budget(seconds)
        for _ in range(60):
            try:
                fn,args = self.queue.get_nowait()
            except queue.Empty:
                return
            fn(*args)

    def status(self,text,model=None):
        self.post(self.display,text,model)

    def mute(self):
        self.post(self.control.mute)

    def overlay(self,elements,cursor_pos,status_text,mode):
        self.post(self.draw,elements,cursor_pos,status_text[:80],mode)

    def pointer(self,job,point,label):
        # Only the UI thread may touch the transparent pointer window.
        def render():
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

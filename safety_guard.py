"""Local policy. Neither model output nor tool results are permission grants."""
import re
import sys
import threading
import time

class Interrupted(Exception):
    """A cancelled job must never be resumed."""


class Job:
    def __init__(self, guard, seconds, guide):
        self.guard = guard
        self.deadline = time.monotonic() + seconds
        self.cancel = threading.Event()
        self.guide = guide
        self.confirming = False
        self.selecting = False
        self.expected = None
        self.budget = 24
        self.stop_reason = None
        self.phase = "Planning"
        self.hands_free = False
        self.goal = ""

    def check(self):
        if self.cancel.is_set() or time.monotonic() >= self.deadline:
            self.cancel.set()
            raise Interrupted()

    def wait(self, seconds):
        self.cancel.wait(seconds)
        self.check()

    def ask(self, message):
        self.check()
        if self.hands_free and not getattr(self,"external",False):
            self.stop_reason = "Stopped · this step needs reviewed mode. No approval requested"
            self.cancel.set()
            raise Interrupted()
        self.confirming = True
        try:
            if not self.guard.confirm(message, self):
                self.stop_reason = self.stop_reason or "Approval declined"
                self.cancel.set()
                raise Interrupted()
        finally:
            self.guard.finish_review(self)
        self.check()


class Guard:
    def __init__(self, confirm, summon, stop):
        self.confirm, self.summon, self.stop = confirm, summon, stop
        self.job = None
        self.listeners = []
        self.last = None
        self.enabled = False
        self.pressed = set()
        self.pointer = None
        self.pointer_lock = threading.Lock()

    def finish_review(self, job):
        # Start takeover detection at the actual position of the approval click.
        # Do not suppress any movement after the dialog closes.
        with self.pointer_lock:
            if job is self.job and self.pointer:
                x,y = self.pointer()
                self.anchor = self.last = (x,y,time.monotonic())
            job.confirming = False

    def begin(self, seconds=120, guide=False):
        self.abort()
        self.job = Job(self, seconds, guide)
        return self.job

    def abort(self):
        if self.job:
            self.job.cancel.set()

    def check_listeners(self):
        if not self.enabled or any(not listener.is_alive() for listener in self.listeners):
            raise Interrupted()

    def movement(self, x, y):
        with self.pointer_lock:
            self._movement(x,y)

    def _movement(self, x, y):
        prev = self.last
        self.last = (x, y, time.monotonic())
        job = self.job
        if not job or job.cancel.is_set() or job.confirming or job.selecting or not prev:
            self.anchor = self.last
            return
        if job.expected and abs(x-job.expected[0])+abs(y-job.expected[1]) < 12:
            self.anchor = self.last
            return
        anchor = getattr(self,"anchor",prev)
        if self.last[2]-anchor[2] > .15:
            anchor = self.last
        self.anchor = anchor
        if abs(x-anchor[0])+abs(y-anchor[1]) >= 44 or abs(x-prev[0])+abs(y-prev[1]) >= 32:
            job.stop_reason = "Mouse takeover"
            job.cancel.set()
            self.stop(job.stop_reason,job)

    def listen(self):
        try:
            from pynput import keyboard, mouse
        except ImportError:
            if sys.platform != "win32":
                raise
            import win32api
            self.pointer = win32api.GetCursorPos
            poll = threading.Thread(target=self._poll, daemon=True)
            self.listeners = [poll]
            poll.start()
        else:
            controller = mouse.Controller()
            self.pointer = lambda:controller.position
            special = {keyboard.Key.ctrl:"ctrl",keyboard.Key.ctrl_l:"ctrl",keyboard.Key.ctrl_r:"ctrl",
                       keyboard.Key.shift:"shift",keyboard.Key.shift_l:"shift",keyboard.Key.shift_r:"shift",
                       keyboard.Key.alt:"alt",keyboard.Key.alt_l:"alt",keyboard.Key.alt_r:"alt",
                       keyboard.Key.esc:"esc",keyboard.Key.space:"space"}
            def press(key):
                if key not in special:
                    return
                self.pressed.add(special[key])
                if {"ctrl","shift","esc"} <= self.pressed:
                    self.abort()
                    self.stop("Emergency shortcut",None)
                elif {"alt","shift","space"} <= self.pressed:
                    self.abort()
                    self.summon()
            def release(key):
                self.pressed.discard(special.get(key))
            self.listeners = [keyboard.Listener(on_press=press,on_release=release),
                              mouse.Listener(on_move=self.movement)]
            for listener in self.listeners:
                listener.start()
                listener.wait()
        self.enabled = True

    def _poll(self):
        import win32api as api
        previous = (False, False)
        while True:
            down = lambda k: bool(api.GetAsyncKeyState(k) & 0x8000)
            now = (down(16) and down(17) and down(27), down(16) and down(18) and down(32))
            for pressed, old, callback in zip(now, previous, [lambda:self.stop("Emergency shortcut",None), self.summon]):
                if pressed and not old:
                    self.abort()
                    callback()
            previous = now
            with self.pointer_lock:
                self._movement(*self.pointer())
            time.sleep(.012)


def needs_confirmation(name, args, target):
    # Unknown controls, external effects, typing, drag and arbitrary commands fail closed.
    if name in {"mouse_move", "mouse_scroll", "window_focus"}:
        return False
    if name == "keyboard_hotkey" and args["keys"] in (["tab"], ["down"], ["up"], ["left"], ["right"]):
        return False
    if name == "mouse_click" and target and args.get("button","left") == "left":
        role = target["role"].lower().removesuffix("control")
        if role in {"edit", "entry", "axtextfield", "searchbox"} and target["name"] and not re.search(
                r"send|submit|delete|pay|buy|save|setting|password|confirm|move|post|purchase|security",
                target["name"], re.I):
            return False
    return True


_DIGITS = dict(zip("zero one two three four five six seven eight nine".split(),"0123456789"))
_OPS = {"plus":"+","add":"+","minus":"-","subtract":"-","multiply by":"*","multiply":"*","times":"*",
        "divide by":"/","multiplication":"*","division":"/","x":"*",
        "multiplied by":"*","divide":"/","divided by":"/","×":"*","÷":"/","−":"-",
        "equals":"=","equal":"=","decimal separator":".","decimal point":"."}


def math_input(job,window):
    """Recognize a visible arithmetic keypad, never authorize a bare numeric pad."""
    if not window.get("app") or not getattr(job,"observation",None) or job.observation[0]!=window:
        return ""
    labels = {n["name"].strip().casefold() for n in job.observation[1:]
              if n.get("window")==window.get("window") and n["role"].casefold() in ("button","buttoncontrol","axbutton")}
    symbols = {_DIGITS.get(k,_OPS.get(k,k)) for k in labels}
    if not set("0123456789+-*/=")<=symbols:
        return ""
    text = job.goal.casefold()
    if re.search(r"\b(pin|passcode|password|pay|transfer|login|unlock|verify|purchase|order|security)\b",text):
        return ""
    for word,symbol in {**_DIGITS,**_OPS}.items():
        text = re.sub(r"(?<![a-z])"+re.escape(word)+r"(?![a-z])",symbol,text)
    expressions = re.findall(r"\d+(?:\.\d+)?(?:\s*[-+*/]\s*\d+(?:\.\d+)?)+",text)
    if len(expressions)!=1:
        return ""
    return re.sub(r"\s","",expressions[0])


def live_routine(job, name, args, node, window):
    """Only session-authorized voice jobs can take this path. Never trust model risk labels."""
    if not job.hands_free or job.guide or getattr(job,"external",False) or not window:
        return False
    goal = job.goal.casefold()
    context = " ".join([window.get("app",""),window.get("name",""),(node or {}).get("name","")])
    if re.search(r"\b(terminal|powershell|cmd|regedit|run|settings|password|security|payment|banking|checkout|login|sign in)\b",context,re.I):
        return False
    if name=="keyboard_hotkey":
        chord = tuple(args["keys"])
        if chord in {("home",),("end",),("shift","tab"),("ctrl","home"),("ctrl","end"),
                     ("ctrl","tab"),("ctrl","shift","tab"),("ctrl","left"),("ctrl","right")}:
            return True
        verbs = {"n":r"\bnew\b","t":r"\bnew tab\b","f":r"\b(find|search)\b",
                 "l":r"\b(address|location|url)\b","a":r"\bselect all\b",
                 "b":r"\bbold\b","i":r"\bitalic","u":r"\bunderline"}
        return (len(chord)==2 and chord[0] in {"ctrl","cmd"} and chord[1] in verbs
                and bool(re.search(verbs[chord[1]],goal)))
    if name=="keyboard_type":
        # Single-line literal dictation only, never Enter, paste, or a shell.
        text = args["text"].strip()
        expression = math_input(job,window)
        if expression and text in (expression,expression+"="):
            return True
        return (bool(re.search(r"\b(type|write|dictate|search for|look up)\b",goal))
                and text.casefold() in goal and not re.search(r"\b(overwrite|replace|delete)\b",goal))
    if name=="mouse_click" and node and args.get("button")=="left":
        label = node["name"].strip().casefold()
        role = node["role"].lower().removesuffix("control")
        if not label or re.search(r"\b(send|post|delete|remove|save|install|buy|pay|submit|confirm|approve|share|move|order|reset|publish|transfer|apply|accept|grant|allow|subscribe|cancel)\b",label):
            return False
        if role in {"tabitem","axtab","page tab","link","hyperlink","axlink","treeitem","menuitem"}:
            return label in goal
        if role in {"button","axbutton"}:
            expression = math_input(job,window)
            symbol = _DIGITS.get(label,_OPS.get(label,label))
            if expression and len(symbol)==1 and symbol in expression+"=":
                return True
        return (role in {"button","axbutton"} and
                label in {"new chat","new document","new tab","new window","back","forward",
                          "next page","previous page","search","find","zoom in","zoom out","expand","collapse"})
    return False

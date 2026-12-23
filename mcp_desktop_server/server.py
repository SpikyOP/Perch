"""Shared MCP tool registry and local JSON-RPC dispatch."""
import json
import threading
import sys
from . import perception
from .actuation import Controller, perform, execute, open_app
from safety_guard import Interrupted, needs_confirmation, live_routine

INT = {"type":"integer","minimum":-65536,"maximum":65536}
STR = {"type":"string","minLength":1,"maxLength":512}
XY = {"x":INT,"y":INT}
KEYS = list("abcdefghijklmnopqrstuvwxyz0123456789")+(
    "ctrl alt shift cmd space tab enter esc left right up down backspace delete home end".split())


def tool(name,description,**properties):
    return {"name":name,"description":description,"inputSchema":{
        "type":"object","properties":properties,"required":list(properties),"additionalProperties":False}}


TOOLS = [
    tool("os_get_accessibility_tree","Read accessible controls in global screen pixels. False includes other window titles.",
         active_window_only={"type":"boolean"}),
    tool("screen_capture_region","Unlabelled area only. Coordinates always use original global pixels.",
         **XY,w=INT,h=INT,scale={"type":"number","minimum":.05,"maximum":1}),
    tool("mouse_move","Move to global pixels.",**XY),
    tool("mouse_click","Click once at a control's global cx,cy. Prefer named buttons. Perch automatically uses direct activation when supported.",**XY,button={"type":"string","enum":["left","right"]}),
    tool("mouse_drag","Drag from x,y to to_x,to_y.",**XY,to_x=INT,to_y=INT),
    tool("mouse_scroll","Scroll at x,y. Positive is up.",**XY,steps={"type":"integer","minimum":-10,"maximum":10}),
    tool("keyboard_type","Type single-line text into the focused control. For literal expressions use ASCII operators such as * and /, never include Enter.",text=STR),
    tool("keyboard_hotkey","Press and release an ordered key chord.",
         keys={"type":"array","items":{"type":"string","enum":KEYS},"minItems":1,"maxItems":4}),
    tool("window_focus","Focus a window ID returned in the observation.",window=STR),
    tool("open_app","Windows only. Launch a user-requested installed app by its Start menu display name alone. No commands, files, paths or arguments.",app_name=STR),
    tool("shell_exec","Launch a reviewed program with argv. No implicit shell. Exit code only.",
         argv={"type":"array","items":STR,"minItems":1,"maxItems":24}),
    tool("ui_draw_overlay","Highlight global rectangles and point at a target.",
         elements={"type":"array","maxItems":8,"items":{"type":"object","properties":dict(**XY,width=INT,height=INT),
                  "required":["x","y","width","height"],"additionalProperties":False}},
         cursor_pos={"type":"array","items":INT,"minItems":2,"maxItems":2},status_text=STR,
         mode={"type":"string","enum":["guide","action","warning"]}),
    tool("request_user_confirmation","Ask a question. A yes never preauthorizes subsequent tools.",action_summary=STR),
    tool("session_pause_mic","Stop streaming and polling on task completion."),
]
SCHEMAS = {t["name"]:t["inputSchema"] for t in TOOLS}
READ = {"os_get_accessibility_tree","screen_capture_region","ui_draw_overlay",
        "request_user_confirmation","session_pause_mic"}


def validate(value,schema):
    kind = schema["type"]
    if kind=="object":
        if not isinstance(value,dict) or set(value)!=set(schema["properties"]):
            raise ValueError("Wrong fields")
        for key,sub in schema["properties"].items():
            validate(value[key],sub)
    elif kind=="array":
        if not isinstance(value,list) or not schema.get("minItems",0)<=len(value)<=schema["maxItems"]:
            raise ValueError("Array size")
        for item in value:
            validate(item,schema["items"])
    elif kind=="string":
        if (not isinstance(value,str) or not value.isprintable() or not value.strip()
                or len(value)>schema.get("maxLength",512) or value not in schema.get("enum",[value])):
            raise ValueError("Invalid string")
    elif kind=="boolean":
        if type(value)!=bool:
            raise ValueError("Expected bool")
    elif type(value) not in ((int,) if kind=="integer" else (int,float)) or not schema["minimum"]<=value<=schema["maximum"]:
        raise ValueError("Invalid number")


def target(nodes,x,y):
    options = [n for n in nodes if n["x"]<=x<n["x"]+n["width"] and n["y"]<=y<n["y"]+n["height"]]
    return min(options,key=lambda n:n["width"]*n["height"],default=None)


class Desktop:
    def __init__(self,ui,guard):
        self.ui,self.guard = ui,guard
        self.driver = None
        self.lock = threading.Lock()
        self.speed = "balanced"
        self.human_mode = sys.platform=="win32"

    def call(self,job,name,**args):
        # In-process MCP client uses the same tools/call handler as the stdio bridge.
        request = dict(jsonrpc="2.0",id=1,method="tools/call",params=dict(name=name,arguments=args))
        result = self.rpc(job,request)["result"]
        return json.loads(result["content"][0]["text"])

    def rpc(self,job,request):
        method = request["method"]
        if method=="tools/list":
            result = {"tools":TOOLS}
        elif method=="tools/call":
            params = request["params"]
            name,args = params["name"],params.get("arguments",{})
            validate(args,SCHEMAS[name])
            job.check()
            with self.lock:
                job.check()
                data = self.run(job,name,args)
            result = {"content":[{"type":"text","text":json.dumps(data,ensure_ascii=False)}]}
        else:
            raise ValueError("Unknown MCP method")
        return dict(jsonrpc="2.0",id=request["id"],result=result)

    def restore(self,job,nodes):
        # Only restore a previously observed external window if our HUD took focus.
        job.phase = "Checking target after review"
        job.check()
        if nodes and not perception.tree():
            job.phase = "Restoring original window"
            if nodes[0] not in perception.tree(False):
                raise Interrupted()
            if nodes[0].get("win32") and not perception.own_foreground():
                job.stop_reason = "Focus left Perch during approval"
                raise Interrupted()
            if getattr(job,"human_mode",False):
                from .human import Human
                Human(self,job).focus(nodes[0])
            else:
                perception.focus(nodes[0]["window"])
            job.wait(.22)
        job.phase = "Checking window and controls after review"
        if perception.tree()!=nodes:
            job.stop_reason = "Target changed"
            raise Interrupted()

    def run(self,job,name,a):
        if not hasattr(job,"human_mode"):
            job.human_mode = self.human_mode
        if name=="os_get_accessibility_tree":
            return perception.tree(a["active_window_only"])
        if name=="screen_capture_region":
            if not hasattr(job,"crops"):
                job.crops = perception.Crops()
            x,y,w,h = a["x"],a["y"],a["w"],a["h"]
            nodes = perception.tree()
            if not nodes or not all(target(nodes[:1],u,v) for u,v in [(x,y),(x+w-1,y+h-1)]):
                raise Interrupted()
            if any(n["name"] and x<=n["cx"]<x+w and y<=n["cy"]<y+h for n in nodes[1:]):
                raise ValueError("Use labelled controls")
            self.ui.post(self.ui.end_pointer,True)
            job.ask(f"Share the visible pixels at ({x}, {y}), {w} × {h} with OpenRouter and the vision provider once? Covering windows may be included.")
            self.restore(job,nodes)
            def check_crop():
                job.check()
                if nodes[0].get("win32") and not all(
                        perception.still_foreground(nodes[0],(u,v))
                        for u in (x,x+w//2,x+w-1) for v in (y,y+h//2,y+h-1)):
                    job.stop_reason = "Region covered or focus changed. No image sent."
                    raise Interrupted()
            check_crop()
            result = job.crops.capture(**a)
            check_crop()
            return result
        if name=="session_pause_mic":
            self.ui.mute()
            return True
        if name=="request_user_confirmation":
            job.ask("Model asks\n"+a["action_summary"])
            return True
        if name=="ui_draw_overlay":
            self.ui.overlay(**a)
            return True
        self.guard.check_listeners()
        if job.guide:
            raise Interrupted()
        if job.human_mode and name=="shell_exec":
            job.stop_reason = "Human Mode requires visible desktop actions"
            raise Interrupted()
        job.budget -= 1
        if job.budget<0:
            raise Interrupted()
        if name=="open_app":
            if sys.platform!="win32":
                raise Interrupted()
            destination = getattr(job,"destination",None)
            if destination:
                current = perception.tree()
                if (not current or current!=job.observation
                        or any(current[0].get(k)!=destination[k] for k in ("window","pid","app"))
                        or a["app_name"].casefold() not in job.goal.casefold()):
                    job.stop_reason = "Cannot verify app switch"
                    raise Interrupted()
            self.ui.status("Finding Start menu registration · "+a["app_name"][:96])
            if job.human_mode:
                from .human import Human
                return open_app(a["app_name"],job,self.ui.status,Human(self,job))
            return open_app(a["app_name"],job,self.ui.status)
        nodes = perception.tree()
        if getattr(job,"observation",nodes)!=nodes:
            raise Interrupted()
        if name=="window_focus":
            listed = perception.tree(False)
            node = next((n for n in listed if n["role"]=="window" and n["window"]==a["window"]),None)
            if not node:
                raise Interrupted()
        elif name.startswith("mouse"):
            node = target(nodes,a["x"],a["y"])
            if not node or not target(nodes[:1],a["x"],a["y"]):
                raise Interrupted()
            if name=="mouse_drag" and not target(nodes[:1],a["to_x"],a["to_y"]):
                raise Interrupted()
        else:
            node = nodes[0] if nodes else None
        if not node and name!="shell_exec":
            raise Interrupted()
        destination = getattr(job,"destination",None)
        if destination:
            current = node if name=="window_focus" else (nodes[0] if nodes else None)
            if (name=="shell_exec" or not current or
                    any(current.get(k)!=destination[k] for k in ("window","pid","app"))):
                raise Interrupted()
        keyboard = name.startswith("keyboard_")
        if name=="keyboard_type" and any(ord(ch)>65535 for ch in a["text"]):
            raise ValueError("Unsupported Unicode scalar")
        pinned = perception.focus_id() if keyboard else None
        if keyboard and pinned[0]!=nodes[0]["window"]:
            raise Interrupted()
        if name=="keyboard_type" and getattr(job,"blank_editor",False) and not perception.native_editor(pinned):
            return {"dispatched":False,"needs_editor":True}
        risk = getattr(job,"external",False) or (name=="keyboard_type" and getattr(job,"review_field",False)) or (needs_confirmation(name,a,node) and
                not live_routine(job,name,a,node,nodes[0] if nodes else None))
        box = [node] if node else []
        pos = [a.get("x",node["cx"] if node else 100),a.get("y",node["cy"] if node else 100)]
        def avoid_target():
            if nodes and name!="shell_exec":
                points = [pos]
                if name=="mouse_drag":
                    points.append((a["to_x"],a["to_y"]))
                self.ui.avoid(node if name=="window_focus" else nodes[0],points)
        avoid_target()
        if name=="window_focus" and not job.human_mode:
            self.ui.aim(job,node,"Focus")
        elif keyboard:
            self.ui.aim(job,node,"Type" if name=="keyboard_type" else "Shortcut")
        direct_button = (not job.human_mode and name=="mouse_click" and a["button"]=="left" and nodes[0].get("win32")
                         and node["role"].casefold() in {"button","buttoncontrol"} and node["name"])
        if direct_button:
            self.ui.glide(job,tuple(pos),"Aim",self.speed)
        self.ui.overlay(box,pos,name.replace("_"," "),"warning" if risk else "action")
        if risk:
            job.phase = "Waiting for approval"
            warning = ("Run this program with your user permissions? It can read files, change settings or send data. "
                       "Check every argument. This is not sandboxed." if name=="shell_exec" else
                       "Check this action and its effects before continuing. Keep the pointer still after approval.")
            if destination:
                warning += "\nTarget app: "+destination["app"]+" · PID "+str(destination["pid"])
            job.ask(warning+"\n"+
                    (node["name"] if node else "Project directory")+"\n"+name+"\n"+json.dumps(a,ensure_ascii=False))
            if name not in {"window_focus","shell_exec"}:
                self.restore(job,nodes)
            avoid_target()
        job.phase = "Before "+name.replace("_"," ")+" dispatch"
        if job.hands_free and not risk and name not in {"mouse_move","mouse_scroll","window_focus"}:
            self.ui.status("Hands-free · "+name.replace("_"," ")+" in 1 s · move mouse to stop")
            job.wait(1)
        else:
            job.wait(.3)
        if job.human_mode and name.startswith("mouse"):
            self.ui.clear_target(job)
        def check_pointer(point):
            if not perception.still_foreground(nodes[0],point):
                job.stop_reason = ("Pointer target covered or moved" if point is not None and
                                   perception.still_foreground(nodes[0]) else "Foreground window or owner changed")
                raise Interrupted()
        def verify():
            job.check()
            if (keyboard or name.startswith("mouse")) and nodes[0].get("win32"):
                check_pointer((job.expected or pos) if name.startswith("mouse") else None)
                if getattr(job,"registration",None) and not perception.registered_owner(nodes[0]["pid"],job.registration):
                    job.stop_reason = "App identity changed"
                    raise Interrupted()
            if keyboard:
                if perception.focus_id()!=pinned:
                    job.stop_reason = "Keyboard focus changed"
                    raise Interrupted()
            elif name not in {"shell_exec","window_focus"}:
                current = perception.tree()
                if not current or current[0]["window"]!=nodes[0]["window"]:
                    raise Interrupted()
                if name.startswith("mouse") and name!="mouse_drag" and target(current,*pos)!=node:
                    raise Interrupted()
                if name.startswith("mouse") and nodes[0].get("win32"):
                    check_pointer(job.expected or pos)
                    if job.expected and self.driver and tuple(self.driver.position())!=tuple(job.expected):
                        job.stop_reason = "Pointer moved during target verification"
                        raise Interrupted()
            job.check()
        verify()
        dictation = name=="keyboard_type" and getattr(job,"blank_editor",False)
        if dictation and not perception.editor_matches(pinned,""):
            job.stop_reason = "Focus a blank editable field. Nothing typed"
            raise Interrupted()
        if name=="shell_exec":
            return execute(a["argv"],job)
        if name=="window_focus":
            if node not in perception.tree(False):
                raise Interrupted()
            if job.human_mode:
                from .human import Human
                Human(self,job).focus(node)
            else:
                perception.focus(a["window"])
            job.wait(.25)
            current = perception.tree()
            if not current or any(current[0].get(k)!=node.get(k) for k in ("window","pid","app")):
                raise Interrupted()
            self.ui.avoid(current[0])
        else:
            if direct_button:
                job.phase = "Checking accessible button"
                def before_invoke(point):
                    check_pointer(point)
                    if getattr(job,"registration",None) and not perception.registered_owner(nodes[0]["pid"],job.registration):
                        raise Interrupted()
                    self.guard.check_listeners()
                    self.ui.pointer(job,tuple(point),"Activate")
                    job.phase = "Button activation · check result"
                if perception.hosted_controls(nodes[0]["window"],(job,node,pos,before_invoke)):
                    job.phase = "Button activated · result unverified"
                    return {"dispatched":True,"verified":False,"method":"accessibility"}
                # The control does not offer Invoke. Verify the physical target again.
                verify()
                self.ui.status("Using shared mouse · move to interrupt")
            if self.driver is None:
                self.driver = Controller()
            try:
                job.phase = "During "+name.replace("_"," ")+" dispatch · check result"
                track = None
                if name.startswith("mouse_"):
                    if getattr(job,"visual_point",None) is not None:
                        self.ui.glide(job,tuple(self.driver.position()),"Shared mouse",self.speed)
                        verify()
                    if nodes[0].get("win32"):
                        job.check_pointer = check_pointer
                    track = lambda point,label:self.ui.pointer(job,point,label)
                perform(self.driver,job,name,a,self.speed,verify,track)
            finally:
                job.expected = None
                job.check_pointer = None
                if name.startswith("mouse_") and getattr(job,"external",False):
                    self.ui.pointer(job,None,None)
        job.phase = name.replace("_"," ")+" dispatched · result unverified"
        if dictation:
            return {"dispatched":True,"verified":perception.editor_matches(pinned,a["text"])}
        return {"dispatched":True,"verified":False}

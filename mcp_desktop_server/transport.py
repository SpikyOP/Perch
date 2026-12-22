"""Newline-delimited stdio and loopback legacy SSE. No inbound browser origins."""
import json
import queue
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from .server import TOOLS,READ
from safety_guard import Interrupted

VERSIONS = ("2025-06-18","2025-03-26","2024-11-05")


class Connection:
    def __init__(self,desktop):
        self.desktop = desktop
        self.ready = False
        self.version = None
        self.running = None

    def process(self,request):
        rid = request.get("id")
        method = request.get("method")
        if method=="notifications/initialized" and self.version:
            self.ready = True
            return
        if method=="notifications/cancelled":
            if self.running==request.get("params",{}).get("requestId"):
                self.desktop.guard.abort()
            return
        if rid is None:
            return
        result = dict(id=rid,jsonrpc="2.0")
        if method=="initialize":
            requested = request["params"]["protocolVersion"]
            self.version = requested if requested in VERSIONS else VERSIONS[0]
            result["result"] = dict(protocolVersion=self.version,capabilities={"tools":{}},
                                    serverInfo={"name":"perch-desktop","version":"0.1.0"})
        elif method=="ping":
            result["result"] = {}
        elif method=="tools/list" and self.ready:
            result["result"] = {"tools":TOOLS}
        elif method=="tools/call" and self.ready:
            job = self.desktop.guard.begin(60)
            job.external = True
            self.running = rid
            try:
                name = request["params"]["name"]
                if name in READ:
                    job.ask("External MCP client requests "+name+". Allow this call and return its result?")
                return self.desktop.rpc(job,request)
            except Exception:
                result["result"] = dict(isError=True,content=[dict(type="text",text="Rejected, cancelled or unavailable")])
            finally:
                job.cancel.set()
                self.running = None
        else:
            result["error"] = dict(code=-32601,message="Not initialized or unsupported method")
        return result

    def receive(self,line,reply):
        try:
            request = json.loads(line)
            if request.get("method")=="tools/call":
                if self.running is not None:
                    raise ValueError("Busy")
                self.running = request["id"]
                def handle():
                    reply(self.process(request))
                threading.Thread(target=handle,daemon=True).start()
                return
            result = self.process(request)
        except (ValueError,KeyError,TypeError,AttributeError):
            result = dict(jsonrpc="2.0",id=None,error=dict(code=-32600,message="Invalid or busy request"))
        if result:
            reply(result)


def serve(mode,desktop):
    if mode=="stdio":
        lock = threading.Lock()
        def reply(data):
            with lock:
                print(json.dumps(data),flush=True)
        connection = Connection(desktop)
        for line in sys.stdin:
            connection.receive(line,reply)
        desktop.guard.abort()
        desktop.ui.post(desktop.ui.close)
        return

    clients = {}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            return

        def local(self):
            return self.headers.get("Host") in ("127.0.0.1:8765","localhost:8765") and not self.headers.get("Origin")

        def do_GET(self):
            if not self.local() or self.path!="/sse" or clients:
                self.send_error(403)
                return
            path = "/messages/"+uuid.uuid4().hex
            out = queue.Queue(64)
            clients[path] = Connection(desktop),out
            self.send_response(200)
            self.send_header("Content-Type","text/event-stream")
            self.send_header("Cache-Control","no-store")
            self.end_headers()
            try:
                self.wfile.write(f"event: endpoint\ndata: {path}\n\n".encode())
                while True:
                    try:
                        packet = "event: message\ndata: "+json.dumps(out.get(timeout=2))+"\n\n"
                    except queue.Empty:
                        packet = ": ping\n\n"
                    self.wfile.write(packet.encode())
                    self.wfile.flush()
            except OSError:
                desktop.guard.abort()
            finally:
                clients.pop(path,None)

        def do_POST(self):
            if not self.local() or self.path not in clients:
                self.send_error(403)
                return
            length = int(self.headers.get("Content-Length","0"))
            if not 0<length<=64000:
                self.send_error(400)
                return
            client,out = clients[self.path]
            client.receive(self.rfile.read(length),out.put_nowait)
            self.send_response(202)
            self.end_headers()

    with ThreadingHTTPServer(("127.0.0.1",8765),Handler) as server:
        server.serve_forever()

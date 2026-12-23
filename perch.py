"""Desktop entry point. Imports have no device, key, service or window side effects."""
import argparse
import asyncio
import os
import sys
import threading
from safety_guard import Guard,Interrupted
from mcp_desktop_server.server import Desktop
from agent_orchestrator.autonomous_loop import Loop
from agent_orchestrator.model_router import Router,ProviderError,BudgetHold,complex_task
from agent_orchestrator.realtime_voice_client import Voice


class Control:
    def __init__(self,transport=None):
        self.transport = transport
        self.live = False
        self.hands_free = False
        self.epoch = 0
        self.router = None
        self.session = self.work = None
        self.thread = asyncio.new_event_loop()

    def attach(self,ui):
        self.ui = ui
        self.guard = Guard(ui.confirm,lambda:ui.post(ui.summon),
                           lambda reason,job:ui.post(self.stop,reason,job))
        self.desktop = Desktop(ui,self.guard)
        self.guard.listen()
        threading.Thread(target=self.thread.run_forever,daemon=True).start()
        if self.transport:
            from mcp_desktop_server.transport import serve
            threading.Thread(target=serve,args=(self.transport,self.desktop),daemon=True).start()
            ui.status("Local MCP server · review each request",self.transport)
        else:
            self.get_router()

    def get_router(self):
        if self.transport:
            return False
        if not self.router:
            key = os.environ.pop("OPENROUTER_API_KEY","") or self.ui.password()
            if not key:
                self.ui.status("Enter your OpenRouter key when ready")
                return False
            if not key.startswith("sk-or-") or not key.isascii() or any(c.isspace() for c in key):
                self.ui.status("Check the OpenRouter key")
                return False
            self.router = Router(key)
            self.ui.status("Ready · mic off",self.router.voice)
        return True

    def speed(self,value):
        self.desktop.speed = value

    def human_mode(self,enabled):
        self.desktop.human_mode = bool(enabled) and sys.platform=="win32"

    def budget_seconds(self):
        return self.router.remaining() if self.router else 0

    def live_seconds(self):
        return self.router.live_remaining() if self.router else 0

    def budget_blocked(self):
        if not self.budget_seconds():
            return False
        self.ui.status("Budget reserved · no request sent")
        return True

    def pause_for_hold(self,epoch):
        if epoch==self.epoch:
            if self.live:
                self.mute()
            self.ui.status("Task stopped · check previous steps before retrying","OpenRouter 402")

    def stop(self,reason=None,job=None):
        if job is not None and self.guard.job is not job:
            return
        self.guard.abort()
        self.ui.post(self.ui.end_pointer,True)
        if self.work:
            self.work.cancel()
        self.mute()
        message = reason or "Stopped · pending work discarded"
        if job is not None:
            message += " · "+job.phase
        self.ui.status(message,"Text mode")

    def mute(self):
        self.epoch += 1
        self.hands_free = False
        if self.session:
            self.session.cancel()
        self.session = None
        self.live = False
        self.ui.post(self.ui.mic_off)

    def submit(self,text,review=False):
        if self.transport or not text.strip() or self.budget_blocked() or not self.get_router():
            return False
        self.stop()
        if review and not self.ui.question("Send this request and accessible names, controls and window titles to OpenRouter and routed providers for up to 12 turns? Usage may be billed. Focus the target in 3 seconds. Routine controls run automatically. Images and sensitive actions require review.\n\n"+text):
            return False
        job = self.guard.begin(120,self.ui.guide_mode())
        job.human_mode = self.desktop.human_mode
        job.hands_free = not review
        job.selecting = True
        self.ui.status("Focus your target · starting in 3 seconds")
        self.work = asyncio.run_coroutine_threadsafe(self.run(job,text,None,3),self.thread)
        return True

    async def run(self,job,goal,first,delay):
        try:
            await asyncio.sleep(delay)
            job.selecting = False
            job.check()
            return await asyncio.wait_for(Loop(self.router,self.desktop,self.ui).run(job,goal,first),116)
        except asyncio.CancelledError:
            job.cancel.set()
            raise
        except Interrupted:
            self.ui.status((job.stop_reason or "Task interrupted")+" · "+job.phase)
        except BudgetHold:
            self.ui.post(self.pause_for_hold,self.epoch)
        except asyncio.TimeoutError:
            self.ui.status("Desktop task reached its time limit · check the target")
        except ProviderError as e:
            self.ui.status(str(e))
        except Exception as e:
            self.ui.status("Task stopped · "+type(e).__name__+" · "+job.phase)
        finally:
            job.cancel.set()
            self.ui.post(self.ui.finish_task,job)

    def toggle(self):
        if self.live:
            self.stop()
            return
        if self.live_seconds():
            self.ui.status("Live waiting for retry interval · no request sent")
            return
        if self.budget_blocked() or not self.get_router():
            return
        self.stop()
        guide = self.ui.guide_mode()
        human = self.desktop.human_mode
        # The Start Live button and adjacent disclosure authorize this session.
        self.live = True
        self.hands_free = not guide
        epoch = self.epoch
        voice = None
        self.ui.status("Connecting · Ctrl + Shift + Esc stops",self.router.voice)
        async def dispatch(goal,first):
            if self.live and self.epoch==epoch:
                job = self.guard.begin(120,guide)
                job.human_mode = human
                job.hands_free = self.hands_free
                job.live_session = True
                if voice and not voice.live_protocol and not complex_task(goal):
                    job.realtime_steps = voice.steps
                return await self.run(job,goal,first,0)
        async def connect():
            nonlocal voice
            message = "Voice ended · text mode"
            try:
                voice = Voice(self.router,self.ui,self.guard.abort,dispatch)
                await asyncio.wait_for(voice.run(),120)
            except asyncio.CancelledError:
                return
            except ProviderError as exc:
                message = str(exc)
            except asyncio.TimeoutError:
                message = "Live ended · two-minute session limit reached"
            except Exception as exc:
                message = "Live unavailable · "+type(exc).__name__+" · text mode is available"
            if self.live and self.epoch==epoch:
                self.guard.abort()
                self.live = False
                self.hands_free = False
                if voice and voice.task_result:
                    message += "\nLast task · "+voice.task_result
                self.ui.status(message,"Text mode · "+self.router.voice)
        self.session = asyncio.run_coroutine_threadsafe(connect(),self.thread)


def main():
    parser = argparse.ArgumentParser(description="Perch desktop assistant")
    parser.add_argument("--mcp",choices=["stdio","sse"])
    args = parser.parse_args()
    if sys.platform=="win32":
        import ctypes
        ctypes.windll.user32.SetProcessDPIAware()
    if sys.platform.startswith("linux") and (not os.getenv("DISPLAY") or os.getenv("XDG_SESSION_TYPE")=="wayland"):
        parser.error("Use a native Linux X11 desktop with AT-SPI enabled.")
    try:
        from overlay_ui.qt import launch
    except ImportError:
        if sys.platform!="win32":
            raise
        from overlay_ui.native import launch
    return launch(Control(args.mcp))


if __name__=="__main__":
    raise SystemExit(main())

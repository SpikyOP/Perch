"""Opt-in disposable HUD test. No hardware listeners, key prompt or model client."""
import unittest
from unittest.mock import Mock
import os


@unittest.skipUnless(os.getenv("PERCH_HUD_CHECK")=="1","opt-in visual check")
class HudTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import ctypes
        ctypes.windll.user32.SetProcessDPIAware()

    @unittest.skipUnless(os.getenv("PERCH_BUTTON_CHECK")=="1","opt-in local accessibility test")
    def test_direct_button(self):
        import subprocess,time,threading
        import win32gui as gui,win32api
        from mcp_desktop_server import perception
        from safety_guard import Guard,Interrupted
        from overlay_ui.native import Native
        script = """
Add-Type -AssemblyName PresentationFramework
$w = New-Object Windows.Window
$w.Title = 'Perch disposable button test'
$w.Width = 340
$w.Height = 210
$w.Topmost = $true
$w.WindowStartupLocation = 'CenterScreen'
$b = New-Object Windows.Controls.Button
$b.Content = 'Perch test'
$b.Add_Click({ [Console]::WriteLine('clicked') })
$w.Content = $b
$w.Add_ContentRendered({ [Console]::WriteLine((New-Object Windows.Interop.WindowInteropHelper($w)).Handle.ToInt64()) })
[void]$w.ShowDialog()
"""
        ui = Native(Mock(live=False))
        ui.control.budget_seconds.return_value = 0
        ui.control.live_seconds.return_value = 0
        ui.root.update()
        guard = Guard(Mock(),Mock(),Mock())
        job = guard.begin()
        exe = os.path.join(win32api.GetSystemDirectory(),"WindowsPowerShell","v1.0","powershell.exe")
        demo = subprocess.Popen([exe,"-NoProfile","-NonInteractive","-STA","-Command",script],
            env={k:v for k,v in os.environ.items() if k.upper() in
                 {"SYSTEMROOT","WINDIR","TEMP","TMP","SYSTEMDRIVE","PROGRAMFILES","USERPROFILE","LOCALAPPDATA","APPDATA"}},
            creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.PIPE,stdin=subprocess.DEVNULL)
        try:
            results = []
            def worker():
                hwnd = int(demo.stdout.readline())
                window = dict(window=str(hwnd),pid=demo.pid)
                def check(point):
                    if demo.poll() is not None or not perception.still_foreground(window,point):
                        raise Interrupted()
                check(None)
                rows = perception.hosted_controls(hwnd)
                buttons = [b for b in rows if b and b["role"]=="ButtonControl" and b["name"]=="Perch test"]
                if len(buttons)!=1:
                    return
                node = buttons[0]
                point = node["cx"],node["cy"]
                ui.pointer(job,point,"Activate")
                before = win32api.GetCursorPos()
                invoked = perception.hosted_controls(hwnd,(job,node,point,check))
                results.append(invoked)
                if invoked:
                    results.append(demo.stdout.readline().strip())
                    results.append(before==win32api.GetCursorPos())
            thread = threading.Thread(target=worker,daemon=True)
            thread.start()
            deadline = time.monotonic()+12
            while thread.is_alive() and time.monotonic()<deadline:
                ui.drain()
                ui.root.update()
                time.sleep(.01)
            self.assertEqual(results,[True,b"clicked",True])
            self.assertTrue(gui.IsWindowVisible(ui.cursor_handle))
        finally:
            guard.abort()
            demo.terminate()
            demo.wait(timeout=3)
            demo.stdout.close()
            ui.close()

    def test_panel_yields_without_stealing_focus(self):
        import tkinter as tk
        import win32gui as gui
        from overlay_ui.native import Native
        from mcp_desktop_server.perception import still_foreground,window_owner
        ui = Native(Mock(live=False))
        ui.control.budget_seconds.return_value = 0
        ui.control.live_seconds.return_value = 0
        try:
            ui.root.update()
            panel = gui.GetParent(ui.root.winfo_id())
            x,y,_,_ = gui.GetWindowRect(panel)
            demo = tk.Toplevel(ui.root)
            demo.attributes("-topmost",True)
            demo.title("Disposable Perch target")
            demo.geometry(f"340x380+{x}+{y}")
            ui.root.update()
            import time
            hwnd = gui.GetParent(demo.winfo_id())
            demo.focus_force()
            deadline = time.monotonic()+1
            while time.monotonic()<deadline:
                ui.root.update()
                if gui.GetForegroundWindow()==hwnd:
                    break
                time.sleep(.02)
            gui.SetWindowPos(panel,-1,0,0,0,0,0x13)
            l,t,r,b = gui.GetWindowRect(hwnd)
            node = dict(window=str(hwnd),pid=window_owner(hwnd),x=l,y=t,width=r-l,height=b-t)
            point = (x+90,y+85)
            self.assertTrue(still_foreground(node),"Windows did not grant focus to the disposable target")
            self.assertFalse(still_foreground(node,point))
            ui.avoid(node,[point])
            ui.drain()
            ui.root.update()
            a,c,d,e = gui.GetWindowRect(panel)
            self.assertTrue(d<=l or a>=r or e<=t or c>=b)
            self.assertTrue(still_foreground(node))
            self.assertTrue(still_foreground(node,point),(gui.GetWindowRect(panel),gui.GetWindowRect(hwnd),point))
            ui.draw([node],point,"Target","action")
            ui.root.update()
            self.assertTrue(still_foreground(node,point))
            ui.move_pointer(point,"Perch click")
            ui.root.update()
            self.assertTrue(still_foreground(node,point))
            ui.root.focus_force()
            ui.root.update()
            self.assertFalse(still_foreground(node))
        finally:
            ui.close()

    @unittest.skipUnless(os.getenv("PERCH_HUMAN_CHECK")=="1","opt-in physical input")
    def test_human_switch_and_type(self):
        import threading,time,tkinter as tk
        import win32gui as gui
        from mcp_desktop_server.human import Human,ready
        from mcp_desktop_server.actuation import perform
        from mcp_desktop_server.perception import still_foreground,window_owner
        from mcp_desktop_server.server import Desktop
        from overlay_ui.native import Native
        from safety_guard import Guard,Interrupted
        control = Mock(live=False)
        control.budget_seconds.return_value = control.live_seconds.return_value = 0
        ui = Native(control)
        guard = Guard(Mock(),Mock(),Mock())
        control.stop = guard.abort
        guard.listen()
        desktop = control.desktop = Desktop(ui,guard)
        target = tk.Toplevel(ui.root)
        target.title("Disposable Perch input")
        target.attributes("-topmost",True)
        target.geometry("360x190+740+240")
        field = tk.Entry(target)
        field.pack()
        ui.root.update()
        hwnd = gui.GetParent(target.winfo_id())
        field.focus_force()
        ui.root.update()
        ui.root.focus_force()
        ui.root.update()
        node = dict(window=str(hwnd),pid=window_owner(hwnd),app="Test")
        job = guard.begin(10)
        errors = []
        def worker():
            try:
                if gui.GetForegroundWindow()==hwnd:
                    raise Interrupted("Target already focused before switch test")
                shell = Human(desktop,job)
                shell.focus(node)
                job.wait(.3)
                def verify():
                    ready(job)
                    if not still_foreground(node) or target.focus_get()!=field:
                        raise Interrupted("Disposable field lost focus")
                perform(shell.driver,job,"keyboard_type",dict(text="Hello, world!"),"balanced",verify)
            except Exception as exc:
                errors.append((type(exc).__name__,job.stop_reason,str(exc)))
        try:
            thread = threading.Thread(target=worker,daemon=True)
            thread.start()
            def tick():
                ui.drain()
                if not thread.is_alive() or time.monotonic()>job.deadline:
                    ui.root.quit()
                else:
                    ui.root.after(12,tick)
            ui.root.after(12,tick)
            ui.root.mainloop()
            self.assertFalse(thread.is_alive())
            self.assertEqual(errors,[])
            self.assertEqual(field.get(),"Hello, world!")
        finally:
            guard.abort()
            ui.close()

    def test_hud(self):
        from overlay_ui.native import Native
        control = Mock(live=False)
        control.budget_seconds.return_value = 0
        control.live_seconds.return_value = 0
        ui = Native(control)
        try:
            ui.root.update()
            control.live = True
            control.hands_free = True
            ui.display("Connecting",None)
            self.assertFalse(hasattr(ui,"voice"))
            import threading,time
            from safety_guard import Guard,Interrupted
            guard = Guard(ui.confirm,Mock(),Mock())
            for cancel in (False,True):
                job = guard.begin()
                job.live_session = True
                outcome = []
                def review():
                    try:
                        job.ask("Synthetic review")
                        outcome.append(True)
                    except Interrupted:
                        outcome.append(False)
                worker = threading.Thread(target=review,daemon=True)
                worker.start()
                for _ in range(40):
                    ui.drain()
                    if ui.review:
                        break
                    time.sleep(.01)
                self.assertIsNotNone(ui.review)
                self.assertIs(ui.review.master,ui.root)
                if cancel:
                    guard.abort()
                else:
                    ui.pending(True)
                worker.join(1)
                ui.drain()
                self.assertEqual(outcome,[not cancel])
                self.assertIsNone(ui.review)
            control.live = False
            ui.status("Offline self-test","Simulated")
            ui.drain()
            self.assertEqual(ui.mic.cget("text"),"Start Live")
            self.assertIn("OpenRouter",ui.notice.cget("text"))
            self.assertEqual(ui.message.cget("text"),"Offline self-test")
            for seconds in (120,119,1,0):
                control.budget_seconds.return_value = seconds
                ui.drain()
                ui.root.update()
                self.assertIn(f"{seconds} s left" if seconds else "Wait complete",ui.budget.cget("text"))
                for button in (ui.mic,ui.run_button):
                    self.assertEqual(button.cget("state"),"disabled" if seconds else "normal")
            for seconds in (17,1,0):
                control.live_seconds.return_value = seconds
                ui.status("Live rejected","Text mode")
                ui.drain()
                ui.mic_off()
                ui.root.update()
                if seconds:
                    self.assertIn(f"Live only · {seconds} s left",ui.budget.cget("text"))
                    self.assertTrue(ui.budget.winfo_ismapped())
                self.assertEqual(ui.mic.cget("state"),"disabled" if seconds else "normal")
                self.assertEqual(ui.run_button.cget("state"),"normal")
            control.submit.assert_not_called()
            self.assertIn("Run / Enter",ui.notice.cget("text"))
            control.submit.return_value = True
            ui.entry.insert(0,"Open Calculator")
            ui.send()
            control.submit.assert_called_once_with("Open Calculator",review=False)
            ui.review_text.set(True)
            ui.entry.insert(0,"Open Editor")
            ui.send()
            control.submit.assert_called_with("Open Editor",review=True)
            control.toggle.assert_not_called()
            ui.draw([dict(x=110,y=120,width=200,height=80)],(220,155),"Demo","guide")
            ui.root.update()
            import win32gui as gui
            handle = gui.GetParent(ui.glass.winfo_id())
            self.assertEqual(gui.GetWindowLong(handle,-20)&0x20,0x20)
            job = guard.begin()
            ui.pointer(job,(210,160),"Move")
            ui.drain()
            ui.root.update()
            h = ui.cursor_handle
            clearing = threading.Thread(target=ui.clear_target,args=(job,))
            clearing.start()
            while clearing.is_alive():
                ui.drain()
                ui.root.update()
                clearing.join(.01)
            self.assertFalse(ui.glass.winfo_ismapped())
            self.assertTrue(gui.IsWindowVisible(h))
            self.assertEqual(gui.GetWindowLong(h,-20)&0x08000020,0x08000020)
            self.assertEqual(gui.GetWindowRect(h)[:2],(190,140))
            worker = threading.Thread(target=ui.glide,args=(job,(510,160),"Aim","balanced"))
            worker.start()
            positions = set()
            while worker.is_alive():
                ui.drain()
                ui.root.update()
                positions.add(gui.GetWindowRect(h)[0])
                time.sleep(.012)
            worker.join()
            ui.drain()
            self.assertGreater(len([x for x in positions if 190<x<490]),3)
            self.assertEqual(gui.GetWindowRect(h)[:2],(490,140))
            ui.aim(job,dict(x=10,y=10,width=200,height=200),"Planning")
            ui.drain()
            self.assertEqual(gui.GetWindowRect(h)[:2],(490,140))
            ui.pointer(job,(300,230),"Drag")
            ui.drain()
            ui.root.update()
            self.assertEqual(gui.GetWindowRect(h)[:2],(280,210))
            self.assertIn("Drag",ui.cursor_style[2])
            guard.abort()
            ui.pointer(job,(400,260),"Click")
            ui.drain()
            self.assertIsNone(ui.cursor_window)
            self.assertFalse(ui.guide_mode())
            self.assertTrue(ui.human.get())
            ui.human_toggle.invoke()
            control.human_mode.assert_called_with(False)
            ui.human_toggle.invoke()
            control.human_mode.assert_called_with(True)
            ui.review_text.set(False)
            control.submit.reset_mock()
            ui.entry.insert(0,"Offline")
            ui.send()
            control.submit.assert_called_once_with("Offline",review=False)
            control.toggle.assert_not_called()
        finally:
            ui.close()
        control.stop.assert_called_once()


if __name__=="__main__":
    unittest.main()

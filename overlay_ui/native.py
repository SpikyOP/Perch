"""Windows fallback for hosts where Qt is absent."""
import tkinter as tk
from tkinter import messagebox, simpledialog
from .bridge import Bridge,pointer_layout,LIVE_NOTICE


class Native(Bridge):
    def __init__(self,control):
        super().__init__()
        self.control = control
        r = self.root = tk.Tk()
        r.title("Perch · OpenRouter")
        r.attributes("-topmost",True)
        r.configure(bg="#101721")
        r.protocol("WM_DELETE_WINDOW",self.close)
        r.geometry("+60+60")
        def label(text,row,color):
            out = tk.Label(r,text=text,fg=color,bg="#101721",font=("Segoe UI",11),justify="left",
                           anchor="w",wraplength=490,padx=14,pady=4)
            out.grid(row=row,column=0,columnspan=5,sticky="ew")
            return out
        def button(name,fn,col,shade="#263347"):
            b = tk.Button(r,text=name,command=fn,bg=shade,fg="white",relief="flat",
                          font=("Segoe UI",10),padx=12,pady=5)
            b.grid(row=2,column=col,padx=5,pady=6)
            return b
        self.badge = label("PERCH    /    OpenRouter",0,"#79efd7")
        self.message = label("Alt + Shift + Space   ·   Ctrl + Shift + Esc to stop",1,"white")
        self.mic = button("Start Live",control.toggle,0)
        self.notice = label(LIVE_NOTICE,6,"#a6c8d3")
        self.notice.config(font=("Segoe UI",9))
        speed = tk.StringVar(value="balanced")
        self.speed = speed
        tk.OptionMenu(r,speed,"balanced","fast","deliberate",command=control.speed).grid(row=2,column=1)
        self.guide = tk.BooleanVar()
        self.guide_toggle = tk.Checkbutton(r,text="Guide",variable=self.guide,bg="#101721",fg="white",
                                          selectcolor="#263347")
        self.guide_toggle.grid(row=2,column=2)
        button("Stop",control.stop,3,"#883847")
        self.run_button = button("Run ↵",self.send,4,"#18736a")
        self.budget = label("",4,"#ffda80")
        self.budget.grid_remove()
        self.entry = tk.Entry(r,width=51,font=("Segoe UI",12),bg="#1f2939",fg="white",
                              insertbackground="white",relief="flat")
        self.entry.grid(row=3,column=0,columnspan=5,padx=10,pady=10,ipady=9,sticky="ew")
        self.entry.bind("<Return>",lambda e:self.send())
        self.review_text = tk.BooleanVar(value=False)
        self.human = tk.BooleanVar(value=True)
        self.human_toggle = tk.Checkbutton(r,text="Human Mode",variable=self.human,bg="#101721",fg="white",
                   selectcolor="#263347",command=lambda:control.human_mode(self.human.get()))
        self.human_toggle.grid(row=7,column=2,columnspan=3,sticky="w")
        tk.Checkbutton(r,text="Review text",variable=self.review_text,bg="#101721",fg="white",
                       selectcolor="#263347").grid(row=7,column=0,columnspan=2,sticky="w",padx=10)
        self.glass = None
        self.cursor_window = self.cursor_timer = self.cursor_style = None
        self.review = None

    def show_budget(self,seconds):
        self.budget.config(text=self.wait_message())
        self.budget.grid()
        self.run_button.config(state="disabled" if seconds else "normal")
        self.mic.config(state="disabled" if (seconds or self.live_wait) and not self.control.live else "normal")

    def move_pointer(self,point,label):
        import win32api as api
        import win32gui as gui
        if self.cursor_timer:
            self.root.after_cancel(self.cursor_timer)
            self.cursor_timer = None
        if not self.cursor_window:
            w = self.cursor_window = tk.Toplevel(self.root)
            w.withdraw()
            w.overrideredirect(True)
            w.attributes("-topmost",True,"-transparentcolor","#010203")
            w.geometry("220x80+0+0")
            self.cursor_canvas = tk.Canvas(w,bg="#010203",highlightthickness=0)
            self.cursor_canvas.pack(fill="both",expand=True)
            w.update_idletasks()
            h = self.cursor_handle = gui.GetParent(w.winfo_id())
            gui.SetWindowLong(h,-20,gui.GetWindowLong(h,-20)|0x080800a0)
            w.deiconify()
        bounds = api.GetMonitorInfo(api.MonitorFromPoint(point,2))["Monitor"]
        x,y,cx,cy,bx,by = pointer_layout(point,bounds)
        style = (cx,cy,label)
        if self.cursor_style!=style:
            self.cursor_style = style
            c = self.cursor_canvas
            c.delete("all")
            dark = "#0a1922"
            mint = "#ffda80" if label.endswith(("Click","Drag","Scroll","Activate","Type","Shortcut")) else "#6cffe0"
            for width,color in ((6,dark),(3,mint)):
                c.create_oval(cx-15,cy-15,cx+15,cy+15,outline=color,width=width)
            c.create_polygon(cx,cy,cx+6,cy+24,cx+11,cy+14,cx+23,cy+11,
                             fill=mint,outline=dark,width=2)
            c.create_line(bx+16,by+16,bx+152,by+16,width=34,capstyle="round",fill=dark)
            c.create_line(bx+16,by+16,bx+152,by+16,width=30,capstyle="round",fill=mint)
            c.create_text(bx+84,by+16,text=label,font=("Segoe UI",10,"bold"),fill=dark)
        gui.SetWindowPos(self.cursor_handle,-1,x,y,220,80,0x10)

    def end_pointer(self,immediate):
        if self.cursor_timer:
            self.root.after_cancel(self.cursor_timer)
        def hide():
            if self.cursor_window:
                self.cursor_window.destroy()
            self.cursor_window = self.cursor_timer = self.cursor_style = None
        if immediate:
            hide()
        else:
            self.cursor_timer = self.root.after(380,hide)

    def show_review(self,text,finish):
        frame = self.review = tk.Frame(self.root,bg="#482631")
        frame.grid(row=5,column=0,columnspan=5,sticky="ew",padx=8,pady=6)
        details = tk.Text(frame,height=7,width=54,wrap="word",bg="#321923",fg="white",relief="flat")
        details.insert("1.0",text)
        details.configure(state="disabled")
        details.pack(fill="x")
        tk.Button(frame,text="Cancel",command=lambda:finish(False)).pack(side="left",padx=8,pady=6)
        tk.Button(frame,text="Approve this step",command=lambda:finish(True)).pack(side="right",padx=8,pady=6)

    def hide_review(self):
        if self.review:
            self.review.destroy()
            self.review = None
        if self.glass:
            self.glass.withdraw()

    def mic_off(self):
        self.mic.config(text="Start Live",state="disabled" if self.last_seconds or self.live_wait else "normal")
        self.notice.grid()

    def send(self):
        if self.control.submit(self.entry.get(),review=self.review_text.get()):
            self.entry.delete(0,tk.END)

    def guide_mode(self):
        return self.guide.get()

    def password(self):
        return simpledialog.askstring("Perch","OpenRouter API key · memory only",show="*",parent=self.root)

    def question(self,text):
        result = messagebox.askyesno("Perch · Review",text,default="no",parent=self.root)
        if self.glass:
            self.glass.withdraw()
        return result

    def summon(self):
        self.root.deiconify()
        self.root.lift()
        self.entry.focus_force()

    def close(self):
        self.control.stop()
        self.root.destroy()

    def display(self,text,model):
        if not (self.last_seconds or self.live_wait):
            self.budget.grid_remove()
        self.guide_toggle.config(state="disabled" if self.control.live else "normal")
        self.human_toggle.config(state="disabled" if self.control.live else "normal")
        if model:
            mode = "HANDS-FREE" if self.control.live and self.control.hands_free else "PERCH"
            self.badge.config(text=mode+"   /   "+model)
        self.message.config(text=text)
        self.mic.config(text="Mute" if self.control.live else "Start Live",
                        state="normal" if self.control.live or not (self.last_seconds or self.live_wait) else "disabled")
        self.reposition()

    def draw(self,elements,cursor_pos,status_text,mode):
        import win32gui as g
        import win32api as api
        if self.glass:
            self.glass.destroy()
        w = self.glass = tk.Toplevel(self.root)
        w.withdraw()
        w.overrideredirect(True)
        w.attributes("-topmost",True,"-transparentcolor","#010203")
        l,t,width,height = [api.GetSystemMetrics(i) for i in [76,77,78,79]]
        w.geometry(f"{width}x{height}+0+0")
        c = tk.Canvas(w,bg="#010203",highlightthickness=0)
        c.pack(fill="both",expand=True)
        w.update_idletasks()
        h = g.GetParent(w.winfo_id())
        g.SetWindowLong(h,-20,g.GetWindowLong(h,-20)|0x080800a0)
        w.deiconify()
        g.SetWindowPos(h,-1,l,t,width,height,0x10)
        color = "#ff697a" if mode=="warning" else "#78f4d5"
        for b in elements:
            x,y = b["x"]-l,b["y"]-t
            c.create_rectangle(x,y,x+b["width"],y+b["height"],outline=color,width=4)
        x,y = cursor_pos[0]-l,cursor_pos[1]-t
        c.create_line(x+55,y-38,x,y,arrow="last",width=4,fill=color)
        c.create_text(x+60,y-44,text=status_text,anchor="w",fill=color,font=("Segoe UI",14,"bold"))
        w.after(5000,w.withdraw)

    def tick(self):
        self.drain()
        self.root.after(16,self.tick)


def launch(control):
    ui = Native(control)
    control.attach(ui)
    ui.tick()
    ui.root.mainloop()
    return 0

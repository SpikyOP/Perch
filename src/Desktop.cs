using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Forms;

namespace Perch {
    internal sealed class Display {
        public readonly string Name;
        public readonly Rectangle Bounds, Virtual;
        public Display(string name, Rectangle bounds, Rectangle desktop) {Name=name;Bounds=bounds;Virtual=desktop;}
        public static Display[] List() {
            return Screen.AllScreens.OrderByDescending(m=>m.Primary).Select(m=>
                new Display(m.DeviceName,m.Bounds,SystemInformation.VirtualScreen)).ToArray();
        }
        public void Verify() {
            if(!List().Any(m=>m.Name==Name && m.Bounds==Bounds && m.Virtual==Virtual))
                throw new InvalidOperationException("Display changed. Reopen the monitor list.");
        }
        public override string ToString() {return Name.Replace(@"\\.\","")+"  "+Bounds.Width+"×"+Bounds.Height;}
        public Point Global(int x,int y) {return new Point(Bounds.Left+x,Bounds.Top+y);}
        public Point Absolute(int x,int y) {
            var p=Global(x,y);
            return new Point((int)((p.X-Virtual.Left+0.5)*65536/Virtual.Width),
                (int)((p.Y-Virtual.Top+0.5)*65536/Virtual.Height));
        }
    }

    internal static class Desktop {
        const string User="user32.dll";
        [DllImport(User)] public static extern bool SetProcessDPIAware();
        [DllImport(User)] public static extern bool RegisterHotKey(IntPtr hwnd,int id,uint modifiers,uint key);
        [DllImport(User)] public static extern bool UnregisterHotKey(IntPtr hwnd,int id);
        [DllImport(User)] public static extern IntPtr GetForegroundWindow();
        [DllImport(User)] public static extern bool SetForegroundWindow(IntPtr hwnd);
        [DllImport(User)] static extern IntPtr WindowFromPoint(Point p);
        [DllImport(User)] static extern IntPtr GetAncestor(IntPtr hwnd,uint flag);
        [DllImport(User,CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr hwnd,StringBuilder text,int size);
        [StructLayout(LayoutKind.Sequential)] struct WindowRect {public int Left,Top,Right,Bottom;}
        [DllImport(User)] static extern bool GetWindowRect(IntPtr hwnd,out WindowRect rect);
        [DllImport(User)] static extern bool IsWindowVisible(IntPtr hwnd);
        [DllImport(User)] static extern bool IsIconic(IntPtr hwnd);
        [DllImport(User)] static extern uint GetWindowThreadProcessId(IntPtr hwnd,out uint pid);
        [DllImport(User)] static extern short GetAsyncKeyState(int key);
        [DllImport(User)] static extern bool GetLastInputInfo(ref Stamp stamp);
        [DllImport(User)] static extern uint SendInput(uint count,Input[] input,int size);
        [StructLayout(LayoutKind.Sequential)] struct Stamp { public uint Size,Time; }
        [StructLayout(LayoutKind.Sequential)] struct Mouse { public int X,Y; public uint Data,Flags,Time; public UIntPtr Extra; }
        [StructLayout(LayoutKind.Sequential)] struct Keyboard { public ushort Vk,Scan; public uint Flags,Time; public UIntPtr Extra; }
        [StructLayout(LayoutKind.Explicit)] struct Union {
            [FieldOffset(0)] public Mouse Mouse;
            [FieldOffset(0)] public Keyboard Key;
        }
        [StructLayout(LayoutKind.Sequential)] struct Input { public uint Type; public Union Body; }
        public static int InputSize {get{return Marshal.SizeOf(typeof(Input));}}

        public static uint LastInput() {
            Stamp s=new Stamp {Size=8};
            if(!GetLastInputInfo(ref s)) throw new InvalidOperationException("Input monitoring unavailable.");
            return s.Time;
        }
        internal static bool BlocksDispatch(int key) {
            // Transport controls can remain latched and do not modify clicks or typing.
            // New activity still invalidates the last-input timestamp.
            return key<(int)Keys.MediaNextTrack || key>(int)Keys.MediaPlayPause;
        }
        public static bool Released() {
            for(int i=1;i<255;i++) {
                if(BlocksDispatch(i) && (GetAsyncKeyState(i)&0x8000)!=0) return false;
            }
            return true;
        }
        public static IntPtr Target(Step step,Display display) {
            return step.Pointer ? GetAncestor(WindowFromPoint(display.Global(step.X,step.Y)),2) : GetForegroundWindow();
        }
        public static string Identity(IntPtr window,bool strict=false) {
#if SMOKE
            if(window!=Smoke.Target) throw new InvalidOperationException("Smoke target mismatch");
#endif
            uint pid;
            if(window==IntPtr.Zero || GetWindowThreadProcessId(window,out pid)==0 ||
                pid==System.Diagnostics.Process.GetCurrentProcess().Id) throw new InvalidOperationException("Choose another window.");
            StringBuilder title=new StringBuilder(512);
            int length=GetWindowText(window,title,title.Capacity);
            if(strict) {
                WindowRect rect;
                if(length==0 || length>=title.Capacity-1 || String.IsNullOrWhiteSpace(title.ToString()) ||
                    !IsWindowVisible(window) || IsIconic(window) || !GetWindowRect(window,out rect))
                    throw new InvalidOperationException("Target unavailable or ambiguous. Task cancelled.");
                return String.Format("PID {0}  •  ({1},{2})–({3},{4})  •  {5}",pid,rect.Left,rect.Top,rect.Right,rect.Bottom,title);
            }
            return "PID "+pid+"  •  "+title;
        }
        public static Bitmap Capture(Display display) {
            display.Verify();
#if SMOKE
            // Exercise the preview and consent path without reading the desktop.
            return new Bitmap(96,64);
#else
            Size size=display.Bounds.Size;
            Bitmap b=new Bitmap(size.Width,size.Height,PixelFormat.Format24bppRgb);
            try { using(Graphics g=Graphics.FromImage(b)) g.CopyFromScreen(display.Bounds.Location,Point.Empty,size); return b; }
            catch {b.Dispose();throw;}
#endif
        }
        public static byte[] Encode(Bitmap b) {
            using(var stream=new MemoryStream()) {
                b.Save(stream,ImageFormat.Png);
                if(stream.Length>15000000) throw new InvalidOperationException("Capture exceeds 15 MB.");
                return stream.ToArray();
            }
        }
        static Input Key(ushort vk,ushort scan,uint flags) {
            return new Input {Type=1,Body=new Union {Key=new Keyboard {Vk=vk,Scan=scan,Flags=flags}}};
        }
        static Input MouseEvent(uint flags,int x,int y) {
            return new Input {Body=new Union {Mouse=new Mouse {Flags=flags,X=x,Y=y}}};
        }
        static Input[] Events(Step s,Display display) {
            var events=new List<Input>();
            if(s.Kind=="click" || s.Kind=="move") {
                Point p=display.Absolute(s.X,s.Y);
                events.Add(MouseEvent(0xC001,p.X,p.Y));
                if(s.Kind=="click") {events.Add(MouseEvent(2,0,0));events.Add(MouseEvent(4,0,0));}
            } else if(s.Kind=="type") {
                foreach(char c in s.Value) {events.Add(Key(0,c,4)); events.Add(Key(0,c,6));}
            } else if(s.Kind=="key") {
                bool ctrl=s.Value.StartsWith("ctrl+");
                ushort k=Step.Keys[s.Value];
                uint ext=k>=35 && k<=40 ? 1u : 0u;
                if(ctrl) events.Add(Key(17,0,0));
                events.Add(Key(k,0,ext)); events.Add(Key(k,0,ext|2));
                if(ctrl) events.Add(Key(17,0,2));
            } else throw new InvalidOperationException();
            return events.ToArray();
        }
        public static int EventCount(Step s,Size size) {return Events(s,new Display("",new Rectangle(Point.Empty,size),new Rectangle(Point.Empty,size))).Length;}
        public static void Dispatch(Step s,Display display,Gate gate,int ticket,IntPtr hwnd,string identity,uint stamp,Rounds rounds) {
#if SMOKE
            if(hwnd!=Smoke.Target || !(s.Kind=="move" || (s.Kind=="type" && s.Value=="q")))
                throw new InvalidOperationException("Unapproved smoke input");
#endif
            display.Verify();
            var batch=Events(s,display);
            bool same=Target(s,display)==hwnd && Identity(hwnd,rounds!=null)==identity;
            if(rounds!=null) rounds.Check();
            bool released=Released();
            bool quiet=LastInput()==stamp;
            if(!gate.Consume(ticket,same,released && quiet))
                throw new InvalidOperationException("Interrupted or target changed. No input sent.");
            if(SendInput((uint)batch.Length,batch,InputSize)!=batch.Length)
                throw new InvalidOperationException("Windows blocked some or all input. Check the target.");
        }
    }

    internal class Overlay : Form {
        protected override bool ShowWithoutActivation {get{return true;}}
        protected override CreateParams CreateParams {
            get {var p=base.CreateParams;p.ExStyle|=0x080800A0;return p;}
        }
        protected Overlay() {
            FormBorderStyle=FormBorderStyle.None; ShowInTaskbar=false; TopMost=true;
            StartPosition=FormStartPosition.Manual;
        }
    }

    internal sealed class Countdown : Overlay {
        readonly Label message;
        public Countdown(Step step,Display display) {
            int y=step.Pointer && step.Y<96 ? display.Bounds.Height-76 : 16;
            Bounds=new Rectangle(display.Global((display.Bounds.Width-380)/2,y),new Size(380,54));
            BackColor=Style.Ink;Opacity=0.94;
            Font=new Font("Segoe UI",14,GraphicsUnit.Pixel);
            message=Style.Label(this,"",14,2,358,50,Style.Mint);
        }
        public void UpdateTime(int seconds,bool picking) {
            message.Text=picking ? "Focus the destination field now    /    "+seconds+" s" :
                "Input in "+seconds+" s    /    Move mouse or press a key to cancel";
        }
    }

    internal sealed class Marker : Overlay {
        readonly Step step;
        public Marker(Step s,Display display) {
            step=s;
            Bounds=display.Bounds;
            BackColor=TransparencyKey=Color.Magenta;
        }
        protected override void OnPaint(PaintEventArgs e) {Draw(e.Graphics,step);}
        public static void Draw(Graphics g,Step s) {
            using(var dark=new Pen(Color.Black,7))
            using(var mint=new Pen(Color.Aquamarine,3))
                foreach(var p in new[]{dark,mint}) {
                    if(s.Kind=="box") {
                        g.DrawRectangle(p,Math.Min(s.X,s.X2),Math.Min(s.Y,s.Y2),Math.Abs(s.X-s.X2),Math.Abs(s.Y-s.Y2));
                    } else if(s.Kind=="arrow") {
                        p.EndCap=System.Drawing.Drawing2D.LineCap.ArrowAnchor;
                        g.DrawLine(p,s.X,s.Y,s.X2,s.Y2);
                    } else {
                        g.DrawEllipse(p,s.X-28,s.Y-28,56,56);
                        g.DrawLine(p,s.X-9,s.Y,s.X+9,s.Y);
                        g.DrawLine(p,s.X,s.Y-9,s.X,s.Y+9);
                    }
                }
        }
    }
}

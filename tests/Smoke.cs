#if SMOKE
using System;
using System.Diagnostics;
using System.Drawing;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace Perch {
    internal sealed class TargetForm : Form {
        protected override void WndProc(ref Message m) {
            if(m.Msg==0x8009) {Text="Perch changed test target";return;}
            base.WndProc(ref m);
        }
    }
    internal static class Smoke {
        public static IntPtr Target;
        public static Process Child;
        static int result=1;
        public static void Check(bool ok,string label) {
            if(!ok) throw new Exception(label);
            Console.WriteLine("PASS "+label);
        }
        [STAThread] static int Main(string[] args) {
            Desktop.SetProcessDPIAware();
            Application.EnableVisualStyles();
            if(args.Length>0) {
                using(var form=new TargetForm {Text="Perch disposable target",TopMost=true,StartPosition=FormStartPosition.Manual,
                    Bounds=new Rectangle(30,100,420,280)}) {
                    var box=new TextBox {Multiline=true,Dock=DockStyle.Fill};
                    form.Controls.Add(box);
                    form.Shown+=delegate {box.Focus();};
                    box.TextChanged+=delegate {form.Text=box.Text=="q"?"Perch received q":"Unexpected input";};
                    var timeout=new Timer {Interval=160000};
                    timeout.Tick+=delegate {form.Close();};timeout.Start();
                    Application.Run(form);
                }
                return 0;
            }
            var fake=new Fake {Commands=new string[0]};
            using(var app=new App(fake)) {
                app.Shown+=async delegate {
                    try {
                        await Task.Delay(300);
                        Child=Process.Start(new ProcessStartInfo(Application.ExecutablePath,"target") {UseShellExecute=false});
                        for(int i=0;i<60 && Target==IntPtr.Zero;i++) {
                            await Task.Delay(100);Child.Refresh();Target=Child.MainWindowHandle;
                        }
                        Check(Target!=IntPtr.Zero && Child.MainWindowTitle=="Perch disposable target","owned disposable window");
                        app.Activate();
                        await app.Exercise(fake);
                        result=0;
                    } catch(Exception ex) {Console.WriteLine("FAIL "+ex.Message+" "+app.Diagnostic());}
                    finally {
                        if(Child!=null && !Child.HasExited) Child.CloseMainWindow();
                        app.Close();
                    }
                };
                Application.Run(app);
            }
            return result;
        }
    }

    internal sealed partial class App {
        [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h,int message,IntPtr w,IntPtr l);
        [DllImport("user32.dll")] static extern void mouse_event(uint flags,int x,int y,uint data,UIntPtr extra);
        internal string Diagnostic() {return state.Text+" / "+(state.Text=="Task halted"?output.Text:"");}
        async Task Until(Func<bool> condition,string label,int limit=80) {
            for(int i=0;i<limit;i++) {
                if(condition()) return;
                await Task.Delay(100);
            }
            throw new Exception("Timeout: "+label);
        }
        void Submit(string command) {
            draft.Text=command;
            BeginInvoke((Action)(()=>go.PerformClick()));
        }
        async Task Choose(string caption) {
            await Until(()=>review!=null && review.Visible && review.Controls.OfType<Button>().Any(b=>b.Text.StartsWith(caption)),caption);
            var b1=review.Controls.OfType<Button>().Single(b=>b.Text.StartsWith(caption));
            b1.PerformClick();
            await Task.Delay(100);
        }
        internal async Task Exercise(Fake fake) {
            Smoke.Check(Desktop.Released(),"no blocking keys or buttons at start");
            Smoke.Check(emergency && Visible && !speak.Checked,"visible panel, stop registered, speech off");
            Smoke.Check(models.Text=="gpt-4o-mini" && models.Items.Count==2 && models.DropDownStyle==ComboBoxStyle.DropDownList,"fixed choices and mini default");
            Submit("synthetic question");
            await Choose("Cancel");
            Smoke.Check(fake.Calls==0 && !busy,"deny transmission");
            Submit("synthetic question");
            await Choose("Send text once");
            await Until(()=>!busy,"fake response");
            Smoke.Check(output.Text=="Local test" && fake.Calls==1,"fake reply in real UI");
            Smoke.Check(fake.Body.Contains("gpt-4o-mini"),"default model sent");
            Controls.OfType<Button>().Single(b=>b.Text=="Connect").PerformClick();
            models.SelectedIndex=1;
            Smoke.Check(models.Visible && models.Text=="gpt-6.3-astra","select Astra in Connect");
            Controls.OfType<Button>().Single(b=>b.Text=="Ask").PerformClick();
            screen.Checked=true;
            Submit("synthetic image");
            await Until(()=>review!=null && review.Visible,"Astra preview");
            Smoke.Check(!models.Enabled && review.Controls.OfType<Label>().Any(l=>l.Text.Contains("gpt-6.3-astra")) &&
                review.Controls.OfType<PictureBox>().Any(p=>p.Image.Width==96),"locked Astra choice, named consent and synthetic preview");
            await Choose("Cancel");
            Smoke.Check(!busy && fake.Calls==1 && !screen.Checked,"cancelled image stays local");
            screen.Checked=true;
            Submit("synthetic image");
            await Choose("Send text and screenshot once");
            await Until(()=>!busy,"approved Astra image");
            Smoke.Check(fake.Calls==2 && fake.Body.Contains("gpt-6.3-astra") && fake.Body.Contains("image_url") &&
                !screen.Checked,"one approved Astra image");
            speak.Checked=true;
            fake.Commands=new[]{"/box 10 10 100 100","/type q"};
            Submit("synthetic plan");
            await Choose("Send text once");
            await Choose("Start reviews");
            Smoke.Check(fake.Calls==3 && fake.Body.Contains("gpt-6.3-astra") && !fake.Body.Contains("image_url"),"next Astra request is text only");
            await Until(()=>voice.Buffer.Length>1000,"spoken fake reply");
            await Choose("Cancel");
            Smoke.Check(!busy && state.Text=="Declined" && review==null,"spoken reply to memory, first refusal ends fake plan");
            speak.Checked=false;
            Submit("/arrow 10 10 120 120\n/box 20 20 100 100");
            await Choose("Start reviews");await Choose("Show marker");
            Smoke.Check(marker!=null && marker.Visible,"arrow visible");
            pause.PerformClick();await Task.Delay(300);
            Smoke.Check(paused && !go.Enabled && marker==null && review==null,"pause cancels plan");
            pause.PerformClick();
            Smoke.Check(go.Enabled && !busy,"resume without replay");
            Submit("/box 20 20 100 100");
            await Choose("Show marker");
            Controls.OfType<Button>().Single(b=>b.Text=="Stop").PerformClick();await Task.Delay(300);
            Smoke.Check(marker==null && !busy && state.Text.StartsWith("Stopped"),"stop clears box");
            Submit("/move 180 200\n/type q");
            await Choose("Start reviews");await Choose("Approve once");
            await Until(()=>!Visible,"armed");
            mouse_event(1,0,0,0,UIntPtr.Zero);
            await Until(()=>!busy,"interruption");
            Smoke.Check(state.Text.StartsWith("User interruption") && review==null,"synthetic mouse interruption cancels remainder");
            Submit("/move 180 200");
            await Choose("Approve once");
            await Until(()=>!Visible,"armed");
            PostMessage(Handle,0x312,(IntPtr)1,IntPtr.Zero);
            await Until(()=>!busy,"hotkey stop");
            Smoke.Check(state.Text.StartsWith("Stopped"),"emergency WM_HOTKEY during countdown");
            await Task.Delay(300);
            Submit("/move 180 200\n/type q");
            await Choose("Start reviews");await Choose("Approve once");
            await Choose("Select target");
            Smoke.Check(Cursor.Position==new Point(180,200),"SendInput pointer reached disposable target");
            Desktop.SetForegroundWindow(Smoke.Target);
            await Choose("Approve once");
            await Until(()=>!busy,"finish plan");
            await Task.Delay(300);Smoke.Child.Refresh();
            Smoke.Check(fake.Calls==3,"slash plans bypass provider with Astra selected");
            Smoke.Check(Smoke.Child.MainWindowTitle=="Perch received q" && state.Text.StartsWith("Finished 2"),"Unicode delivery and two reviewed steps");
            await ExerciseRounds(fake);
        }
    }
}
#endif

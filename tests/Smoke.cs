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
        async Task ExerciseRouter(Fake fake) {
            int start=fake.Calls;
            fake.Phase=null;fake.Routed=true;fake.Commands=new string[0];
            Page(connection);
            providers.SelectedIndex=1;
            Smoke.Check(providers.Text=="OpenRouter" && models.Items.Count==2 && models.Text==Payload.RoutedMini &&
                key.TextLength==0 && !key.CanUndo && key.UseSystemPasswordChar,"switch clears masked key and limits models");
            key.Text=Fake.DirectMarker;
            Page(ask);
            Submit("wrong key");
            await Until(()=>connection.Visible,"mismatched key");
            Smoke.Check(!busy && fake.Calls==start && review==null,"wrong provider key rejected locally");
            key.Text=Fake.RouterMarker;
            Page(ask);
            screen.Checked=true;
            Submit("synthetic image");
            await Until(()=>review!=null && review.Visible,"router preview");
            var label=review.Controls.OfType<Label>().Single(l=>l.Text.Contains("openrouter.ai"));
            Smoke.Check(!providers.Enabled && !models.Enabled && label.Text.Contains("OpenRouter") && label.Text.Contains("OpenAI") &&
                label.Text.Contains(Payload.RoutedMini) && review.Controls.OfType<PictureBox>().Any() &&
                TextRenderer.MeasureText(label.Text,label.Font,new Size(label.Width,1000),TextFormatFlags.WordBreak).Height<=label.Height,
                "router host, upstream and model fit the locked image preview");
            await Choose("Cancel");
            Smoke.Check(fake.Calls==start && !screen.Checked,"router image declined");
            screen.Checked=true;
            Submit("synthetic image");
            await Choose("Send text and screenshot once");
            await Until(()=>!busy,"router answer");
            Smoke.Check(fake.Calls==start+1 && fake.Body.Contains(Payload.RoutedMini) && fake.Body.Contains("image_url") &&
                output.Text=="Local test","approved image uses OpenRouter");
            fake.Commands=new[]{"/mark 20 20"};
            Submit("synthetic action");
            await Choose("Send text once");
            await Choose("Cancel");
            Smoke.Check(fake.Calls==start+2 && !fake.Body.Contains("image_url") && marker==null && state.Text=="Declined",
                "router text approval never implies screen or action consent");
            Submit("/mark 25 25");
            await Choose("Cancel");
            Smoke.Check(fake.Calls==start+2,"local slash command bypasses OpenRouter");
            Page(connection);
            models.SelectedIndex=1;
            Smoke.Check(models.Text=="openai/gpt-6.3-astra" && key.Text==Fake.RouterMarker,"select Astra within OpenRouter");
            Page(ask);
            screen.Checked=true;
            Submit("synthetic routed Astra image");
            await Until(()=>review!=null && review.Visible,"routed Astra review");
            var heading=review.Controls.OfType<Label>().Single(l=>l.Text.Contains("openrouter.ai"));
            Smoke.Check(!providers.Enabled && !models.Enabled && heading.Text.Contains("openai/gpt-6.3-astra") &&
                heading.Text.Contains("→ OpenAI") && review.Controls.OfType<PictureBox>().Any() &&
                TextRenderer.MeasureText(heading.Text,heading.Font,new Size(heading.Width,1000),TextFormatFlags.WordBreak).Height<=heading.Height,
                "locked OpenRouter Astra image preview fits");
            await Choose("Cancel");
            Smoke.Check(fake.Calls==start+2 && !screen.Checked,"declined Astra image stays local");
            Submit("synthetic routed Astra action");
            await Choose("Send text once");
            await Choose("Cancel");
            Smoke.Check(fake.Calls==start+3 && fake.Body.Contains("openai/gpt-6.3-astra") &&
                !fake.Body.Contains("image_url") && marker==null && state.Text=="Declined",
                "OpenRouter Astra text approval excludes image and action");
            Page(connection);
            providers.SelectedIndex=0;
            Smoke.Check(key.TextLength==0 && !key.CanUndo && models.Items.Count==2 && models.Text==Payload.Mini,
                "switch back clears router key and restores direct choices");
        }
        internal async Task Exercise(Fake fake) {
            Smoke.Check(Desktop.Released(),"no blocking keys or buttons at start");
            Smoke.Check(emergency && Visible && !speak.Checked,"visible panel, stop registered, speech off");
            Smoke.Check(models.Text=="gpt-4o-mini" && models.Items.Count==2 && models.DropDownStyle==ComboBoxStyle.DropDownList,"fixed choices and mini default");
            key.Text=Fake.DirectMarker;
            Submit("synthetic question");
            await Until(()=>review!=null && review.Visible,"direct preview");
            Smoke.Check(!providers.Enabled && review.Controls.OfType<Label>().Any(l=>l.Text.Contains("OpenAI (api.openai.com)") &&
                l.Text.Contains(Payload.Mini)),"direct destination and model locked for review");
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
            await ExerciseRouter(fake);
        }
    }
}
#endif

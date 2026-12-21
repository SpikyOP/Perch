using System;
using System.Drawing;
using System.Linq;
using System.Net.Http;
using System.Speech.Recognition;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace Perch {
    internal sealed partial class App : Form {
        readonly Gate gate=new Gate();
        readonly Panel ask=new Panel(), history=new Panel(), connection=new Panel();
        readonly Label state;
        readonly TextBox draft,output,key;
        readonly ListBox log;
        readonly Button go,mic,pause;
        readonly CheckBox screen,speak,continueTask;
        readonly ComboBox monitors,providers,models;
        readonly Voice voice=new Voice();
        readonly HttpMessageHandler local;
        void Silence() {try {voice.Dispose();} catch(Exception) {Status("Could not close speech output");}}
        CancellationTokenSource current;
        SpeechRecognitionEngine listener;
        Review review;
        Marker marker;
        bool busy,paused,emergency,summon,closing;
        int taskNumber;
        const string Help="Try  /mark 500 300  or  /screen  locally.\r\n\r\nUse /click X Y, /move X Y, /key tab or /type hello for reviewed input.\r\n\r\nFor a model question, add a session key in Connect. Each request needs approval.";

        public App(HttpMessageHandler fake=null) {
            local=fake;
            Text="Perch   •   Desktop assistant";
            Style.Theme(this,410,540);
            StartPosition=FormStartPosition.Manual;
            var area=Screen.PrimaryScreen.WorkingArea;
            Location=new Point(Math.Max(0,area.Right-Width-24),Math.Max(0,area.Bottom-Height-24));
            AutoScroll=true;
            if(Height>area.Height) Height=area.Height;
            var brand=Style.Label(this,"PERCH",16,8,100,40,Style.Mint);
            brand.Font=new Font("Segoe UI",20,FontStyle.Bold,GraphicsUnit.Pixel);
            Style.Button(this,"Ask",137,12,68,delegate {Page(ask);});
            Style.Button(this,"Activity",211,12,86,delegate {Page(history);});
            Style.Button(this,"Connect",303,12,91,delegate {Page(connection);});
            state=Style.Label(this,"Ready",16,53,380,40,Style.Muted);
            foreach(var panel in new[]{ask,history,connection}) Style.Put(this,panel,16,98,378,351);
            output=Style.Box(ask,0,0,378,118,true);output.Text=Help;
            monitors=Style.Put(ask,new ComboBox {DropDownStyle=ComboBoxStyle.DropDownList},0,128,190,28);
            monitors.Items.AddRange(Display.List());monitors.SelectedIndex=0;
            monitors.DropDown+=delegate {
                var old=(Display)monitors.SelectedItem;
                monitors.Items.Clear();monitors.Items.AddRange(Display.List());
                monitors.SelectedIndex=Math.Max(0,monitors.Items.Cast<Display>().ToList().FindIndex(d=>d.Name==old.Name));
            };
            speak=Style.Put(ask,new CheckBox {Text="Speak replies locally"},200,123,178,32);
            speak.CheckedChanged+=delegate {if(!speak.Checked) Silence();};
            Style.Label(ask,"REQUEST    /    Up to 5 lines    /    Ctrl + Enter",0,158,378,32,Style.Muted);
            draft=Style.Box(ask,0,193,378,65,false);draft.MaxLength=4000;
            draft.KeyDown+=(o,e)=>{if(e.Control && e.KeyCode==Keys.Enter) {e.SuppressKeyPress=true;go.PerformClick();}};
            screen=Style.Put(ask,new CheckBox {Text="Screen once"},0,262,125,35);
            continueTask=Style.Put(ask,new CheckBox {Text="Model task · 3 rounds / 5 min"},128,262,250,35);
            mic=Style.Button(ask,"Dictate",0,309,112,Dictate);
            go=Style.Button(ask,"Review request",120,309,258,Run,Style.Mint);
            Style.Label(history,"SESSION ACTIVITY    /    newest first",0,0,378,34,Style.Muted);
            log=Style.Put(history,new ListBox {BackColor=Style.Panel,ForeColor=Style.Text,BorderStyle=BorderStyle.None,
                HorizontalScrollbar=true,IntegralHeight=false},0,40,378,250);
            Style.Button(history,"Clear history",0,309,148,delegate {log.Items.Clear();});
            Style.Label(connection,"Provider",0,0,104,36,Style.Mint);
            providers=Style.Put(connection,new ComboBox {DropDownStyle=ComboBoxStyle.DropDownList},108,6,270,28);
            providers.Items.AddRange(new object[]{Service.Direct,Service.Router});
            Style.Label(connection,"Model",0,40,104,36,Style.Mint);
            models=Style.Put(connection,new ComboBox {DropDownStyle=ComboBoxStyle.DropDownList},108,46,270,28);
            var keyLabel=Style.Label(connection,"",0,82,378,30,Style.Muted);
            key=Style.Put(connection,new TextBox {UseSystemPasswordChar=true,BackColor=Style.Panel,ForeColor=Style.Text,
                BorderStyle=BorderStyle.FixedSingle,MaxLength=512},0,116,378,32);
            Style.Button(connection,"Forget key",0,155,130,delegate {ForgetKey();});
            var destination=Style.Label(connection,"",0,195,378,150,Style.Muted);
            providers.SelectedIndexChanged+=delegate {
                ForgetKey();
                var service=(Service)providers.SelectedItem;
                models.Items.Clear();
                models.Items.AddRange(service.Models);
                models.SelectedIndex=0;
                keyLabel.Text=service.Name+" API key   •   this session only";
                destination.Text="Destination: "+service.Endpoint.Host+
                    (service==Service.Router?"\nOpenRouter forwards approved content to OpenAI.":"\nApproved requests go directly to OpenAI.")+
                    "\nUsage may be billed. Switching providers clears the key. Check each prompt and optional image before sending. Audio stays local.";
            };
            providers.SelectedIndex=0;
            pause=Style.Button(this,"Pause",16,460,180,Pause);
            Style.Button(this,"Stop",204,460,190,delegate {Stop(false);},Style.Red);
            Style.Label(this,"Ctrl + Alt + F10   Show      /      Ctrl + Alt + F9   Stop",16,499,380,34,Style.Muted);
            Page(ask);
        }
        void ForgetKey() {key.Clear();key.ClearUndo();}
        void Page(Panel page) {
            ask.Visible=page==ask;connection.Visible=page==connection;history.Visible=page==history;
            if(page==ask) draft.Focus();
        }
        protected override void OnShown(EventArgs e) {
            base.OnShown(e);
            emergency=Desktop.RegisterHotKey(Handle,1,0x4003,120);
            summon=Desktop.RegisterHotKey(Handle,2,0x4003,121);
            Status(!emergency?"Stop shortcut unavailable. Input disabled.":!summon?"Show shortcut unavailable.":"Ready   •   Local commands available");
        }
        protected override void WndProc(ref Message m) {
            if(m.Msg==0x007E && rounds!=null) {
                Stop(false);Status("Display changed   •   Task cancelled");
            }
            if(m.Msg==0x312) {
                if(m.WParam.ToInt32()==1) Stop(false);
                else if(review!=null) review.Activate();
                else {if(busy && !Visible) Stop(false); RestorePanel();}
                return;
            }
            base.WndProc(ref m);
        }
        protected override void OnFormClosing(FormClosingEventArgs e) {
            closing=true;Stop(false);
            if(emergency) Desktop.UnregisterHotKey(Handle,1);
            if(summon) Desktop.UnregisterHotKey(Handle,2);
            base.OnFormClosing(e);
        }
        void RestorePanel() {if(!closing) {Show(); WindowState=FormWindowState.Normal;Activate();}}
        void Status(string text) {
            activity=text;
            state.Text=text;
            if(rounds!=null) {
                RefreshProgress();
                text="R"+rounds.Number+" • "+text;
            }
            log.Items.Insert(0,DateTime.Now.ToString("HH:mm:ss")+"   #"+taskNumber+"   "+text);
            if(log.Items.Count>200) log.Items.RemoveAt(200);
        }
        void Busy(bool value) {
            busy=value;go.Enabled=mic.Enabled=draft.Enabled=monitors.Enabled=providers.Enabled=models.Enabled=continueTask.Enabled=screen.Enabled=key.Enabled=!value && !paused;
            pause.Text=paused?"Resume":"Pause";
        }
        void HideMarker() {if(marker!=null) {marker.Close();marker.Dispose();marker=null;}}
        void ReleaseSpeech() {
            if(listener==null) return;
            var old=listener;listener=null;
            try {old.RecognizeAsyncCancel();} catch(InvalidOperationException) {}
            old.Dispose();
        }
        void Stop(bool hold) {
            gate.Begin();
            if(current!=null) current.Cancel();
            if(review!=null) review.DialogResult=DialogResult.Cancel;
            Silence();ReleaseSpeech(); HideMarker();
            rounds=null;
            paused=hold;Busy(current!=null);screen.Checked=continueTask.Checked=false;
            if(!closing) {
                RestorePanel();
                Status(hold?"Paused   •   Pending work discarded":"Stopped   •   Pending approvals cleared");
            }
        }
        void Pause(object sender,EventArgs e) {
            if(!paused) Stop(true);
            else {paused=false;Busy(false);Status("Ready   •   No work resumed");}
        }
        bool Confirm(string title,string details,string action,Bitmap preview=null) {
            using(var dialog=new Review(title,details,action,preview)) return ShowReview(dialog);
        }
        void Dictate(object sender,EventArgs e) {
            if(busy || paused) return;
            Silence();taskNumber++;int ticket=gate.Begin();Busy(true);
            try {
                listener=new SpeechRecognitionEngine();
                listener.LoadGrammar(new DictationGrammar());
                listener.SetInputToDefaultAudioDevice();
                listener.RecognizeCompleted+=(o,args)=>{
                    if(closing || !gate.Current(ticket)) return;
                    BeginInvoke((Action)delegate {
                        if(!gate.Current(ticket)) return;
                        if(args.Error==null && !args.Cancelled && args.Result!=null) {
                            draft.AppendText((draft.TextLength>0?" ":"")+args.Result.Text);
                            Status("Transcript ready   •   Check before review");
                        } else Status("No speech recognized");
                        ReleaseSpeech();Busy(false);
                    });
                };
                Status("Listening locally   •   Speak one phrase");
                listener.RecognizeAsync(RecognizeMode.Single);
            } catch(Exception) {ReleaseSpeech();Busy(false);Status("Check microphone and desktop speech language");}
        }
        async Task<Bitmap> Screenshot(Display display,CancellationToken token) {
            Status("Capturing selected display locally");Hide();
            try {await Task.Delay(400,token);return Desktop.Capture(display);}
            finally {RestorePanel();}
        }
        async void Run(object sender,EventArgs e) {
            if(busy || paused) return;
            string prompt=draft.Text;
            Silence();
            var display=(Display)monitors.SelectedItem;
            Size size=display.Bounds.Size;
            Request request;
            try {request=Request.Read(prompt,size,screen.Checked);}
            catch(FormatException ex) {output.Text=ex.Message;Status("Check request");return;}
            taskNumber++;gate.Begin();Busy(true);Page(ask);HideMarker();
            bool extended=continueTask.Checked && (request.Route==Route.Screen || request.Route==Route.Text);
            screen.Checked=continueTask.Checked=false;
            using(var watch=new System.Windows.Forms.Timer {Interval=100})
            using(var source=new CancellationTokenSource()) {
                current=source;var token=source.Token;
                try {
                    if(extended) {
                        rounds=new Rounds(prompt,display);
                        source.CancelAfter(Rounds.Budget);
                        watch.Tick+=Watch;
                        watch.Start();
                    }
                    await Execute(request,prompt,display,token);
                } catch(OperationCanceledException) {
                    if(!token.IsCancellationRequested) Status("Request timed out");
                    else if(rounds!=null) Status("Time limit reached   •   Task cancelled");
                }
                catch(HttpRequestException) {if(!token.IsCancellationRequested) Status("Connection failed. Check network.");}
                catch(Exception ex) {
                    if(!token.IsCancellationRequested) {
                        Status("Task halted");
                        output.Text=ex.GetType()==typeof(InvalidOperationException)
                            ? ex.Message : "Could not complete this task. Check input and Windows permissions.";
                    }
                } finally {
                    watch.Stop();
                    if(current==source) {
                        if(rounds!=null) {
                            if(!rounds.AnswerOnly) Silence();
                            HideMarker();
                            state.Text=activity+"\n"+rounds.Dispatched+" inputs dispatched   •   Outcomes unverified";
                        }
                        gate.Begin();rounds=null;current=null;Busy(false);RestorePanel();
                    }
                }
            }
        }
        static string Summary(Step[] steps) {return String.Join("\r\n",steps.Select((s,i)=>(i+1)+". "+s.Description));}
        async Task<bool> Perform(Step step,Display display,int ticket,CancellationToken token,string prefix) {
            display.Verify();
            if(step.Annotation) {
                if(!Confirm("Show annotation for 5 seconds?",prefix+step.Description,"Show marker")) {token.ThrowIfCancellationRequested();Status("Declined");return false;}
                if(rounds!=null) rounds.MonitorInput();
                marker=new Marker(step,display);marker.Show();Status("Showing marker");
                await Task.Delay(5000,token);HideMarker();if(rounds!=null) rounds.AllowReview();Status("Marker cleared");return true;
            }
            if(!emergency) throw new InvalidOperationException("Emergency shortcut unavailable. Input disabled.");
            if(!step.Pointer && !Confirm("Select a keyboard target",prefix+step.Description+
                "\n\nAfter clicking Select, focus the destination field within 4 seconds. A second review follows.","Select target")) {
                token.ThrowIfCancellationRequested();Status("Declined");return false;
            }
            Status("Identifying target for "+step.Kind);Hide();
            IntPtr hwnd;string identity;
            try {
                if(step.Pointer) {
                    if(rounds!=null) rounds.MonitorInput();
                    await Task.Delay(400,token);
                    if(rounds!=null) rounds.AllowReview();
                }
                else using(var timer=new Countdown(step,display)) {
                    for(int remaining=4;remaining>0;remaining--) {
                        timer.UpdateTime(remaining,true);
                        if(remaining==4) timer.Show();
                        await Task.Delay(1000,token);
                    }
                }
                Guard(token);
                hwnd=Desktop.Target(step,display);identity=Desktop.Identity(hwnd,rounds!=null);
                if(rounds!=null) rounds.Pin(hwnd,identity);
            } finally {RestorePanel();}
            Status("Review required   •   One action");
            if(!Confirm("Approve one action? It may submit, change or delete data.\nMove the mouse or press a key during the 3 s delay to cancel.",
                prefix+step.Description+"\n\nTarget window\n"+identity+"\n\nCheck the field, recipients and contents. Approve only if you authorize any submission. Ctrl + Alt + F9 stops pending work.",
                "Approve once   /   3 s delay")) {token.ThrowIfCancellationRequested();Status("Action declined");return false;}
            token.ThrowIfCancellationRequested();
            gate.Approve(ticket);
            uint stamp=Desktop.LastInput();
            Status("Armed   •   Any input cancels");Hide();
            try {
                if(!step.Pointer) Desktop.SetForegroundWindow(hwnd);
                using(var timer=new Countdown(step,display)) {
                    for(int i=0;i<30;i++) {
                        if(i%10==0) timer.UpdateTime(3-i/10,false);
                        if(i==0) timer.Show();
                        await Task.Delay(100,token);
                        if(rounds!=null && Desktop.Target(step,display)!=hwnd)
                            throw new InvalidOperationException("Target changed during countdown.");
                        if(Desktop.LastInput()!=stamp) {Status("User interruption   •   Cancelled");return false;}
                    }
                }
                Guard(token);
                Desktop.Dispatch(step,display,gate,ticket,hwnd,identity,stamp,rounds);
                Status("Dispatched "+step.Kind+"   •   Verify result");return true;
            } finally {RestorePanel();}
        }
    }

    internal static class Program {
        [STAThread] static void Main() {
            Desktop.SetProcessDPIAware();
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new App());
        }
    }
}

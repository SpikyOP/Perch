using System;
using System.Drawing;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace Perch {
    internal sealed partial class App {
        Rounds rounds;
        string activity;
        void RefreshProgress() {
            if(rounds==null) return;
            state.Text=rounds.Progress+"\n"+activity;
            if(review!=null && review.Progress!=null) review.Progress.Text=rounds.Progress;
        }
        void Watch(object sender,EventArgs e) {
            if(rounds==null || current==null) return;
            string reason=null;
            try {
                if(current.IsCancellationRequested) reason="Task time limit reached.";
                else {rounds.Check();RefreshProgress();}
            } catch(Exception ex) {
                reason=ex is InvalidOperationException?ex.Message:"Could not verify target. Task cancelled.";
            }
            if(reason!=null) {Stop(false);Status(reason);}
        }
        void Guard(CancellationToken token) {
            token.ThrowIfCancellationRequested();
            if(rounds!=null) rounds.Check();
        }
        bool ShowReview(Review dialog) {
            if(rounds!=null) {
                rounds.AllowReview();
                dialog.ControlsForTask(()=>Stop(true),rounds.Progress);
            }
            review=dialog;
            try {
                bool ok=dialog.ShowDialog(this)==DialogResult.OK;
                if(current!=null) Guard(current.Token);
                return ok;
            } finally {review=null;}
        }

        async Task<Reply> Plan(Service service,string model,string prompt,Display display,bool include,CancellationToken token) {
            Guard(token);
            byte[] png=null;
            if(rounds!=null) rounds.MonitorInput();
            using(var b=include?await Screenshot(display,token):null) {
                Guard(token);
                Status("Waiting for transmission consent");
                string route=service.Name+" ("+service.Endpoint.Host+")"+(service==Service.Router?" → OpenAI":"");
                if(!Confirm(route+"   /   "+model+"\n"+(include?"Text + "+display:"Text only")+"   •   Includes dimensions. May incur charges.",prompt,include?"Send text and screenshot once":"Send text once",b)) {
                    Status("Cancelled   •   Nothing sent this round");return null;
                }
                if(rounds!=null) rounds.MonitorInput();
                if(b!=null) {
                    Status("Encoding approved screenshot");
                    png=await Task.Run(()=>Desktop.Encode(b),token);
                }
            }
            Guard(token);
            Status((include?"Sending text and screen to ":"Sending text to ")+service.Name);
            Consent consent=include?Consent.TextAndScreen:Consent.Text;
            var reply=await Provider.Ask(service,key.Text.Trim(),model,prompt,display.Bounds.Size,png,consent,token,local,rounds!=null);
            Guard(token);
            if(rounds!=null) {
                rounds.AllowReview();
                rounds.Accept(reply);
            }
            output.Text=reply.Answer.Replace("\r\n","\n").Replace("\n","\r\n");
            if(speak.Checked) {
                try {voice.Read(reply.Answer);}
                catch(Exception) {
                    Silence();Status("Local speech unavailable");
                    if(rounds!=null) return null;
                }
            }
            return reply;
        }

        async Task Execute(Request request,string prompt,Display display,CancellationToken token) {
            if(request.Route==Route.Preview) {
                using(var b=await Screenshot(display,token))
                    Confirm("Local preview only   /   Hover to read pixel coordinates",display.ToString()+"\nNothing will be transmitted.","Done",b);
                Guard(token);Status("Local preview closed");return;
            }
            bool include=request.Route==Route.Screen;
            var service=(Service)providers.SelectedItem;
            string model=(string)models.SelectedItem;
            string observation=null;
            do {
                Guard(token);
                Step[] steps;
                if(request.Route==Route.Local) {
                    steps=request.Steps;
                    output.Text="Local plan\r\n"+Summary(steps);
                } else {
                    if(!service.Accepts(model) || !service.MatchesKey(key.Text.Trim())) {
                        Page(connection);Status("Check the "+service.Name+" key and model");return;
                    }
                    if(rounds!=null) prompt=rounds.Next(observation);
                    var reply=await Plan(service,model,prompt,display,include,token);
                    if(reply==null) return;
                    steps=reply.Steps;
                    if(steps.Length==0) {Status(reply.Blocked?"Uncertain   •   Task cancelled":"Answer received   •   Outcome not verified");return;}
                }
                if(steps.Length>1 && !Confirm("Review plan   /   "+display+"\nEach step requires a separate decision. Check results before continuing.",
                    Summary(steps),"Start reviews")) {Status("Plan declined");return;}
                for(int i=0;i<steps.Length;i++) {
                    Guard(token);
                    string prefix="Step "+(i+1)+"/"+steps.Length+"   •   "+display+"\n";
                    Status("Step "+(i+1)+" of "+steps.Length+"   •   "+steps[i].Kind);
                    if(!await Perform(steps[i],display,gate.Begin(),token,prefix)) return;
                    if(rounds!=null) rounds.Record(steps[i]);
                    Guard(token);
                    if(rounds!=null) {
                        if(!steps[i].Annotation && i+1<steps.Length &&
                            !Confirm("Input dispatched   /   Verify the effect yourself",prefix+steps[i].Description+
                                "\n\nCancel if the result is missing, unexpected or unclear.","I checked   /   Next review")) {
                            Status("Unverified result   •   Task cancelled");return;
                        }
                    }
                }
                Guard(token);
                if(rounds==null) {Status("Finished "+steps.Length+" steps   •   Verify results");return;}
                if(!rounds.More || rounds.Number==Rounds.Limit) {
                    Status((rounds.More?"Round limit":"Plan ended")+"   •   Outcomes unverified");return;
                }
                Status("Check the result before another round");
                using(var dialog=new Review("Round "+rounds.Number+" ended   /   Outcomes unverified\nContinue only if the result matches your intent.",
                    Summary(steps),"Review next request",null,true)) {
                    if(!ShowReview(dialog)) {Status("Stopped at checkpoint");return;}
                    observation=dialog.Observation.Text;
                    include=dialog.FreshImage.Checked;
                }
                Silence();
            } while(rounds!=null);
        }
    }
}

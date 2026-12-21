#if SMOKE
using System;
using System.Linq;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace Perch {
    internal sealed partial class App {
        void StartRounds(Fake fake,params string[] commands) {
            fake.Commands=commands;fake.Phase="more";
            continueTask.Checked=true;
            Submit("continue sample");
        }
        async Task Checkpoint() {
            await Until(()=>review!=null && review.Visible && review.Observation!=null,"checkpoint");
        }
        async Task ExerciseRounds(Fake f) {
            int start=f.Calls;
            StartRounds(f,"/move 181 201");
            await Until(()=>review!=null && review.Visible,"initial task");
            Smoke.Check(review.Progress.Text.Contains("Round 1/3") && !continueTask.Checked,"visible round budget, single-use opt-in");
            await Choose("Pause");
            Smoke.Check(paused && !busy && rounds==null && f.Calls==start,"pause cancels open transmission");
            pause.PerformClick();
            await Task.Delay(200);
            Smoke.Check(!busy && !paused && f.Calls==start,"no task replay after resume");
            StartRounds(f,"/move 181 201");
            await Until(()=>review!=null && review.Visible,"deadline dialog");
            current.CancelAfter(100);
            await Until(()=>!busy,"deadline cancellation");
            Smoke.Check(review==null && f.Calls==start && state.Text.Contains("time limit"),"deadline closes modal review");
            StartRounds(f,"/move 181 201");
            await Until(()=>review!=null && review.Visible,"display dialog");
            PostMessage(Handle,0x007E,IntPtr.Zero,IntPtr.Zero);
            await Until(()=>!busy,"display notification");
            Smoke.Check(review==null && state.Text.Contains("Display changed") && f.Calls==start,"display change message stops review before send");
            StartRounds(f,"/move 181 201");
            await Until(()=>review!=null && review.Visible,"task emergency dialog");
            PostMessage(Handle,0x312,(IntPtr)1,IntPtr.Zero);
            await Until(()=>!busy,"emergency task cancellation");
            Smoke.Check(review==null && state.Text.Contains("Stopped") && f.Calls==start,"emergency stop cancels task before send");
            f.Hold=true;
            StartRounds(f,"/move 181 201");
            await Choose("Send text once");
            await Until(()=>f.Calls==start+1,"held fake");
            mouse_event(1,0,0,0,UIntPtr.Zero);
            await Until(()=>!busy,"provider interrupted");
            Smoke.Check(state.Text.Contains("interruption") && review==null,"new input cancels in-flight planning");
            f.Hold=false;

            StartRounds(f,"/move 181 201");
            await Choose("Send text once");
            await Choose("Approve once");
            await Checkpoint();
            Smoke.Check(!review.FreshImage.Checked && !review.Controls.OfType<Button>().Single(b=>b.Text=="Review next request").Enabled &&
                rounds.Dispatched==1 && f.Calls==start+2,"checkpoint requires observation and grants no transmission");
            review.Observation.Text="sample observed";review.FreshImage.Checked=true;
            await Choose("Review next request");
            await Until(()=>review!=null && review.Visible && review.Controls.OfType<PictureBox>().Any(),"fresh preview");
            Smoke.Check(review.Controls.OfType<TextBox>().Any(t=>t.Text.Contains("sample observed") && t.Text.Contains("unverified")),
                "follow-up preview includes observation and dispatch caveat");
            await Choose("Cancel");
            Smoke.Check(!busy && f.Calls==start+2,"cancel second round before transmission");

            StartRounds(f,"/move 190 200","/move 191 201");
            await Choose("Send text once");
            for(int i=0;i<3;i++) {
                await Choose("Start reviews");
                await Choose("Approve once");
                await Choose("I checked");
                await Choose("Approve once");
                if(i==2) break;
                await Checkpoint();
                Smoke.Check(rounds.Number==i+1 && rounds.Dispatched==(i+1)*2 && !review.FreshImage.Checked,"round "+(i+1)+" checked before advancing");
                review.Observation.Text="checked round "+(i+1);
                review.FreshImage.Checked=i==0;
                f.Commands=new[]{"/move "+(192+2*i)+" 202","/move "+(193+2*i)+" 203"};
                await Choose("Review next request");
                await Choose(i==0?"Send text and screenshot once":"Send text once");
                await Until(()=>f.Calls==start+4+i && review!=null && review.Visible,"next plan");
                Smoke.Check(f.Body.Contains("gpt-6.3-astra") && f.Body.Contains("checked round "+(i+1)) &&
                    f.Body.Contains("image_url")== (i==0),"fresh approval scope round "+(i+2));
            }
            await Until(()=>!busy,"round cap");
            Smoke.Check(state.Text.Contains("Round limit") && state.Text.Contains("6 inputs dispatched") &&
                state.Text.Contains("unverified") && f.Calls==start+5 && Cursor.Position==new System.Drawing.Point(195,203),
                "six guarded moves, three rounds, no automatic fourth call or success claim");
            StartRounds(f,"/move 197 203");
            await Choose("Send text once");await Choose("Approve once");
            await Checkpoint();
            review.Observation.Text="sample";
            await Choose("Review next request");await Choose("Send text once");
            await Until(()=>!busy,"repeated plan rejected");
            Smoke.Check(output.Text.Contains("Repeated action") && f.Calls==start+7 && review==null,"repeated round rejected before new action");
            StartRounds(f,"/move 198 203");
            await Choose("Send text once");await Choose("Approve once");
            await Checkpoint();
            PostMessage(Smoke.Target,0x8009,IntPtr.Zero,IntPtr.Zero);
            await Until(()=>!busy,"target change");
            Smoke.Check(state.Text.Contains("Target changed") && f.Calls==start+8 && review==null,"changed target cancels checkpoint");
        }
    }
}
#endif

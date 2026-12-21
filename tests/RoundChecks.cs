using System;
using System.Drawing;
using System.Threading;

namespace Perch {
    internal static partial class Tests {
        static Reply RoundCall(Fake f,string model=Payload.Astra) {
            return Provider.Ask(Service.Direct,Fake.DirectMarker,model,"goal",size,null,Consent.Text,CancellationToken.None,f,true).GetAwaiter().GetResult();
        }
        static void RoundChecks() {
            var screen=Display.List()[0];
            var f=new Fake {Phase="more"};
            var more=RoundCall(f);
            Check(more.More && !more.Blocked && f.Body.Contains("phase") && f.Body.Contains(Payload.Astra),"Astra multi-round policy and phase");
            var end=RoundCall(new Fake {Phase="last",Commands=new string[0]},Payload.Mini);
            Check(!end.More && !end.Blocked && end.Steps.Length==0,"mini terminal answer");
            Check(RoundCall(new Fake {Phase="blocked",Commands=new string[0]}).Blocked,"ambiguous task blocked");
            Reject<InvalidOperationException>(()=>RoundCall(new Fake()),"requires phase in task mode");
            Reject<InvalidOperationException>(()=>RoundCall(new Fake {Phase="retry"}),"reject retry");
            Reject<InvalidOperationException>(()=>RoundCall(new Fake {Phase="more",Commands=new string[0]}),"no empty continuation");
            Reject<InvalidOperationException>(()=>RoundCall(new Fake {Phase="blocked"}),"no commands when blocked");
            Reject<InvalidOperationException>(()=>Ask(new Fake {Phase="more"},true,null),"ordinary mode rejects continuation");
            var task=new Rounds("goal",screen);
            Check(task.Next(null).StartsWith("Round 1 of 3") && task.Number==1,"first planning round");
            var first=new Reply {More=true,Steps=new[]{Parse("/type private"),Parse("/move 1 1")}};
            task.Accept(first);
            Reject<InvalidOperationException>(()=>task.Next("early"),"no advance before dispatch");
            Reject<InvalidOperationException>(()=>task.Record(first.Steps[1]),"no out of sequence dispatch record");
            foreach(var step in first.Steps) task.Record(step);
            Check(task.Dispatched==2,"count actual dispatches");
            Reject<InvalidOperationException>(()=>task.Next(" "),"no implicit observation");
            string next=task.Next("observed sample");
            Check(next.Contains("goal") && next.Contains("observed sample") && next.Contains("unverified") &&
                !next.Contains("private"),"reviewable context omits typed payload");
            Reject<InvalidOperationException>(()=>task.Accept(new Reply {Steps=new[]{Parse("/move 2 3"),Parse("/move 01 1")}}),"reject entire replay plan including normalized coordinates");
            var repeated=new Rounds("test",screen);repeated.Next(null);
            Reject<InvalidOperationException>(()=>repeated.Accept(new Reply {Steps=new[]{Parse("/key enter"),Parse("/key enter")}}),"duplicates within a plan");
            var budget=new Rounds("bounded",screen);
            for(int n=0;n<3;n++) {
                budget.Next("checked");
                var steps=new Step[5];
                for(int i=0;i<5;i++) steps[i]=Parse("/move "+(10*n+i)+" 3");
                budget.Accept(new Reply {Steps=steps,More=true});
                foreach(var step in steps) budget.Record(step);
            }
            Check(budget.Number==3 && budget.Dispatched==15,"three rounds with five steps each");
            Reject<InvalidOperationException>(()=>budget.Next("checked"),"no fourth request");
            var done=new Rounds("done",screen);done.Next(null);done.Accept(end);
            Reject<InvalidOperationException>(()=>done.Next("checked"),"terminal round cannot restart");
            TimeSpan elapsed=TimeSpan.FromSeconds(299);
            var timed=new Rounds("deadline",screen,()=>elapsed);
            timed.Next(null);
            Check(timed.Remaining==TimeSpan.FromSeconds(1),"shared monotonic time budget");
            elapsed=TimeSpan.FromMinutes(5);
            Reject<InvalidOperationException>(()=>timed.Accept(more),"reject late response at deadline");
            var changed=new Rounds("changed",new Display("missing",Rectangle.Empty,Rectangle.Empty));
            Reject<InvalidOperationException>(()=>changed.Next(null),"display mismatch aborts before round");
            var target=new Rounds("target",screen);
            target.Pin((IntPtr)1,"sample");
            Reject<InvalidOperationException>(()=>target.Pin((IntPtr)2,"sample"),"target handle changed");
            Reject<InvalidOperationException>(()=>target.Pin((IntPtr)1,"other"),"target identity changed");
            Reject<InvalidOperationException>(()=>target.Pin(IntPtr.Zero,""),"missing target");
        }
    }
}

using System;
using System.Collections.Generic;
using System.Diagnostics;

namespace Perch {
    // One instance per opt-in task. Never restore this state from a previous run.
    internal sealed class Rounds {
        public const int Limit=3;
        public static readonly TimeSpan Budget=TimeSpan.FromMinutes(5);
        readonly Stopwatch clock=Stopwatch.StartNew();
        readonly Func<TimeSpan> elapsed;
        readonly Display display;
        readonly string goal;
        readonly HashSet<string> seen=new HashSet<string>();
        readonly List<string> history=new List<string>();
        IntPtr target;
        string identity;
        uint? quiet;
        Step[] pending;
        int index;
        public int Number {get;private set;}
        public int Dispatched {get;private set;}
        public bool More {get;private set;}
        public bool AnswerOnly {get{return pending!=null && pending.Length==0;}}
        public TimeSpan Remaining {get{return Budget-elapsed();}}
        public string Progress {
            get {return String.Format("Round {0}/{1}  •  {2} inputs dispatched  •  {3:mm\\:ss} left",
                Number,Limit,Dispatched,Remaining>TimeSpan.Zero?Remaining:TimeSpan.Zero);}
        }
        public Rounds(string request,Display selected,Func<TimeSpan> time=null) {
            goal=request;display=selected;elapsed=time??(()=>clock.Elapsed);
        }
        public void Pin(IntPtr handle,string title) {
            if(handle==IntPtr.Zero || String.IsNullOrWhiteSpace(title) ||
                (target!=IntPtr.Zero && (target!=handle || identity!=title)))
                throw new InvalidOperationException("Target changed or ambiguous. Task cancelled.");
            target=handle;identity=title;
        }
        public void MonitorInput() {quiet=Desktop.LastInput();}
        public void AllowReview() {Check();quiet=null;}
        public void Check() {
            if(Remaining<=TimeSpan.Zero) throw new InvalidOperationException("Task time limit reached.");
            display.Verify();
            if(target!=IntPtr.Zero) Pin(target,Desktop.Identity(target,true));
            if(quiet.HasValue && quiet.Value!=Desktop.LastInput())
                throw new InvalidOperationException("User interruption. Remaining work cancelled.");
        }
        public string Next(string observation) {
            Check();
            if(Number>=Limit || (Number>0 && (!More || pending==null || index!=pending.Length ||
                String.IsNullOrWhiteSpace(observation) || observation.Length>500)))
                throw new InvalidOperationException("No authorized next round.");
            if(Number>0) history.Add("User observation: "+observation);
            Number++;pending=null;index=0;More=false;
            return "Round "+Number+" of "+Limit+". Original request:\n"+goal+
                "\n\nPrior activity (dispatch is not proof of success):\n"+
                (history.Count==0?"None":String.Join("\n",history))+
                "\nPlan only new steps. Never repeat prior actions. If uncertain, stop.";
        }
        public void Accept(Reply reply) {
            Check();
            if(Number==0 || pending!=null || reply.Steps.Length>5 || (reply.More && reply.Steps.Length==0))
                throw new InvalidOperationException("Ambiguous round.");
            foreach(var step in reply.Steps) {
                string id=step.Pointer?step.Description:step.Kind+" "+step.Value;
                if(!seen.Add(id)) throw new InvalidOperationException("Repeated action. Plan cancelled before execution.");
            }
            pending=reply.Steps;More=reply.More;
        }
        public void Record(Step action) {
            if(pending==null || index>=pending.Length || pending[index]!=action)
                throw new InvalidOperationException("Unexpected step.");
            index++;
            if(!action.Annotation) Dispatched++;
            string description=action.Kind=="type"?"TYPE (contents omitted)":action.Description;
            history.Add(Number+"."+index+" "+description+(action.Annotation?" shown":" dispatched, unverified"));
        }
    }
}

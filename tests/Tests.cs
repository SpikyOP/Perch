using System;
using System.Drawing;
using System.Web.Script.Serialization;
using System.Collections.Generic;
using System.Windows.Forms;

namespace Perch {
    internal static partial class Tests {
        static Size size=new Size(1920,1080);
        static int count;
        static void Check(bool valid,string label) {
            if(!valid) throw new Exception(label);
            count++;Console.WriteLine("PASS "+label);
        }
        static void Reject<T>(Action run,string label) where T:Exception {
            try {run();} catch(T) {Check(true,label);return;}
            throw new Exception("Accepted "+label);
        }
        static Step Parse(string command) {return Step.Parse(command,size);}
        static string Response(string command,string reason="stop") {
            var j=new JavaScriptSerializer();
            var content=j.Serialize(new {answer="Plan",commands=command==""?new string[0]:new[]{command}});
            return j.Serialize(new {choices=new[]{new {finish_reason=reason,message=new {content=content}}}});
        }
        [STAThread] static void Main() {
            Check(Request.Read("/screen",size,true).Route==Route.Preview,"preview stays local");
            Check(Request.Read(" /type hello",size,true).Route==Route.Local,"slash input never uses screen transmission");
            Check(Request.Read("hello",size,false).Route==Route.Text,"text route");
            Check(Request.Read("hello",size,true).Route==Route.Screen,"image route requires opt-in");
            Reject<FormatException>(()=>Request.Read("/unknown",size,true),"never forward unknown command");
            Reject<FormatException>(()=>Request.Read(" ",size,false),"empty request");
            Reject<FormatException>(()=>Request.Read(new string('x',4001),size,false),"large request");
            Check(Parse("/click 1919 1079").Y==1079,"last primary pixel");
            Check(Parse("/mark 0 0").Pointer,"origin");
            Check(Parse("/type hé llø").Value=="hé llø","preserve Unicode and spaces");
            int i=0;
            foreach(string bad in new[]{null,"","click","/shell dir","/key alt+f4","/key enter\n","/click -1 1","/click 1920 1",
                "/move 0 1080","/mark 0 0 0","/click 1 2\n/key enter","/click 999999999999 0","/type  ","/type a\0b",
                "/type a\r\nb","/type \u202etest","/type \ud800","/type "+new string('a',161)})
                Reject<FormatException>(()=>Parse(bad),"invalid command "+(++i));
            Check(Desktop.InputSize==40,"x64 INPUT layout");
            Check(Desktop.EventCount(Parse("/type xyz"),size)==6,"unicode down/up pairs");
            Check(Desktop.EventCount(Parse("/click 5 5"),size)==3,"move, down, up");
            Check(Desktop.EventCount(Parse("/move 5 5"),size)==1,"single move");
            Check(Desktop.EventCount(Parse("/key ctrl+s"),size)==4,"modifier pairs");
            Check(Desktop.EventCount(Parse("/key tab"),size)==2,"tab pair");
            Reject<InvalidOperationException>(()=>Desktop.EventCount(Parse("/mark 5 5"),size),"marker cannot inject");
            var g=new Gate();int t=g.Begin();
            Check(!g.Consume(t,true,true),"no approval");
            t=g.Begin();g.Approve(t);g.Begin();g.Approve(t);
            Check(!g.Consume(t,true,true),"stale approval after stop");
            t=g.Begin();g.Approve(t);
            Check(!g.Consume(t,false,true),"target mismatch");
            t=g.Begin();g.Approve(t);
            Check(!g.Consume(t,true,false),"user interruption");
            t=g.Begin();g.Approve(t);
            Check(g.Consume(t,true,true) && !g.Consume(t,true,true),"single use approval");
            Reject<InvalidOperationException>(()=>Payload.Build(Payload.Mini,"test",size,null,Consent.None),"no text consent");
            Reject<InvalidOperationException>(()=>Payload.Build(Payload.Mini,"test",size,new byte[3],Consent.None),"no image consent");
            var text=Payload.Build(Payload.Mini,"quote \"\n",size,null,Consent.Text);
            Check(!text.Contains("image_url") && text.Contains("quote \\\"\\n"),"escaped text only");
            using(var b=new Bitmap(10,10)) {
                byte[] bytes=Desktop.Encode(b);
                Check(bytes[0]==137 && Payload.Build(Payload.Mini,"test",size,bytes,Consent.TextAndScreen).Contains(Convert.ToBase64String(bytes)),"synthetic PNG payload");
            }
            Check(Reply.Read(Response(""),size).Steps.Length==0,"answer only");
            Check(Reply.Read(Response("/key enter"),size).Steps[0].Value=="enter","proposal parsed");
            Reject<FormatException>(()=>Reply.Read(Response("/key enter","length"),size),"truncated completion");
            Reject<FormatException>(()=>Reply.Read(Response("/exec bad"),size),"unsupported proposal");
            Reject<FormatException>(()=>Reply.Read(Response("/click 1 1\n/type bad"),size),"multiple proposals");
            Extensions();
            ModelChecks();
            RoundChecks();
            using(var app=new App())
            using(var dialog=new Review("Review","test","Approve",null))
            using(var marker=new Marker(Parse("/mark 10 10"),Display.List()[0])) {
                Check(app.TopMost && !app.Visible,"construct hidden assistant");
                Check(dialog.CancelButton!=null && dialog.AcceptButton==null,"review has no default approval");
                Check(marker.TopMost && !marker.Visible,"construct hidden marker");
            }
            Console.WriteLine(count+" checks passed.");
        }
    }
}

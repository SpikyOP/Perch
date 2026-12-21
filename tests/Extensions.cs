using System;
using System.Drawing;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Speech.Synthesis;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;

namespace Perch {
    internal sealed class Fake : HttpMessageHandler {
        // Inert markers for checking which bearer value reaches this in-memory handler.
        public const string DirectMarker="offline-direct", RouterMarker="sk-or-offline";
        public bool Routed;
        public int Calls;
        public string Body,Raw;
        public string Phase {get;set;}
        public bool Hold {get;set;}
        public CancellationTokenSource CancelOnSend;
        public string[] Commands=new[]{"/arrow 1 1 8 8","/key tab"};
        public HttpStatusCode Code=HttpStatusCode.OK;
        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage req,CancellationToken token) {
            Calls++;
            string expected=Routed?"https://openrouter.ai/api/v1/chat/completions":"https://api.openai.com/v1/chat/completions";
            var auth=req.Headers.Authorization;
            if(auth==null || auth.Scheme!="Bearer" || auth.Parameter!=(Routed?RouterMarker:DirectMarker))
                throw new Exception("Unexpected bearer routing");
            if(req.Method!=HttpMethod.Post || req.RequestUri.AbsoluteUri!=expected ||
                req.Content.Headers.ContentType.MediaType!="application/json") throw new Exception("Unexpected route or media type");
            Body=await req.Content.ReadAsStringAsync();
            if(Body.Contains(DirectMarker) || Body.Contains(RouterMarker)) throw new Exception("Bearer leaked into body");
            if(Hold) await Task.Delay(30000,token);
            if(CancelOnSend!=null) {
                CancelOnSend.Cancel();
                token.ThrowIfCancellationRequested();
            }
            if(Raw!=null) return new HttpResponseMessage(Code) {Content=new StringContent(Raw)};
            var j=new JavaScriptSerializer();
            var content=Phase==null?j.Serialize(new {answer="Local test",commands=Commands}):
                j.Serialize(new {answer="Local plan",commands=Commands,phase=Phase});
            return new HttpResponseMessage(Code) {Content=new StringContent(j.Serialize(new {
                choices=new[]{new {finish_reason="stop",message=new {content=content}}}}))};
        }
    }
    internal static partial class Tests {
        static Reply Ask(Fake fake,bool consent,byte[] png,CancellationToken token=default(CancellationToken)) {
            Consent scope=consent?(png==null?Consent.Text:Consent.TextAndScreen):Consent.None;
            return Provider.Ask(Service.Direct,Fake.DirectMarker,Payload.Mini,"test",size,png,scope,token,fake).GetAwaiter().GetResult();
        }
        static void Extensions() {
            Check(!Desktop.BlocksDispatch(179) && Desktop.BlocksDispatch(17) && Desktop.BlocksDispatch(1) &&
                Desktop.BlocksDispatch(65),"latched media transport exempt, modifier, mouse and letters protected");
            var steps=Request.Read("/mark 1 2\r\n/key tab\n/type ok",size,false).Steps;
            Check(steps.Length==3 && steps[2].Value=="ok","ordered local plan");
            string five="/key tab\n/key tab\n/key tab\n/key tab\n/key tab";
            Check(Request.Read(five,size,false).Steps.Length==5,"five steps allowed");
            Reject<FormatException>(()=>Request.Read(five+"\n/key tab",size,false),"sixth step blocked");
            Reject<FormatException>(()=>Request.Read("/key tab\n/unknown x",size,false),"invalid tail rejects whole plan");
            var left=new Display("left",new Rectangle(-1920,-200,1920,1080),new Rectangle(-1920,-200,3840,1280));
            Check(left.Global(1919,0)==new Point(-1,-200),"negative monitor origin");
            Check(left.Absolute(0,0)==new Point(8,25),"virtual origin maps to first pixel center");
            var right=new Display("right",new Rectangle(0,0,1920,1080),left.Virtual);
            Check(right.Absolute(0,0)==new Point(32776,10265),"offset virtual pixel");
            Reject<InvalidOperationException>(()=>left.Verify(),"removed display fails closed");
            Display.List()[0].Verify();
            Check(true,"actual primary layout matches snapshot");
            Reject<FormatException>(()=>Parse("/box 1 3 1 4"),"zero width");
            Reject<FormatException>(()=>Parse("/arrow 1 3 1 3"),"zero length");
            Reject<FormatException>(()=>Parse("/arrow 0 0 1920 3"),"out of bounds endpoint");
            using(var b=new Bitmap(100,100))
            using(var g=Graphics.FromImage(b)) {
                Marker.Draw(g,Parse("/box 80 80 10 10"));
                Check(b.GetPixel(10,45).A>0 && b.GetPixel(45,45).A==0,"reversed box outline");
                Marker.Draw(g,Parse("/arrow 10 10 80 80"));
                Check(b.GetPixel(45,45).A>0,"arrow shaft rendered");
                var f=new Fake();byte[] png=Desktop.Encode(b);
                var reply=Ask(f,true,png);
                Check(f.Calls==1 && f.Body.Contains(Convert.ToBase64String(png)) && reply.Steps.Length==2 &&
                    reply.Steps[0].Kind=="arrow","fake provider image and plan roundtrip");
            }
            var blocked=new Fake();
            Reject<InvalidOperationException>(()=>Ask(blocked,false,new byte[1]),"fake denied consent");
            Reject<OperationCanceledException>(()=>Ask(blocked,true,null,new CancellationToken(true)),"fake pre-cancelled");
            Check(blocked.Calls==0,"no transport without consent or after stop");
            Reject<InvalidOperationException>(()=>Ask(new Fake {Commands=(five+"\n/key tab").Split('\n')},true,null),"oversized remote plan");
            Reject<InvalidOperationException>(()=>Ask(new Fake {Code=HttpStatusCode.BadRequest},true,null),"provider failure");
            var textOnly=new Fake {Commands=new string[0]};
            Check(Ask(textOnly,true,null).Steps.Length==0 && !textOnly.Body.Contains("image_url"),"text-only fake");
            using(var synth=new SpeechSynthesizer())
            using(var stream=new MemoryStream()) {
                synth.SetOutputToWaveStream(stream);
                synth.Speak(Voice.Plain("Perch test <break>"));
                synth.SetOutputToNull();
                Check(stream.Length>1000 && stream.GetBuffer()[0]==82,"local plain text synthesis to memory");
            }
        }
    }
}

using System;
using System.Drawing;
using System.Net;
using System.Threading;
using System.Web.Script.Serialization;
using Json=System.Collections.Generic.Dictionary<string,object>;

namespace Perch {
    internal static partial class Tests {
        static Reply Send(Fake fake,string model,Consent scope,byte[] png=null,CancellationToken token=default(CancellationToken)) {
            fake.Routed=model.StartsWith("openai/",StringComparison.Ordinal);
            return Provider.Ask(fake.Routed?Service.Router:Service.Direct,fake.Routed?Fake.RouterMarker:Fake.DirectMarker,model,"Line 1\n\"test\"",size,png,scope,token,fake).GetAwaiter().GetResult();
        }
        static void Shape(string model,byte[] png) {
            bool mini=model=="gpt-4o-mini";
            var f=new Fake();
            var r=Send(f,model,png==null?Consent.Text:Consent.TextAndScreen,png);
            string label=model+(png==null?" text":" PNG");
            var body=(Json)new JavaScriptSerializer().DeserializeObject(f.Body);
            Check(f.Calls==1 && (string)body["model"]==model && body.Count==(mini || f.Routed?3:2) &&
                (!mini || (string)((Json)body["response_format"])["type"]=="json_object"),label+" model and fields");
            if(f.Routed) {
                var route=(Json)body["provider"];
                var only=(object[])route["only"];
                Check(route.Count==2 && only.Length==1 && (string)only[0]=="openai" && !(bool)route["allow_fallbacks"],
                    label+" upstream restricted to OpenAI");
            }
            var messages=(object[])body["messages"];
            var policy=(Json)messages[0];var user=(Json)messages[1];
            var parts=(object[])user["content"];var text=(Json)parts[0];
            Check(messages.Length==2 && policy.Count==2 && (string)policy["role"]=="system" &&
                ((string)policy["content"]).Contains("commands") && user.Count==2 && (string)user["role"]=="user" &&
                parts.Length==(png==null?1:2) && text.Count==2 && (string)text["type"]=="text" &&
                (string)text["text"]=="Line 1\n\"test\"",label+" messages and prompt");
            if(png!=null) {
                var part=(Json)parts[1];var image=(Json)part["image_url"];
                Check(part.Count==2 && (string)part["type"]=="image_url" && image.Count==(mini?2:1) &&
                    (string)image["url"]=="data:image/png;base64,"+Convert.ToBase64String(png) &&
                    (!mini || (string)image["detail"]=="high"),label+" exact inline image");
            }
            Check(r.Answer=="Local test" && r.Steps.Length==2 && r.Steps[1].Kind=="key",label+" parsed plan");
        }
        static void RoutingChecks() {
            var blocked=new Fake();
            foreach(var service in new[]{Service.Direct,Service.Router}) {
                bool routed=service==Service.Router;
                string model=routed?Payload.RoutedMini:Payload.Mini;
                string marker=routed?Fake.RouterMarker:Fake.DirectMarker;
                string other=routed?Fake.DirectMarker:Fake.RouterMarker;
                Action<string,string> attempt=(key,id)=>Provider.Ask(service,key,id,"test",size,null,Consent.Text,
                    CancellationToken.None,blocked).GetAwaiter().GetResult();
                Reject<InvalidOperationException>(()=>attempt(null,model),service+" missing key");
                Reject<InvalidOperationException>(()=>attempt(other,model),service+" wrong provider key");
                Reject<InvalidOperationException>(()=>attempt(marker+"\r\n",model),service+" invalid header text");
                Reject<InvalidOperationException>(()=>attempt(marker,routed?Payload.Astra:Payload.RoutedMini),service+" mismatched model");
                if(!routed) Reject<InvalidOperationException>(()=>attempt(marker,Payload.RoutedAstra),"direct endpoint rejects routed Astra");
                var f=new Fake {Routed=routed,Phase="more"};
                var result=Provider.Ask(service,marker,model,"test",size,null,Consent.Text,CancellationToken.None,f,true).GetAwaiter().GetResult();
                Check(result.More && f.Calls==1 && f.Body.Contains(model),service+" task routing");
                var billing=new Fake {Code=HttpStatusCode.PaymentRequired,Raw="sensitive provider detail"};
                try { Send(billing,model,Consent.Text);throw new Exception("Accepted payment error"); }
                catch(InvalidOperationException ex) {
                    Check(ex.Message.Contains("402") && ex.Message.Contains(service.Name) &&
                        !ex.Message.Contains(billing.Raw) && !ex.Message.Contains(marker),service+" sanitized error");
                }
                var mixed=Response("/key enter").Insert(1,"\"error\":{\"message\":\"blocked\"},");
                Reject<InvalidOperationException>(()=>Send(new Fake {Raw=mixed},model,Consent.Text),service+" reject error with choices");
                Reject<InvalidOperationException>(()=>Send(new Fake {Code=HttpStatusCode.Redirect},model,Consent.Text),service+" reject redirect");
            }
            var astra=new Fake {Routed=true,Phase="more"};
            var answer=Provider.Ask(Service.Router,Fake.RouterMarker,Payload.RoutedAstra,"goal",size,null,Consent.Text,
                CancellationToken.None,astra,true).GetAwaiter().GetResult();
            Check(answer.More && astra.Calls==1 && astra.Body.Contains("openai/gpt-6.3-astra") &&
                astra.Body.Contains("phase"),"OpenRouter Astra task routing");
            Check(blocked.Calls==0,"invalid credentials and model pairs never reach transport");
        }
        static void ModelChecks() {
            byte[] png;
            using(var bitmap=new Bitmap(3,4)) png=Desktop.Encode(bitmap);
            foreach(string model in new[]{"gpt-4o-mini","gpt-6.3-astra","openai/gpt-4o-mini","openai/gpt-6.3-astra"}) {
                Shape(model,null);Shape(model,png);
                var blocked=new Fake();
                Reject<InvalidOperationException>(()=>Send(blocked,model,Consent.None),model+" denied text");
                Reject<InvalidOperationException>(()=>Send(blocked,model,Consent.Text,png),model+" text approval cannot send image");
                Reject<InvalidOperationException>(()=>Send(blocked,model,Consent.TextAndScreen),model+" missing reviewed image");
                Reject<OperationCanceledException>(()=>Send(blocked,model,Consent.Text,null,new CancellationToken(true)),model+" cancelled before send");
                Check(blocked.Calls==0,model+" no blocked requests reached handler");
                using(var source=new CancellationTokenSource()) {
                    var f=new Fake {CancelOnSend=source};
                    Reject<OperationCanceledException>(()=>Send(f,model,Consent.Text,null,source.Token),model+" in-flight cancellation");
                    Check(f.Calls==1,model+" cancellation no retry");
                }
                var error=new Fake {Code=HttpStatusCode.Forbidden};
                Reject<InvalidOperationException>(()=>Send(error,model,Consent.Text),model+" access error");
                Check(error.Calls==1,model+" no fallback on error");
                Reject<InvalidOperationException>(()=>Send(new Fake {Raw="invalid"},model,Consent.Text),model+" malformed reply");
                Reject<InvalidOperationException>(()=>Send(new Fake {Raw=Response("/key tab","length")},model,Consent.Text),model+" incomplete reply");
                Reject<InvalidOperationException>(()=>Send(new Fake {Commands=new[]{"/key tab","/bad now"}},model,Consent.Text),model+" invalid plan");
            }
            RoutingChecks();
            var unknown=new Fake();
            Reject<InvalidOperationException>(()=>Send(unknown,"other",Consent.Text),"unknown model rejected");
            Check(unknown.Calls==0,"unknown model stays offline");
        }
    }
}

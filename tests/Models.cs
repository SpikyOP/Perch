using System;
using System.Drawing;
using System.Net;
using System.Threading;
using System.Web.Script.Serialization;
using Json=System.Collections.Generic.Dictionary<string,object>;

namespace Perch {
    internal static partial class Tests {
        static Reply Send(Fake fake,string model,Consent scope,byte[] png=null,CancellationToken token=default(CancellationToken)) {
            return Provider.Ask(null,model,"Line 1\n\"test\"",size,png,scope,token,fake).GetAwaiter().GetResult();
        }
        static void Shape(string model,byte[] png) {
            bool mini=model=="gpt-4o-mini";
            var f=new Fake();
            var r=Send(f,model,png==null?Consent.Text:Consent.TextAndScreen,png);
            string label=model+(png==null?" text":" PNG");
            var body=(Json)new JavaScriptSerializer().DeserializeObject(f.Body);
            Check(f.Calls==1 && (string)body["model"]==model && body.Count==(mini?3:2) &&
                (!mini || (string)((Json)body["response_format"])["type"]=="json_object"),label+" model and fields");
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
        static void ModelChecks() {
            byte[] png;
            using(var bitmap=new Bitmap(3,4)) png=Desktop.Encode(bitmap);
            foreach(string model in new[]{"gpt-4o-mini","gpt-6.3-astra"}) {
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
            var unknown=new Fake();
            Reject<InvalidOperationException>(()=>Send(unknown,"other",Consent.Text),"unknown model rejected");
            Check(unknown.Calls==0,"unknown model stays offline");
        }
    }
}

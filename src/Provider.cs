using System;
using System.Drawing;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace Perch {
    internal static class Provider {
        public const string Endpoint="https://api.openai.com/v1/chat/completions";
        public static async Task<Reply> Ask(string key,string model,string prompt,Size size,byte[] png,Consent consent,CancellationToken token,HttpMessageHandler local=null,bool rounds=false) {
            if(local==null && String.IsNullOrWhiteSpace(key)) throw new InvalidOperationException("Session key required.");
            token.ThrowIfCancellationRequested();
            string body=await Task.Run(()=>Payload.Build(model,prompt,size,png,consent,rounds),token).ConfigureAwait(false);
            token.ThrowIfCancellationRequested();
            using(var client=new HttpClient(local??new HttpClientHandler {AllowAutoRedirect=false,UseCookies=false,UseDefaultCredentials=false},local==null))
            using(var request=new HttpRequestMessage(HttpMethod.Post,Endpoint)) {
                client.Timeout=TimeSpan.FromSeconds(60);
                client.MaxResponseContentBufferSize=1000000;
                if(local==null) request.Headers.Authorization=new AuthenticationHeaderValue("Bearer",key);
                request.Content=new StringContent(body,Encoding.UTF8,"application/json");
                using(var response=await client.SendAsync(request,token).ConfigureAwait(false)) {
                    token.ThrowIfCancellationRequested();
                    if(!response.IsSuccessStatusCode) throw new InvalidOperationException("Provider returned HTTP "+(int)response.StatusCode+". Check access, model and quota.");
                    string raw=await response.Content.ReadAsStringAsync().ConfigureAwait(false);
                    token.ThrowIfCancellationRequested();
                    try { return Reply.Read(raw,size,rounds); }
                    catch(Exception) {throw new InvalidOperationException("Invalid or incomplete response. No new action taken.");}
                }
            }
        }
    }
}

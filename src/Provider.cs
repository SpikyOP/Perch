using System;
using System.Drawing;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace Perch {
    // Only these two fixed destinations can receive a bearer header.
    internal sealed class Service {
        public static readonly Service Direct=new Service("OpenAI","https://api.openai.com/v1/chat/completions");
        public static readonly Service Router=new Service("OpenRouter","https://openrouter.ai/api/v1/chat/completions");
        public readonly string Name;
        public readonly Uri Endpoint;
        Service(string name,string url) {Name=name;Endpoint=new Uri(url);}
        public override string ToString() {return Name;}
        public string[] Models {
            get {return this==Direct?new[]{Payload.Mini,Payload.Astra}:new[]{Payload.RoutedMini,Payload.RoutedAstra};}
        }
        public bool Accepts(string model) {return Array.IndexOf(Models,model)>=0;}
        public bool MatchesKey(string key) {
            if(String.IsNullOrWhiteSpace(key)) return false;
            foreach(char c in key) if(c<=32 || c>=127) return false;
            return key.StartsWith("sk-or-",StringComparison.OrdinalIgnoreCase)==(this==Router);
        }
    }

    internal static class Provider {
        public static async Task<Reply> Ask(Service service,string key,string model,string prompt,Size size,byte[] png,Consent consent,CancellationToken token,HttpMessageHandler local=null,bool rounds=false) {
            if(service==null || !service.Accepts(model)) throw new InvalidOperationException("Unsupported provider and model.");
            if(!service.MatchesKey(key)) throw new InvalidOperationException("Enter a matching "+service.Name+" key in Connect.");
            token.ThrowIfCancellationRequested();
            string body=await Task.Run(()=>Payload.Build(model,prompt,size,png,consent,rounds),token).ConfigureAwait(false);
            token.ThrowIfCancellationRequested();
            using(var client=new HttpClient(local??new HttpClientHandler {AllowAutoRedirect=false,UseCookies=false,UseDefaultCredentials=false},local==null))
            using(var request=new HttpRequestMessage(HttpMethod.Post,service.Endpoint)) {
                client.Timeout=TimeSpan.FromSeconds(60);
                client.MaxResponseContentBufferSize=1000000;
                request.Headers.Authorization=new AuthenticationHeaderValue("Bearer",key);
                request.Content=new StringContent(body,Encoding.UTF8,"application/json");
                using(var response=await client.SendAsync(request,token).ConfigureAwait(false)) {
                    token.ThrowIfCancellationRequested();
                    if(!response.IsSuccessStatusCode) throw new InvalidOperationException(service.Name+" returned HTTP "+(int)response.StatusCode+". Check access, model and quota.");
                    string raw=await response.Content.ReadAsStringAsync().ConfigureAwait(false);
                    token.ThrowIfCancellationRequested();
                    try { return Reply.Read(raw,size,rounds); }
                    catch(Exception) {throw new InvalidOperationException("Invalid or incomplete response. No new action taken.");}
                }
            }
        }
    }
}

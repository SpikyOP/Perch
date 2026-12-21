using System;
using System.Speech.Synthesis;

namespace Perch {
    internal sealed class Voice : IDisposable {
        SpeechSynthesizer engine;
#if SMOKE
        internal readonly System.IO.MemoryStream Buffer=new System.IO.MemoryStream();
#endif
        public static Prompt Plain(string answer) {
            return new Prompt(answer,SynthesisTextFormat.Text);
        }
        public void Read(string answer) {
            Dispose();
            engine=new SpeechSynthesizer();
#if SMOKE
            engine.SetOutputToWaveStream(Buffer);
#else
            engine.SetOutputToDefaultAudioDevice();
#endif
            engine.SpeakAsync(Plain(answer));
        }
        public void Dispose() {
            if(engine==null) return;
            var old=engine;engine=null;
            try {old.SpeakAsyncCancelAll();} finally {old.Dispose();}
        }
    }
}

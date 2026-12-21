using System;
using System.Drawing;
using System.Windows.Forms;

namespace Perch {
    internal static class Style {
        public static Color Ink=Color.FromArgb(19,23,34), Panel=Color.FromArgb(36,43,59),
            Text=Color.FromArgb(238,242,249), Mint=Color.FromArgb(112,235,199), Muted=Color.FromArgb(177,192,214),
            Red=Color.FromArgb(255,139,142);
        public static void Theme(Form f,int w,int h) {
            f.Font=new Font("Segoe UI",14,GraphicsUnit.Pixel); f.BackColor=Ink; f.ForeColor=Text;
            f.AutoScaleMode=AutoScaleMode.None;
            f.ClientSize=new Size(w,h);
            f.FormBorderStyle=FormBorderStyle.FixedSingle; f.MaximizeBox=false; f.TopMost=true;
        }
        public static T Put<T>(Control parent,T c,int x,int y,int w,int h) where T:Control {
            c.SetBounds(x,y,w,h);parent.Controls.Add(c);return c;
        }
        public static Label Label(Control parent,string name,int x,int y,int w,int h,Color color) {
            return Put(parent,new Label {Text=name,ForeColor=color,UseMnemonic=false,TextAlign=ContentAlignment.MiddleLeft},x,y,w,h);
        }
        public static Button Button(Control parent,string name,int x,int y,int w,EventHandler action,Color? accent=null) {
            var b=Put(parent,new Button {Text=name,BackColor=accent??Panel,ForeColor=accent.HasValue?Ink:Text,
                FlatStyle=FlatStyle.Flat,Cursor=Cursors.Hand,UseMnemonic=false},x,y,w,35);
            b.FlatAppearance.BorderSize=0; b.Click+=action;return b;
        }
        public static TextBox Box(Control parent,int x,int y,int w,int h,bool read) {
            return Put(parent,new TextBox {BackColor=Panel,ForeColor=Text,Multiline=true,ReadOnly=read,
                ScrollBars=ScrollBars.Vertical,BorderStyle=BorderStyle.None},x,y,w,h);
        }
    }

    internal sealed class Review : Form {
        public TextBox Observation;
        public CheckBox FreshImage;
        public Label Progress;
        public Review(string heading,string details,string confirm,Bitmap preview,bool checkpoint=false) {
            Text="Perch   /   Review"; StartPosition=FormStartPosition.CenterScreen;
            int height=checkpoint?470:preview==null?352:Math.Min(700,Screen.PrimaryScreen.WorkingArea.Height-60);
            Style.Theme(this,560,height);
            MinimizeBox=false;
            Style.Label(this,heading,18,10,526,54,Style.Mint);
            var box=Style.Box(this,18,70,524,preview==null?205:124,true);
            box.Text=details.Replace("\r\n","\n").Replace("\n","\r\n");
            if(preview!=null) {
                var photo=Style.Put(this,new PictureBox {Image=preview,SizeMode=PictureBoxSizeMode.Zoom,BackColor=Color.Black},18,204,524,height-270);
                photo.Cursor=Cursors.Cross;
                photo.MouseMove+=(o,e)=>{
                    double scale=Math.Min((double)photo.Width/preview.Width,(double)photo.Height/preview.Height);
                    int x=(int)((e.X-photo.Width/2.0)/scale+preview.Width/2.0);
                    int y=(int)((e.Y-photo.Height/2.0)/scale+preview.Height/2.0);
                    Text="Perch   /   Review   •   "+x+", "+y;
                };
            }
            var cancel=Style.Button(this,"Cancel",18,height-52,110,delegate {DialogResult=DialogResult.Cancel;});
            CancelButton=cancel; ActiveControl=cancel;
            var accept=Style.Button(this,confirm,266,height-52,276,delegate {DialogResult=DialogResult.OK;},Style.Mint);
            if(checkpoint) {
                Style.Label(this,"If you checked the result, describe it below. Cancel if uncertain.",18,277,525,30,Style.Muted);
                Observation=Style.Box(this,18,312,524,56,false);
                Observation.MaxLength=500;
                FreshImage=Style.Put(this,new CheckBox {Text="Preview a fresh screenshot for the next round"},18,373,520,32);
                accept.Enabled=false;
                Observation.TextChanged+=delegate {accept.Enabled=!String.IsNullOrWhiteSpace(Observation.Text);};
            }
        }
        public void ControlsForTask(Action pause,string progress) {
            Style.Button(this,"Pause",136,ClientSize.Height-52,120,delegate {pause();});
            int bottom=ClientSize.Height;
            ClientSize=new Size(ClientSize.Width,bottom+36);
            Progress=Style.Label(this,progress,18,bottom-1,520,32,Style.Mint);
        }
    }
}

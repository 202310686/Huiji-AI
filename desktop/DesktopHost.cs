using System;
using System.IO;
using System.Text;
using System.Net;
using System.Net.Sockets;
using System.Diagnostics;
using System.Drawing;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Security.Cryptography;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal static class Program {
    internal static string Root = AppDomain.CurrentDomain.BaseDirectory;
    internal static bool Smoke;
    internal static string TestReport;
    internal static EventWaitHandle ActivateSignal;
    [STAThread] static int Main(string[] args) {
        Smoke=Array.IndexOf(args,"--smoke")>=0;
        string runtime=Path.Combine(Root,"desktop","runtime");Directory.CreateDirectory(runtime);
        TestReport=Path.Combine(runtime,Smoke?"native-smoke.json":"native-last-session.json");
        string key;
        using(var sha=SHA256.Create())key=BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(Root.ToLowerInvariant()))).Replace("-","").Substring(0,20);
        string name="Local\\HuiJiV01_"+key+(Smoke?"_smoke":"");
        bool created;
        using(var mutex=new Mutex(true,name,out created)) {
            if(!created) {
                try {using(var ev=EventWaitHandle.OpenExisting(name+"_activate"))ev.Set();}catch{}
                return 0;
            }
            ActivateSignal=new EventWaitHandle(false,EventResetMode.AutoReset,name+"_activate");
            Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
            try {using(var form=new MeetingWindow())Application.Run(form);return MeetingWindow.Failed?1:0;}
            catch(Exception ex){File.WriteAllText(Path.Combine(runtime,"host-error.log"),ex.ToString(),Encoding.UTF8);if(!Smoke)MessageBox.Show("软件启动失败，请查看 desktop\\runtime\\host-error.log。\n"+ex.Message,"会记",MessageBoxButtons.OK,MessageBoxIcon.Error);return 1;}
            finally {ActivateSignal.Dispose();mutex.ReleaseMutex();}
        }
    }
}

internal sealed class MeetingWindow:Form {
    internal static bool Failed;
    readonly Label status=new Label();readonly WebView2 web=new WebView2();
    readonly string token=Guid.NewGuid().ToString("N");
    readonly string runtime=Path.Combine(Program.Root,"desktop","runtime");
    Process service;StreamWriter log;string origin;int port;bool ready,closing,testClosing;
    RegisteredWaitHandle activation;
    public MeetingWindow() {
        Text="会记 · 本地会议助手（内测版）";Width=1280;Height=900;MinimumSize=new Size(1024,720);StartPosition=FormStartPosition.CenterScreen;
        var icon=Path.Combine(Program.Root,"desktop","huiji.ico");if(File.Exists(icon))Icon=new Icon(icon);
        BackColor=Color.FromArgb(243,246,251);
        status.Dock=DockStyle.Fill;status.TextAlign=ContentAlignment.MiddleCenter;status.Font=new Font("Microsoft YaHei",13);status.ForeColor=Color.FromArgb(31,71,91);status.Text="正在启动本地会议服务…\n首次打开需要几秒钟";
        web.Dock=DockStyle.Fill;web.Visible=false;Controls.Add(web);Controls.Add(status);
        Shown+=async delegate {await StartApplication();};FormClosing+=OnClosing;
        activation=ThreadPool.RegisterWaitForSingleObject(Program.ActivateSignal,delegate(object state,bool timeout){if(!IsDisposed&&IsHandleCreated)BeginInvoke((Action)delegate{if(WindowState==FormWindowState.Minimized)WindowState=FormWindowState.Normal;Show();Activate();});},null,-1,false);
    }
    string Quote(string s){return "\""+s.Replace("\"","\\\"")+"\"";}
    bool LocalUrl(string value) {
        Uri uri;
        return Uri.TryCreate(value,UriKind.Absolute,out uri)&&uri.Scheme=="http"&&uri.Host=="127.0.0.1"&&uri.Port==port;
    }
    async Task<string> Control(string route,bool post) {
        return await DesktopControl.Call(origin,token,route,post,1500);
    }
    async Task StartApplication() {
        try {
            string python=Path.Combine(Program.Root,"env-qwen","Scripts","python.exe"),script=Path.Combine(Program.Root,"desktop_server.py");
            if(!File.Exists(python)||!File.Exists(script))throw new FileNotFoundException("现有Python运行环境不完整，请保留项目目录。");
            var listener=new TcpListener(IPAddress.Loopback,0);listener.Start();port=((IPEndPoint)listener.LocalEndpoint).Port;listener.Stop();origin="http://127.0.0.1:"+port;
            log=new StreamWriter(Path.Combine(runtime,"service-"+DateTime.Now.ToString("yyyyMMdd-HHmmss")+"-"+token.Substring(0,6)+".log"),false,Encoding.UTF8);log.AutoFlush=true;
            var start=new ProcessStartInfo(python,"-u "+Quote(script)+" --port "+port+" --parent "+Process.GetCurrentProcess().Id);
            start.WorkingDirectory=Program.Root;start.UseShellExecute=false;start.CreateNoWindow=true;start.RedirectStandardOutput=true;start.RedirectStandardError=true;start.StandardOutputEncoding=Encoding.UTF8;start.StandardErrorEncoding=Encoding.UTF8;
            start.EnvironmentVariables["HUIJI_INSTANCE_TOKEN"]=token;start.EnvironmentVariables["PYTHONUTF8"]="1";start.EnvironmentVariables["PYTHONIOENCODING"]="utf-8";
            service=new Process();service.StartInfo=start;
            service.OutputDataReceived+=LogLine;service.ErrorDataReceived+=LogLine;service.Start();service.BeginOutputReadLine();service.BeginErrorReadLine();
            WriteReport("starting",null);
            var deadline=DateTime.UtcNow.AddSeconds(120);
            while(DateTime.UtcNow<deadline) {
                if(closing)return;
                if(service.HasExited)throw new Exception("本地服务启动失败，退出码"+service.ExitCode+"。请查看desktop\\runtime中的服务日志。");
                try {var body=await Control("/desktop/health",false);if(body.Contains(token)&&body.Contains("huiji-desktop-v01")){ready=true;break;}}catch(WebException){}
                await Task.Delay(250);
            }
            if(!ready)throw new TimeoutException("本地服务启动超时，请查看日志或稍后重试。");
            status.Text="正在打开会议工作台…";
            var environment=await CoreWebView2Environment.CreateAsync(null,Path.Combine(Program.Root,"desktop",Program.Smoke?"web-profile-smoke":"web-profile"));
            await web.EnsureCoreWebView2Async(environment);
            web.CoreWebView2.Settings.IsStatusBarEnabled=false;
            web.CoreWebView2.Settings.AreDefaultContextMenusEnabled=false;
            web.CoreWebView2.NavigationStarting+=delegate(object sender,CoreWebView2NavigationStartingEventArgs e){if(e.Uri!="about:blank"&&!LocalUrl(e.Uri))e.Cancel=true;};
            web.CoreWebView2.NewWindowRequested+=delegate(object sender,CoreWebView2NewWindowRequestedEventArgs e){e.Handled=true;if(LocalUrl(e.Uri))web.CoreWebView2.Navigate(e.Uri);};
            web.CoreWebView2.PermissionRequested+=delegate(object sender,CoreWebView2PermissionRequestedEventArgs e){
                bool allow=false;
                if(LocalUrl(e.Uri)&&e.PermissionKind==CoreWebView2PermissionKind.Microphone&&!Program.Smoke)
                    allow=MessageBox.Show(this,"允许会记使用麦克风录音吗？\n录音仅由本机处理。","麦克风权限",MessageBoxButtons.YesNo,MessageBoxIcon.Question)==DialogResult.Yes;
                e.State=allow?CoreWebView2PermissionState.Allow:CoreWebView2PermissionState.Deny;
            };
            web.CoreWebView2.DownloadStarting+=delegate(object sender,CoreWebView2DownloadStartingEventArgs e){
                if(!LocalUrl(e.DownloadOperation.Uri)){e.Cancel=true;return;}
                using(var save=new SaveFileDialog()){save.FileName=Path.GetFileName(e.ResultFilePath);save.Title="保存会议文件";save.OverwritePrompt=true;
                    if(Program.Smoke||save.ShowDialog(this)!=DialogResult.OK){e.Cancel=true;return;}e.ResultFilePath=save.FileName;e.Handled=true;}
            };
            web.CoreWebView2.AddWebResourceRequestedFilter("*",CoreWebView2WebResourceContext.All);
            web.CoreWebView2.WebResourceRequested+=delegate(object sender,CoreWebView2WebResourceRequestedEventArgs e){
                Uri uri;if(Uri.TryCreate(e.Request.Uri,UriKind.Absolute,out uri)&&(uri.Scheme=="http"||uri.Scheme=="https")&&!LocalUrl(e.Request.Uri))
                    e.Response=environment.CreateWebResourceResponse(null,403,"Local content only","Content-Type: text/plain");
            };
            web.CoreWebView2.NavigationCompleted+=async delegate(object sender,CoreWebView2NavigationCompletedEventArgs e){
                if(!e.IsSuccess){status.Text="页面加载失败："+e.WebErrorStatus;status.Visible=true;WriteReport("page_failed",e.WebErrorStatus.ToString());return;}
                web.Visible=true;status.Visible=false;WriteReport("ready",null);
                if(Program.Smoke)await SmokeCapture();
            };
            web.CoreWebView2.Navigate(origin+"/");
        }catch(Exception ex){Failed=true;WriteReport("error",ex.ToString());status.Text="启动失败\n"+ex.Message;status.Visible=true;if(Program.Smoke){testClosing=true;Close();}}
    }
    void LogLine(object sender,DataReceivedEventArgs e){if(e.Data==null)return;lock(this){if(log!=null)try{log.WriteLine(e.Data);}catch(ObjectDisposedException){}}}
    void WriteReport(string state,string error){
        string json="{\"state\":\""+state+"\",\"port\":"+port+",\"host_pid\":"+Process.GetCurrentProcess().Id+",\"service_launcher_pid\":"+(service==null?0:service.Id)+",\"error\":"+(error==null?"null":"\""+error.Replace("\\","\\\\").Replace("\"","\\\"").Replace("\r"," ").Replace("\n"," ")+"\"")+"}";
        File.WriteAllText(Program.TestReport,json,Encoding.UTF8);
    }
    async Task SmokeCapture(){
        try {
            bool rendered=false;
            for(int i=0;i<150;i++){
                string value=await web.CoreWebView2.ExecuteScriptAsync("Boolean(document.body && document.body.innerText.includes('让会议留下清晰的记录'))");
                if(value=="true"){rendered=true;break;}await Task.Delay(200);
            }
            if(!rendered)throw new Exception("首页未在测试期限内渲染完成。");
            using(var file=File.Create(Path.Combine(runtime,"native-home.png")))await web.CoreWebView2.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,file);
            WriteReport("smoke_passed",null);
        }catch(Exception ex){Failed=true;WriteReport("smoke_failed",ex.ToString());}
        testClosing=true;Close();
    }
    async void OnClosing(object sender,FormClosingEventArgs e){
        File.AppendAllText(Path.Combine(runtime,"host-events.log"),DateTime.Now.ToString("s")+" close="+e.CloseReason+" smoke="+Program.Smoke+" ready="+ready+" testClosing="+testClosing+"\n");
        if(closing)return;
        e.Cancel=true;closing=true;Enabled=false;
        try {if(ready)await Control("/desktop/shutdown",true);}catch{}
        if(activation!=null)activation.Unregister(null);
        web.Dispose();if(log!=null){log.Dispose();log=null;}
        // Returning from Main ends the exact parent monitored by this service.
        BeginInvoke((Action)Close);
    }
}

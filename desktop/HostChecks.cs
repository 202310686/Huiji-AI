using System;
using System.Net;
using System.Net.Sockets;
using System.IO;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
internal static class HostChecks {
    static bool Check(bool body) {
        var listener=new TcpListener(IPAddress.Loopback,0);listener.Start();int port=((IPEndPoint)listener.LocalEndpoint).Port;
        Task.Run(delegate {try {using(var c=listener.AcceptTcpClient()){if(body){var data=Encoding.ASCII.GetBytes("HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n");c.GetStream().Write(data,0,data.Length);}Thread.Sleep(2000);}}catch{}});
        var call=DesktopControl.Call("http://127.0.0.1:"+port,"test","/",false,100);
        try {if(!call.Wait(700))return false;return false;}
        catch(AggregateException ex){var err=ex.GetBaseException() as WebException;return err!=null&&err.Status==WebExceptionStatus.Timeout;}
        finally {listener.Stop();}
    }
    static int Main(){bool headers=Check(false),body=Check(true);Console.WriteLine("{\"header_deadline\":"+headers.ToString().ToLower()+",\"body_deadline\":"+body.ToString().ToLower()+"}");return headers&&body?0:1;}
}

using System;
using System.IO;
using System.Net;
using System.Threading.Tasks;

internal static class DesktopControl {
    internal static async Task<string> Call(string origin,string token,string route,bool post,int timeout) {
        var request=(HttpWebRequest)WebRequest.Create(origin+route);request.Proxy=null;request.Timeout=timeout;request.ReadWriteTimeout=timeout;
        request.Headers["X-Desktop-Token"]=token;request.Method=post?"POST":"GET";if(post)request.ContentLength=0;
        var read=Read(request);
        if(await Task.WhenAny(read,Task.Delay(timeout))!=read) {
            request.Abort();
            ObserveFailure(read);
            throw new WebException("Local control request timed out.",WebExceptionStatus.Timeout);
        }
        return await read;
    }
    static void ObserveFailure(Task<string> read) {
        read.ContinueWith(delegate(Task<string> failed){var observed=failed.Exception;},TaskContinuationOptions.OnlyOnFaulted);
    }
    static async Task<string> Read(HttpWebRequest request) {
        using(var response=await request.GetResponseAsync())using(var reader=new StreamReader(response.GetResponseStream()))return await reader.ReadToEndAsync();
    }
}

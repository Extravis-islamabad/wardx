using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace Pamx
{
    /// <summary>
    /// Connecting to PAMX: the person agrees in the console in their browser, and this app gets
    /// tokens of its own. It never sees their password (Backend/docs/phase1/CONNECTED_APPS.md).
    /// </summary>
    public static class Connector
    {
        private static readonly TimeSpan Patience = TimeSpan.FromMinutes(5);

        public static string Base64Url(byte[] bytes)
        {
            return Convert.ToBase64String(bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_');
        }

        public static string Random(int length)
        {
            var bytes = new byte[length];
            using (var source = RandomNumberGenerator.Create()) source.GetBytes(bytes);
            return Base64Url(bytes);
        }

        public static string Challenge(string verifier)
        {
            using (var sha = SHA256.Create())
                return Base64Url(sha.ComputeHash(Encoding.ASCII.GetBytes(verifier)));
        }

        /// <param name="open">Opens the person's browser at an address.</param>
        public static async Task<Api> Connect(string server, Action<string> open, CancellationToken stop)
        {
            var verifier = Random(48);
            var state = Random(16);
            var listener = new TcpListener(IPAddress.Loopback, 0);
            listener.Start();
            try
            {
                var redirect = "http://127.0.0.1:" + ((IPEndPoint)listener.LocalEndpoint).Port + "/pamx";
                var asked = new Dictionary<string, string>
                {
                    { "kind", "desktop" },
                    { "name", "PAMX on " + Environment.MachineName },
                    { "challenge", Challenge(verifier) },
                    { "redirect", redirect },
                    { "state", state },
                };
                open(server + "/connect#" + Query(asked));
                var code = await WaitForCode(listener, state, stop);
                using (var http = Api.NewClient())
                {
                    var collected = new Dictionary<string, object> { { "code", code }, { "verifier", verifier } };
                    var tokens = await Api.Send(http, null, "POST", server + "/api/v1/auth/apps/token", collected);
                    return new Api(server, Json.Text(tokens, "access_token"), Json.Text(tokens, "refresh_token"));
                }
            }
            finally
            {
                listener.Stop();
            }
        }

        public static string Query(IDictionary<string, string> values)
        {
            var parts = new List<string>();
            foreach (var pair in values)
                parts.Add(Uri.EscapeDataString(pair.Key) + "=" + Uri.EscapeDataString(pair.Value));
            return string.Join("&", parts);
        }

        /// <summary>The console sends the browser here with the code. Anything else is ignored.</summary>
        private static async Task<string> WaitForCode(TcpListener listener, string state, CancellationToken stop)
        {
            using (var limit = CancellationTokenSource.CreateLinkedTokenSource(stop))
            {
                limit.CancelAfter(Patience);
                using (limit.Token.Register(listener.Stop))
                {
                    while (true)
                    {
                        TcpClient client;
                        try
                        {
                            client = await listener.AcceptTcpClientAsync();
                        }
                        catch (Exception)
                        {
                            if (stop.IsCancellationRequested) throw new OperationCanceledException();
                            throw new ApiException("PAMX was not connected in time. Try again.");
                        }
                        using (client)
                        {
                            var code = await Answer(client, state);
                            if (code != null) return code;
                        }
                    }
                }
            }
        }

        private static async Task<string> Answer(TcpClient client, string state)
        {
            try
            {
                client.ReceiveTimeout = client.SendTimeout = 5000;
                var stream = client.GetStream();
                var reader = new StreamReader(stream, Encoding.ASCII);
                var reading = reader.ReadLineAsync();
                if (await Task.WhenAny(reading, Task.Delay(5000)) != reading) return null;
                var code = CodeIn(reading.Result, state);
                var body = "<!doctype html><meta charset=utf-8><title>PAMX</title>"
                    + "<body style=\"font:16px system-ui;background:#03050c;color:#fff;display:grid;place-items:center;height:100vh;margin:0\">"
                    + (code != null ? "PAMX is connected. You can close this window." : "Nothing to see here.");
                var head = "HTTP/1.1 " + (code != null ? "200 OK" : "404 Not Found")
                    + "\r\nContent-Type: text/html; charset=utf-8\r\nCache-Control: no-store\r\nConnection: close\r\nContent-Length: "
                    + Encoding.UTF8.GetByteCount(body) + "\r\n\r\n";
                var bytes = Encoding.UTF8.GetBytes(head + body);
                await stream.WriteAsync(bytes, 0, bytes.Length);
                return code;
            }
            catch (IOException)
            {
                return null;
            }
        }

        /// <summary>The code in "GET /pamx?code=…&amp;state=… HTTP/1.1", when it answers our question.</summary>
        public static string CodeIn(string line, string state)
        {
            var parts = (line ?? "").Split(' ');
            if (parts.Length != 3 || parts[0] != "GET" || !parts[1].StartsWith("/pamx?", StringComparison.Ordinal)) return null;
            string code = null, said = null;
            foreach (var pair in parts[1].Substring(6).Split('&'))
            {
                var at = pair.IndexOf('=');
                if (at < 0) continue;
                var value = Uri.UnescapeDataString(pair.Substring(at + 1).Replace('+', ' '));
                if (pair.Substring(0, at) == "code") code = value;
                if (pair.Substring(0, at) == "state") said = value;
            }
            return said == state && !string.IsNullOrEmpty(code) ? code : null;
        }
    }
}

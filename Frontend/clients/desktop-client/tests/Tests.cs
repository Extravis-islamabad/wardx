using System;
using System.Collections.Generic;
using System.Linq;
using System.Net;
using System.Threading;
using System.Threading.Tasks;

namespace Pamx
{
    /// <summary>
    /// Tests.exe                                          what needs no server
    /// Tests.exe live SERVER USER PASSWORD                a real API: connect, list, take, disconnect
    /// Tests.exe ssh HOST PORT LOGIN ONCE HOSTKEY FOLDER  a terminal; ends with ssh's exit code
    /// Tests.exe desktop HOST PORT                        Windows' control says why it could not connect
    /// Tests.exe picture FILE [SERVER USER PASSWORD]      the window, as an image
    /// </summary>
    public static class Tests
    {
        private static void Same(object expected, object got)
        {
            if (!Equals(expected, got)) throw new Exception("expected <" + expected + ">, got <" + got + ">");
        }

        private static void Refused(Action work)
        {
            try { work(); }
            catch (ApiException) { return; }
            throw new Exception("was not refused");
        }

        [STAThread]
        public static int Main(string[] args)
        {
            if (Environment.GetEnvironmentVariable(Ssh.AskMark) != null)
                return Ssh.Answer(string.Join(" ", args), delegate { return false; });
            switch (args.FirstOrDefault())
            {
                case null: Units(); break;
                case "live": Task.Run(delegate { return Live(args[1], args[2], args[3]); }).Wait(); break;
                case "ssh":
                    var ssh = Ssh.Open(args[1], int.Parse(args[2]), args[3], args[4], args[5], "a & b %PATH% !x!", args[6]);
                    ssh.WaitForExit();
                    return ssh.ExitCode;
                case "desktop": ClosedDesktop(args[1], int.Parse(args[2])); break;
                case "picture": Pictures.Take(args); break;
            }
            Console.WriteLine("ALL OK");
            return 0;
        }

        private static void Units()
        {
            Same("https://pamx.example.com", Api.ServerOf(" pamx.example.com/login "));
            Same("http://10.0.0.5:3741", Api.ServerOf("http://10.0.0.5:3741/"));
            Refused(delegate { Api.ServerOf(""); });
            Refused(delegate { Api.ServerOf("file:///c:/x"); });
            // RFC 7636, appendix B.
            Same("E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM", Connector.Challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"));
            Same("a+b", Connector.CodeIn("GET /pamx?code=a%2Bb&state=s HTTP/1.1", "s"));
            Same(null, Connector.CodeIn("GET /pamx?code=a&state=other HTTP/1.1", "s"));
            Same(null, Connector.CodeIn("POST /pamx?code=a&state=s HTTP/1.1", "s"));
            Same(null, Connector.CodeIn("GET /favicon.ico HTTP/1.1", "s"));
            Same("acme/ali%CORP\\root%web 1", Ssh.LoginName("acme/<you>%<account>%<target>", "ali", "CORP\\root", "web 1"));
            Same("[gw]:2222 ssh-ed25519 AAAA\n", Ssh.KnownHost("gw", 2222, "ssh-ed25519 AAAA\n"));
            Same("gw ssh-ed25519 AAAA\n", Ssh.KnownHost("gw", 22, "ssh-ed25519 AAAA"));
            Refused(delegate { Ssh.Open("gw", 22, "a\" & calc & \"", "x", "", "t", "."); });
        }

        /// <summary>What the console's Connect page does once the person agrees.</summary>
        private static Action<string> Agree(string server, string user, string password)
        {
            return delegate(string address)
            {
                Task.Run(async delegate
                {
                    var asked = new Dictionary<string, object>();
                    foreach (var pair in address.Substring(address.IndexOf('#') + 1).Split('&'))
                        asked[pair.Split('=')[0]] = Uri.UnescapeDataString(pair.Split('=')[1]);
                    var state = (string)asked["state"];
                    asked.Remove("state");
                    using (var http = Api.NewClient())
                    {
                        var login = new Dictionary<string, object> { { "username", user }, { "password", password } };
                        var token = Json.Text(await Api.Send(http, null, "POST", server + "/api/v1/auth/login", login), "access_token");
                        var code = Json.Text(await Api.Send(http, token, "POST", server + "/api/v1/auth/apps", asked), "code");
                        var redirect = (string)asked["redirect"];
                        // Somebody else on this computer guessing is ignored.
                        try { await http.GetStringAsync(redirect + "?code=wrong&state=wrong"); }
                        catch (System.Net.Http.HttpRequestException) { }
                        var said = await http.GetStringAsync(redirect + "?code=" + Uri.EscapeDataString(code) + "&state=" + state);
                        if (!said.Contains("connected")) throw new Exception(said);
                    }
                });
            };
        }

        public static Task<Api> ConnectAs(string server, string user, string password)
        {
            return Connector.Connect(server, Agree(server, user, password), new CancellationTokenSource(20000).Token);
        }

        private static async Task Live(string server, string user, string password)
        {
            string id;
            using (var http = Api.NewClient())
            {
                var login = new Dictionary<string, object> { { "username", user }, { "password", password } };
                var token = Json.Text(await Api.Send(http, null, "POST", server + "/api/v1/auth/login", login), "access_token");
                var entry = new Dictionary<string, object> { { "name", "Router at home" }, { "username", "ali" }, { "secret", "made-up-1" }, { "address", "router.example.com" } };
                id = Json.Text(await Api.Send(http, token, "POST", server + "/api/v1/personal/accounts", entry), "id");
            }
            var api = await ConnectAs(server, user, password);
            Same(user, Json.Text(await api.Call("GET", "auth/me"), "username"));
            Same(true, Json.Text(await api.Call("GET", "gateway/info"), "login_format").Contains("<account>"));
            Same(true, (await api.Credentials("ali", null)).Any(c => Json.Text(c, "id") == id));
            Same(0, (await api.Credentials("no such thing", null)).Length);
            Same("made-up-1", await api.Take(id));
            Same("made-up-1", await api.Take(id)); // the access it holds already
            var held = (await api.InMyHands()).Where(c => Json.Text(c, "account", "id") == id).ToList();
            Same(1, held.Count);
            await api.GiveBack(Json.Text(held[0], "id"));
            Same(0, (await api.InMyHands()).Count(c => Json.Text(c, "account", "id") == id));
            // Its tokens reach nothing else, whoever the person is.
            var refused = false;
            try { await api.Call("GET", "users"); }
            catch (ApiException e) { refused = !(e is NotConnectedException); }
            Same(true, refused);
            await api.Call("DELETE", "auth/apps/current");
            var over = false;
            try { await api.Call("GET", "auth/me"); }
            catch (NotConnectedException) { over = true; }
            Same(true, over);
        }

        private static void ClosedDesktop(string host, int port)
        {
            var form = new System.Windows.Forms.Form { Width = 900, Height = 700 };
            var desktop = new Desktop { Dock = System.Windows.Forms.DockStyle.Fill };
            string why = null;
            form.Controls.Add(desktop);
            form.Shown += delegate { desktop.Open(host, port, "pamx-ticket", 900, 700); };
            desktop.Over += delegate(string said) { why = said; form.BeginInvoke(new Action(form.Close)); };
            var limit = new System.Windows.Forms.Timer { Interval = 40000 };
            limit.Tick += delegate { form.Close(); };
            limit.Start();
            System.Windows.Forms.Application.Run(form);
            Console.WriteLine("said: " + why);
            Same(false, string.IsNullOrEmpty(why));
        }
    }
}

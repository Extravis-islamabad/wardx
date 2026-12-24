using System;
using System.Collections.Generic;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;

namespace Pamx
{
    /// <summary>What PAMX answered when it said no; the message is meant for the person.</summary>
    public class ApiException : Exception
    {
        public ApiException(string message) : base(message) { }
    }

    /// <summary>The connection is over: it was ended in the console, or not used for too long.</summary>
    public class NotConnectedException : ApiException
    {
        public NotConnectedException() : base("The connection to PAMX is over. Connect again.") { }
    }

    /// <summary>JSON as dictionaries and arrays, and short ways to read them.</summary>
    public static class Json
    {
        public static string Write(object value)
        {
            return new JavaScriptSerializer().Serialize(value);
        }

        public static object Read(string text)
        {
            var reader = new JavaScriptSerializer();
            reader.MaxJsonLength = 32 * 1024 * 1024;
            return reader.DeserializeObject(text);
        }

        public static object Get(object from, params string[] path)
        {
            foreach (var key in path)
            {
                var map = from as IDictionary<string, object>;
                if (map == null || !map.TryGetValue(key, out from)) return null;
            }
            return from;
        }

        public static string Text(object from, params string[] path)
        {
            return Get(from, path) as string ?? "";
        }

        public static bool Flag(object from, params string[] path)
        {
            return Get(from, path) is bool && (bool)Get(from, path);
        }

        public static int Number(object from, params string[] path)
        {
            var value = Get(from, path);
            return value == null ? 0 : Convert.ToInt32(value);
        }

        public static object[] List(object from)
        {
            return from as object[] ?? new object[0];
        }
    }

    /// <summary>Calls to PAMX with this app's own tokens. They are kept in memory only.</summary>
    public class Api : IDisposable
    {
        private readonly HttpClient http;
        private readonly SemaphoreSlim renewing = new SemaphoreSlim(1);
        private string access;
        private string refresh;

        public string Server { get; private set; }

        public Api(string server, string accessToken, string refreshToken)
        {
            Server = server;
            access = accessToken;
            refresh = refreshToken;
            http = NewClient();
        }

        public static HttpClient NewClient()
        {
            var handler = new HttpClientHandler { AllowAutoRedirect = false, UseCookies = false };
            return new HttpClient(handler) { Timeout = TimeSpan.FromSeconds(30) };
        }

        /// <summary>"https://pamx.example.com" from whatever was typed.</summary>
        public static string ServerOf(string typed)
        {
            var text = (typed ?? "").Trim();
            if (text.IndexOf("://", StringComparison.Ordinal) < 0) text = "https://" + text;
            Uri uri;
            if (!Uri.TryCreate(text, UriKind.Absolute, out uri) || uri.Host.Length == 0
                || (uri.Scheme != "https" && uri.Scheme != "http"))
                throw new ApiException("That is not the address of a PAMX server");
            return uri.GetLeftPart(UriPartial.Authority);
        }

        public static async Task<object> Send(
            HttpClient http, string token, string method, string url, object body)
        {
            var request = new HttpRequestMessage(new HttpMethod(method), url);
            if (token != null) request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", token);
            if (body != null) request.Content = new StringContent(Json.Write(body), Encoding.UTF8, "application/json");
            HttpResponseMessage response;
            try
            {
                response = await http.SendAsync(request);
            }
            catch (HttpRequestException e)
            {
                var cause = e.GetBaseException();
                throw new ApiException("PAMX could not be reached: " + cause.Message);
            }
            catch (TaskCanceledException)
            {
                throw new ApiException("PAMX does not answer. Try again later.");
            }
            using (response)
            {
                var text = await response.Content.ReadAsStringAsync();
                if (response.StatusCode == HttpStatusCode.Unauthorized) throw new NotConnectedException();
                object answer = null;
                try
                {
                    if (text.Length > 0) answer = Json.Read(text);
                }
                catch (ArgumentException)
                {
                    // Not PAMX: a proxy's or another program's page.
                }
                if (!response.IsSuccessStatusCode)
                {
                    var said = Json.Text(answer, "error", "message");
                    throw new ApiException(said.Length > 0 ? said : "PAMX answered " + (int)response.StatusCode);
                }
                if (answer == null && text.Length > 0) throw new ApiException("This address is not a PAMX server");
                return Json.Get(answer, "data");
            }
        }

        public async Task<object> Call(string method, string path, object body = null)
        {
            var used = access;
            try
            {
                return await Send(http, used, method, Server + "/api/v1/" + path, body);
            }
            catch (NotConnectedException)
            {
                // The access token lives for minutes: get a new one below, once.
            }
            await renewing.WaitAsync();
            try
            {
                if (used == access)
                {
                    var given = new Dictionary<string, object> { { "refresh_token", refresh } };
                    var tokens = await Send(http, null, "POST", Server + "/api/v1/auth/refresh", given);
                    access = Json.Text(tokens, "access_token");
                    refresh = Json.Text(tokens, "refresh_token");
                }
            }
            finally
            {
                renewing.Release();
            }
            return await Send(http, access, method, Server + "/api/v1/" + path, body);
        }

        public async Task<object[]> Credentials(string search, string shelf)
        {
            var query = "accounts?page_size=100";
            if (!string.IsNullOrWhiteSpace(search)) query += "&search=" + Uri.EscapeDataString(search.Trim());
            if (shelf != null) query += "&shelf=" + shelf;
            return Json.List(await Call("GET", query));
        }

        public async Task<object[]> InMyHands()
        {
            return Json.List(await Call("GET", "checkouts?mine=true&status=active&page_size=100"));
        }

        /// <summary>The password, through the access the person holds already, or a new one.</summary>
        public async Task<string> Take(string accountId)
        {
            string held = null;
            foreach (var one in await InMyHands())
                if (Json.Text(one, "account", "id") == accountId) held = Json.Text(one, "id");
            if (held == null)
            {
                var asked = new Dictionary<string, object> { { "account_id", accountId }, { "reason", "Desktop client" } };
                held = Json.Text(await Call("POST", "checkouts", asked), "id");
            }
            return Json.Text(await Call("POST", "checkouts/" + held + "/reveal"), "value");
        }

        public Task GiveBack(string checkoutId)
        {
            return Call("POST", "checkouts/" + checkoutId + "/checkin");
        }

        public void Dispose()
        {
            http.Dispose();
        }
    }
}

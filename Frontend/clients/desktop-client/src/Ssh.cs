using System;
using System.Diagnostics;
using System.IO;

namespace Pamx
{
    /// <summary>
    /// A terminal through the PAMX gateway: Windows' own ssh in its own window. The sign-in is a
    /// password that works once; ssh asks this program for it (SSH_ASKPASS), so it is never on a
    /// command line.
    /// </summary>
    public static class Ssh
    {
        public const string AskMark = "PAMX_ASKPASS";
        private const string AnswerName = "PAMX_ANSWER";

        // Every value comes through delayed expansion: cmd does not read it as part of the
        // command, whatever is in it. The window stays open when ssh could not connect.
        private const string Command =
            "/d /v:on /s /c \"title !PAMX_TITLE!& \"!PAMX_SSH!\" -F none -o StrictHostKeyChecking=!PAMX_CHECK!"
            + " -o \"UserKnownHostsFile=!PAMX_KNOWN!\" -o GlobalKnownHostsFile=none -o PubkeyAuthentication=no"
            + " -o NumberOfPasswordPrompts=1 -o ServerAliveInterval=30 -p !PAMX_PORT! -l \"!PAMX_LOGIN!\" -- \"!PAMX_HOST!\""
            + " & if errorlevel 255 pause\"";

        /// <summary>"you%account%target", as the gateway wants it, for one credential.</summary>
        public static string LoginName(string format, string person, string account, string target)
        {
            return format.Replace("<you>", person).Replace("<account>", account).Replace("<target>", target);
        }

        public static string KnownHost(string host, int port, string key)
        {
            return (port == 22 ? host : "[" + host + "]:" + port) + " " + key.Trim() + "\n";
        }

        public static string Find()
        {
            var system = Environment.GetFolderPath(Environment.SpecialFolder.Windows);
            // Sysnative: a 32-bit process does not see the 64-bit System32.
            foreach (var folder in new[] { "System32", "Sysnative" })
            {
                var path = Path.Combine(system, folder, "OpenSSH", "ssh.exe");
                if (File.Exists(path)) return path;
            }
            foreach (var folder in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(';'))
            {
                if (folder.Trim().Length == 0 || folder.IndexOfAny(Path.GetInvalidPathChars()) >= 0) continue;
                var path = Path.Combine(folder.Trim(), "ssh.exe");
                if (File.Exists(path)) return path;
            }
            throw new ApiException("This computer has no ssh. Add \"OpenSSH Client\" under Windows' optional features.");
        }

        public static Process Open(
            string host, int port, string login, string password, string hostKey, string title, string folder)
        {
            foreach (var value in new[] { host, login, title })
                if (value.IndexOfAny(new[] { '"', '\r', '\n', '\0' }) >= 0)
                    throw new ApiException("This name cannot be used in a terminal");
            Directory.CreateDirectory(folder);
            var known = Path.Combine(folder, "known_hosts");
            // Written anew each time from what PAMX says, so there is nothing to ask the person.
            File.WriteAllText(known, string.IsNullOrEmpty(hostKey) ? "" : KnownHost(host, port, hostKey));
            var start = new ProcessStartInfo(
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System), "cmd.exe"), Command)
            {
                UseShellExecute = false,
                WorkingDirectory = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
            };
            var set = start.EnvironmentVariables;
            set["PAMX_SSH"] = Find();
            set["PAMX_TITLE"] = title;
            set["PAMX_HOST"] = host;
            set["PAMX_PORT"] = port.ToString();
            set["PAMX_LOGIN"] = login;
            set["PAMX_KNOWN"] = known;
            set["PAMX_CHECK"] = string.IsNullOrEmpty(hostKey) ? "ask" : "yes";
            set[AskMark] = "1";
            set[AnswerName] = password;
            set["SSH_ASKPASS"] = typeof(Ssh).Assembly.Location;
            set["SSH_ASKPASS_REQUIRE"] = "force";
            set["DISPLAY"] = "pamx";
            return Process.Start(start);
        }

        /// <summary>ssh started us with its question: the password, or whether to trust a server.</summary>
        public static int Answer(string question, Func<string, bool> trust)
        {
            var output = Console.OpenStandardOutput();
            var answer = question.IndexOf("yes/no", StringComparison.Ordinal) >= 0
                ? (trust(question) ? "yes" : "no")
                : Environment.GetEnvironmentVariable(AnswerName) ?? "";
            var bytes = System.Text.Encoding.UTF8.GetBytes(answer + "\n");
            output.Write(bytes, 0, bytes.Length);
            output.Flush();
            return 0;
        }
    }
}

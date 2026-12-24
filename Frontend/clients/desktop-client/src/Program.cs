using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Reflection;
using System.Windows;

[assembly: AssemblyTitle("PAMX")]
[assembly: AssemblyProduct("PAMX")]
[assembly: AssemblyDescription("Opens servers and desktops through PAMX")]
[assembly: AssemblyVersion("1.0.0.0")]
[assembly: AssemblyFileVersion("1.0.0.0")]

namespace Pamx
{
    /// <summary>What is remembered on this computer: the server's address, nothing secret.</summary>
    public static class Settings
    {
        public static readonly string Folder = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "PAMX");

        private static string PathOf { get { return Path.Combine(Folder, "settings.json"); } }

        public static string Server
        {
            get
            {
                try
                {
                    return File.Exists(PathOf) ? Json.Text(Json.Read(File.ReadAllText(PathOf)), "server") : "";
                }
                catch (Exception e)
                {
                    if (e is IOException || e is ArgumentException || e is UnauthorizedAccessException) return "";
                    throw;
                }
            }
            set
            {
                try
                {
                    Directory.CreateDirectory(Folder);
                    File.WriteAllText(PathOf, Json.Write(new Dictionary<string, object> { { "server", value } }));
                }
                catch (Exception e)
                {
                    // Only a convenience.
                    if (!(e is IOException) && !(e is UnauthorizedAccessException)) throw;
                }
            }
        }
    }

    public static class Program
    {
        [STAThread]
        public static int Main(string[] args)
        {
            if (Environment.GetEnvironmentVariable(Ssh.AskMark) != null)
                return Ssh.Answer(string.Join(" ", args), Trust);
            // TLS 1.2 and newer, as Windows is set up.
            ServicePointManager.SecurityProtocol = SecurityProtocolType.SystemDefault;
            var application = new Application();
            application.DispatcherUnhandledException += delegate(object sender, System.Windows.Threading.DispatcherUnhandledExceptionEventArgs e)
            {
                MessageBox.Show("Something went wrong: " + e.Exception.Message, "PAMX", MessageBoxButton.OK, MessageBoxImage.Error);
                e.Handled = true;
            };
            return application.Run(new Main().Window);
        }

        private static bool Trust(string question)
        {
            return MessageBox.Show(question, "PAMX", MessageBoxButton.YesNo, MessageBoxImage.Warning, MessageBoxResult.No)
                == MessageBoxResult.Yes;
        }
    }
}

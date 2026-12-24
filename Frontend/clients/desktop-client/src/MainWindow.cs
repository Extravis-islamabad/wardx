using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Forms.Integration;
using System.Windows.Input;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Threading;

namespace Pamx
{
    /// <summary>The one window: connecting, the person's credentials, and the open desktops.</summary>
    public class Main
    {
        private const int TypingMs = 300;

        private readonly SecretClipboard clipboard = new SecretClipboard();
        private readonly DispatcherTimer typing = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(TypingMs) };
        private CancellationTokenSource connecting;
        private Api api;
        private object gateway;
        private string person = "";
        private int asked;

        public Window Window { get; private set; }

        public Main()
        {
            using (var xaml = typeof(Main).Assembly.GetManifestResourceStream("MainWindow.xaml"))
                Window = (Window)XamlReader.Load(xaml);
            Find<TextBox>("Address").Text = Settings.Server;
            Find<Button>("Connect").Click += delegate { Guard(Connect); };
            Find<Button>("Cancel").Click += delegate { if (connecting != null) connecting.Cancel(); };
            Find<Button>("Leave").Click += delegate { Guard(Leave); };
            Find<Button>("Open").Click += delegate { Guard(OpenChosen); };
            Find<Button>("Copy").Click += delegate { Guard(CopyChosen); };
            Find<Button>("GiveBack").Click += delegate { Guard(GiveBackChosen); };
            Find<TextBox>("Search").TextChanged += delegate { typing.Stop(); typing.Start(); };
            typing.Tick += delegate { typing.Stop(); Guard(Load); };
            foreach (var shelf in new[] { "All", "Starred", "Recent", "Held" })
                Find<RadioButton>(shelf).Checked += delegate { Guard(Load); };
            var list = Find<ListBox>("Credentials");
            list.SelectionChanged += delegate { ShowChosen(); };
            list.MouseDoubleClick += delegate(object sender, MouseButtonEventArgs e)
            {
                if (ItemsControl.ContainerFromElement(list, (DependencyObject)e.OriginalSource) != null) Guard(OpenChosen);
            };
            list.KeyDown += delegate(object sender, KeyEventArgs e) { if (e.Key == Key.Enter) Guard(OpenChosen); };
            Find<ListBox>("Tabs").SelectionChanged += delegate { ShowTab(); };
            Window.Closing += Closing;
        }

        private T Find<T>(string name) where T : class
        {
            return (T)Window.FindName(name);
        }

        private void Say(string text)
        {
            Find<TextBlock>("Note").Text = text;
        }

        /// <summary>Runs something a click started, and tells the person what went wrong.</summary>
        private async void Guard(Func<Task> work)
        {
            try
            {
                await work();
            }
            catch (NotConnectedException e)
            {
                Disconnected(e.Message);
            }
            catch (OperationCanceledException)
            {
                // The person stopped it.
            }
            catch (Exception e)
            {
                if (!(e is ApiException) && !(e is IOException) && !(e is System.ComponentModel.Win32Exception)
                    && !(e is System.Runtime.InteropServices.COMException)) throw;
                if (api == null) Find<TextBlock>("WelcomeNote").Text = e.Message;
                else Say(e.Message);
            }
        }

        // ── Connecting ──

        private async Task Connect()
        {
            if (connecting != null) return;
            var server = Api.ServerOf(Find<TextBox>("Address").Text);
            connecting = new CancellationTokenSource();
            Find<Button>("Connect").IsEnabled = false;
            Find<Button>("Cancel").Visibility = Visibility.Visible;
            Find<TextBlock>("WelcomeNote").Text = "Go on in your browser: sign in and press Connect.";
            try
            {
                var connected = await Connector.Connect(server, Browse, connecting.Token);
                person = Json.Text(await connected.Call("GET", "auth/me"), "username");
                gateway = await connected.Call("GET", "gateway/info");
                api = connected;
            }
            catch (OperationCanceledException)
            {
                Find<TextBlock>("WelcomeNote").Text = "Not connected.";
                throw;
            }
            finally
            {
                connecting = null;
                Find<Button>("Connect").IsEnabled = true;
                Find<Button>("Cancel").Visibility = Visibility.Collapsed;
            }
            Settings.Server = server;
            Find<TextBlock>("Who").Text = person + " · " + new Uri(server).Host;
            Find<Border>("Welcome").Visibility = Visibility.Collapsed;
            Find<Grid>("Work").Visibility = Visibility.Visible;
            Window.Activate();
            Find<TextBox>("Search").Focus();
            await Load();
        }

        private static void Browse(string address)
        {
            Process.Start(new ProcessStartInfo(address) { UseShellExecute = true });
        }

        private async Task Leave()
        {
            if (!MayClose("disconnect")) return;
            var old = api;
            Disconnected("Disconnected.");
            await old.Call("DELETE", "auth/apps/current");
        }

        private void Disconnected(string why)
        {
            foreach (var tab in OpenTabs()) CloseTab(tab);
            clipboard.Clear();
            api = null;
            Find<ListBox>("Credentials").Items.Clear();
            Find<Grid>("Work").Visibility = Visibility.Collapsed;
            Find<Border>("Welcome").Visibility = Visibility.Visible;
            Find<TextBlock>("WelcomeNote").Text = why;
        }

        // ── The list ──

        private async Task Load()
        {
            if (api == null) return;
            var mine = ++asked;
            var search = Find<TextBox>("Search").Text;
            object[] rows;
            string shelf = null;
            if (Find<RadioButton>("Starred").IsChecked == true) shelf = "starred";
            if (Find<RadioButton>("Recent").IsChecked == true) shelf = "recent";
            if (Find<RadioButton>("Held").IsChecked == true) shelf = "held";
            rows = await api.Credentials(search, shelf);
            if (mine != asked) return; // a newer question is on its way
            var list = Find<ListBox>("Credentials");
            var before = Id(Chosen());
            list.Items.Clear();
            foreach (var row in rows)
            {
                if (Json.Flag(row, "personal") && Json.Get(row, "target") == null) continue;
                var item = new ListBoxItem { Content = Describe(row), Tag = row };
                System.Windows.Automation.AutomationProperties.SetName(
                    item, Json.Text(row, "username") + " on " + Json.Text(row, "target", "name"));
                list.Items.Add(item);
                if (Id(row) == before) item.IsSelected = true;
            }
            var nothing = Find<TextBlock>("Nothing");
            nothing.Visibility = list.Items.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
            nothing.Text = search.Trim().Length > 0 ? "Nothing matches your search." : "Nothing here yet.";
            ShowChosen();
        }

        private UIElement Describe(object row)
        {
            var quiet = (Brush)Window.FindResource("Quiet");
            var lines = new StackPanel();
            lines.Children.Add(new TextBlock
            {
                Text = Json.Text(row, "target", "name"),
                FontWeight = FontWeights.SemiBold,
                TextTrimming = TextTrimming.CharacterEllipsis,
            });
            lines.Children.Add(new TextBlock
            {
                Text = Json.Text(row, "username") + " · " + Json.Text(row, "target", "address")
                    + " · " + Kind(row),
                Foreground = quiet,
                FontSize = 12,
                TextTrimming = TextTrimming.CharacterEllipsis,
            });
            return lines;
        }

        private static string Kind(object row)
        {
            switch (Json.Text(row, "target", "protocol"))
            {
                case "ssh": return "terminal";
                case "rdp": return "desktop";
                case "https": return "web site";
                default: return Json.Text(row, "target", "protocol");
            }
        }

        private object Chosen()
        {
            var item = Find<ListBox>("Credentials").SelectedItem as ListBoxItem;
            return item == null ? null : item.Tag;
        }

        private static string Id(object row)
        {
            return Json.Text(row, "id");
        }

        private static bool Opens(object row)
        {
            var kind = Json.Text(row, "target", "protocol");
            return Json.Flag(row, "has_secret") && (kind == "ssh" || kind == "rdp" || kind == "https");
        }

        private void ShowChosen()
        {
            var row = Chosen();
            Find<Button>("Open").IsEnabled = row != null && Opens(row);
            Find<Button>("Copy").IsEnabled = row != null && Json.Flag(row, "has_secret");
            Find<Button>("GiveBack").Visibility =
                Find<RadioButton>("Held").IsChecked == true && row != null ? Visibility.Visible : Visibility.Collapsed;
            if (row == null) Say("");
            else if (!Json.Flag(row, "has_secret")) Say("No password is stored for it yet.");
            else if (Json.Flag(row, "requires_approval")) Say("Somebody has to approve it first. Ask in the console.");
            else Say("");
        }

        // ── Opening ──

        private async Task OpenChosen()
        {
            var row = Chosen();
            if (row == null || !Opens(row)) return;
            var title = Json.Text(row, "username") + "@" + Json.Text(row, "target", "name");
            switch (Json.Text(row, "target", "protocol"))
            {
                case "ssh":
                    Say("Opening a terminal…");
                    await OpenTerminal(row, title);
                    Say("The terminal has a window of its own.");
                    break;
                case "rdp":
                    Say("Opening the desktop…");
                    await OpenDesktop(row, title);
                    Say("");
                    break;
                default:
                    Browse(api.Server + "/desktop/" + Id(row));
                    Say("Opened in your browser.");
                    break;
            }
        }

        /// <summary>Without a name of its own, the gateway is where the console is.</summary>
        private string Reach(string host)
        {
            return host == "localhost" ? new Uri(api.Server).Host : host;
        }

        private async Task OpenTerminal(object row, string title)
        {
            var once = Json.Text(await api.Call("POST", "auth/gateway-password"), "password");
            var login = Ssh.LoginName(
                Json.Text(gateway, "login_format"), person, Json.Text(row, "username"), Json.Text(row, "target", "name"));
            Ssh.Open(Reach(Json.Text(gateway, "host")), Json.Number(gateway, "port"), login, once,
                Json.Text(gateway, "host_key"), title, Settings.Folder);
        }

        private async Task OpenDesktop(object row, string title)
        {
            var ticket = await api.Call("POST", "accounts/" + Id(row) + "/desktop/client");
            var stage = Find<Grid>("Stage");
            var scale = PresentationSource.FromVisual(Window).CompositionTarget.TransformToDevice;
            var desktop = new Desktop();
            var host = new WindowsFormsHost { Child = desktop };
            stage.Children.Add(host);
            var tab = AddTab(title, host);
            desktop.Over += delegate(string why)
            {
                // Not from inside the control's own event.
                Window.Dispatcher.BeginInvoke(new Action(delegate
                {
                    CloseTab(tab);
                    Say(why.Length > 0 ? title + ": " + why : title + " is closed.");
                }));
            };
            stage.UpdateLayout();
            try
            {
                desktop.Open(Reach(Json.Text(ticket, "host")), Json.Number(ticket, "port"), Json.Text(ticket, "username"),
                    (int)(stage.ActualWidth * scale.M11), (int)(stage.ActualHeight * scale.M22));
            }
            catch
            {
                CloseTab(tab);
                throw;
            }
        }

        // ── Tabs ──

        private ListBoxItem AddTab(string title, WindowsFormsHost host)
        {
            var close = new Button
            {
                Content = "×",
                Style = (Style)Window.FindResource("Plain"),
                Padding = new Thickness(6, 0, 6, 1),
                Margin = new Thickness(10, 0, 0, 0),
                ToolTip = "Close this desktop",
            };
            System.Windows.Automation.AutomationProperties.SetName(close, "Close " + title);
            var row = new StackPanel { Orientation = Orientation.Horizontal };
            row.Children.Add(new TextBlock { Text = title, VerticalAlignment = VerticalAlignment.Center });
            row.Children.Add(close);
            var tab = new ListBoxItem { Content = row, Tag = host };
            close.Click += delegate { CloseTab(tab); };
            var tabs = Find<ListBox>("Tabs");
            tabs.Items.Add(tab);
            tabs.Visibility = Visibility.Visible;
            tab.IsSelected = true;
            return tab;
        }

        private List<ListBoxItem> OpenTabs()
        {
            var all = new List<ListBoxItem>();
            foreach (ListBoxItem tab in Find<ListBox>("Tabs").Items) all.Add(tab);
            return all;
        }

        /// <summary>Hidden, not removed: a desktop that leaves the window is cut off.</summary>
        private void ShowTab()
        {
            var tabs = OpenTabs();
            foreach (var tab in tabs)
                ((WindowsFormsHost)tab.Tag).Visibility = tab.IsSelected ? Visibility.Visible : Visibility.Hidden;
            Find<TextBlock>("Empty").Visibility = tabs.Count == 0 ? Visibility.Visible : Visibility.Hidden;
            Find<ListBox>("Tabs").Visibility = tabs.Count == 0 ? Visibility.Collapsed : Visibility.Visible;
        }

        private void CloseTab(ListBoxItem tab)
        {
            var tabs = Find<ListBox>("Tabs");
            if (!tabs.Items.Contains(tab)) return;
            var host = (WindowsFormsHost)tab.Tag;
            tabs.Items.Remove(tab);
            if (tabs.SelectedItem == null && tabs.Items.Count > 0) tabs.SelectedIndex = tabs.Items.Count - 1;
            Find<Grid>("Stage").Children.Remove(host);
            host.Child.Dispose();
            host.Dispose();
            ShowTab();
        }

        // ── Passwords ──

        private async Task CopyChosen()
        {
            var row = Chosen();
            if (row == null) return;
            clipboard.Put(await api.Take(Id(row)));
            Say("Copied. It leaves the clipboard in " + (int)SecretClipboard.Lasts.TotalSeconds
                + " seconds. Give it back when you are done: Held by me.");
        }

        private async Task GiveBackChosen()
        {
            var row = Chosen();
            foreach (var one in await api.InMyHands())
                if (Json.Text(one, "account", "id") == Id(row)) await api.GiveBack(Json.Text(one, "id"));
            await Load();
            Say("Given back.");
        }

        // ── Closing ──

        private bool MayClose(string what)
        {
            var open = OpenTabs().Count;
            return open == 0 || MessageBox.Show(Window,
                (open == 1 ? "One desktop is" : open + " desktops are") + " still open. Close and " + what + "?",
                "PAMX", MessageBoxButton.OKCancel, MessageBoxImage.Question) == MessageBoxResult.OK;
        }

        private void Closing(object sender, System.ComponentModel.CancelEventArgs e)
        {
            if (!MayClose("leave PAMX"))
            {
                e.Cancel = true;
                return;
            }
            if (connecting != null) connecting.Cancel();
            foreach (var tab in OpenTabs()) CloseTab(tab);
            clipboard.Clear();
            if (api == null) return;
            // Its tokens are gone with the window; end the connection in PAMX too.
            try
            {
                var ending = api;
                Task.Run(delegate { return ending.Call("DELETE", "auth/apps/current"); }).Wait(3000);
            }
            catch (AggregateException)
            {
                // Not reached: it ends by itself, and can be ended in the console.
            }
        }
    }
}

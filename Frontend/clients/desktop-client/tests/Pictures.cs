using System;
using System.IO;
using System.Reflection;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

namespace Pamx
{
    /// <summary>The window as it looks, before connecting or with a real server's credentials.</summary>
    public static class Pictures
    {
        public static void Take(string[] args)
        {
            var application = new Application();
            var main = new Main();
            var window = main.Window;
            window.Loaded += async delegate
            {
                if (args.Length > 2)
                {
                    var open = typeof(Main).GetField("api", BindingFlags.NonPublic | BindingFlags.Instance);
                    open.SetValue(main, await Tests.ConnectAs(args[2], args[3], args[4]));
                    ((Border)window.FindName("Welcome")).Visibility = Visibility.Collapsed;
                    ((Grid)window.FindName("Work")).Visibility = Visibility.Visible;
                    ((TextBlock)window.FindName("Who")).Text = args[3] + " · pamx.example.com";
                    ((RadioButton)window.FindName("Recent")).IsChecked = true;
                    ((RadioButton)window.FindName("All")).IsChecked = true;
                    await System.Threading.Tasks.Task.Delay(1500);
                    var list = (ListBox)window.FindName("Credentials");
                    if (list.Items.Count > 0) list.SelectedIndex = 0;
                }
                await System.Threading.Tasks.Task.Delay(300);
                var content = (FrameworkElement)window.Content;
                var picture = new RenderTargetBitmap((int)content.ActualWidth, (int)content.ActualHeight, 96, 96, PixelFormats.Pbgra32);
                var ground = new DrawingVisual();
                using (var d = ground.RenderOpen()) d.DrawRectangle(window.Background, null, new Rect(0, 0, content.ActualWidth, content.ActualHeight));
                picture.Render(ground);
                picture.Render(content);
                var encoder = new PngBitmapEncoder();
                encoder.Frames.Add(BitmapFrame.Create(picture));
                using (var file = File.Create(args[1])) encoder.Save(file);
                application.Shutdown();
            };
            application.Run(window);
        }
    }
}

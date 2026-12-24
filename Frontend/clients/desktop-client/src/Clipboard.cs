using System;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Threading;

namespace Pamx
{
    /// <summary>A password on the clipboard: not kept in Windows' clipboard history, gone after 30 seconds.</summary>
    public class SecretClipboard
    {
        public static readonly TimeSpan Lasts = TimeSpan.FromSeconds(30);

        private readonly DispatcherTimer timer = new DispatcherTimer { Interval = Lasts };
        private string put;

        public SecretClipboard()
        {
            timer.Tick += delegate { Clear(); };
        }

        public void Put(string secret)
        {
            var data = new DataObject(DataFormats.UnicodeText, secret);
            // What password managers set so that history, cloud sync and monitors leave it alone.
            data.SetData("ExcludeClipboardContentFromMonitorProcessing", new System.IO.MemoryStream(new byte[4]));
            data.SetData("CanIncludeInClipboardHistory", new System.IO.MemoryStream(new byte[4]));
            data.SetData("CanUploadToCloudClipboard", new System.IO.MemoryStream(new byte[4]));
            try
            {
                System.Windows.Clipboard.SetDataObject(data, false);
            }
            catch (COMException)
            {
                throw new ApiException("Another program is using the clipboard. Try again.");
            }
            put = secret;
            timer.Stop();
            timer.Start();
        }

        /// <summary>Only what we put there; what the person copied since stays.</summary>
        public void Clear()
        {
            timer.Stop();
            if (put == null) return;
            try
            {
                if (System.Windows.Clipboard.ContainsText() && System.Windows.Clipboard.GetText() == put)
                    System.Windows.Clipboard.Clear();
                put = null;
            }
            catch (COMException)
            {
                // In use by another program: once more later.
                timer.Start();
            }
        }
    }
}

using System;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace Pamx
{
    /// <summary>
    /// A remote desktop inside a tab: Windows' own Remote Desktop control (mstscax.dll), pointed
    /// at PAMX. The user name is a ticket that opens this one desktop, once; no password is asked
    /// for. Late bound, so nothing has to be installed or shipped with it.
    /// </summary>
    public class Desktop : AxHost
    {
        private const string Control = "8B918B82-7985-4C24-89DF-C33AD2BBFBCD";
        private static readonly Guid Heard = new Guid("336D5562-EFA8-482E-8CB3-C5C0FC7A7DB6");
        private const int LoginComplete = 3;
        private const int Disconnected = 4;

        private delegate void Happened();
        private delegate void HappenedBecause(int reason);

        private readonly Happened onOpen;
        private readonly HappenedBecause onOver;
        private object ocx;

        public event Action Opened;
        /// <summary>The desktop is closed; with the reason in words, empty when it was a normal end.</summary>
        public event Action<string> Over;

        public Desktop() : base(Control)
        {
            // Kept in fields: the control holds them only weakly.
            onOpen = delegate { if (Opened != null) Opened(); };
            onOver = Ended;
        }

        public void Open(string host, int port, string ticket, int width, int height)
        {
            CreateControl();
            ocx = GetOcx();
            ComEventsHelper.Combine(ocx, Heard, LoginComplete, onOpen);
            ComEventsHelper.Combine(ocx, Heard, Disconnected, onOver);
            dynamic client = ocx;
            client.Server = host;
            client.UserName = ticket;
            client.DesktopWidth = Math.Max(800, Math.Min(width, 4096)) / 4 * 4;
            client.DesktopHeight = Math.Max(600, Math.Min(height, 2304)) / 2 * 2;
            client.ColorDepth = 32;
            client.ConnectingText = "Connecting through PAMX...";
            client.DisconnectedText = "";
            dynamic more = client.AdvancedSettings9;
            more.RDPPort = port;
            // The ticket is the sign-in: Windows must not ask for a password first.
            more.EnableCredSspSupport = false;
            more.NegotiateSecurityLayer = true;
            // Ask when the server's certificate is not one this computer trusts.
            more.AuthenticationLevel = 2;
            more.SmartSizing = true;
            more.RedirectClipboard = true;
            more.RedirectDrives = false;
            more.RedirectPrinters = false;
            more.RedirectPorts = false;
            more.RedirectSmartCards = false;
            // A ticket works once, so the control cannot connect again by itself.
            more.EnableAutoReconnect = false;
            client.Connect();
        }

        public void Close()
        {
            if (ocx == null) return;
            dynamic client = ocx;
            try
            {
                if ((short)client.Connected != 0) client.Disconnect();
            }
            catch (COMException)
            {
                // Closing already.
            }
        }

        private void Ended(int reason)
        {
            // 1 local, 2 remote user, 3 remote server: how a session normally ends.
            var why = "";
            if (reason > 3)
            {
                try
                {
                    dynamic client = ocx;
                    why = client.GetErrorDescription((uint)reason, (uint)client.ExtendedDisconnectReason);
                }
                catch (Exception e)
                {
                    if (!(e is COMException) && !(e is Microsoft.CSharp.RuntimeBinder.RuntimeBinderException)) throw;
                }
                if (string.IsNullOrWhiteSpace(why)) why = "The desktop could not be opened (code " + reason + ")";
            }
            if (Over != null) Over(why.Trim());
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing && ocx != null)
            {
                Close();
                ComEventsHelper.Remove(ocx, Heard, LoginComplete, onOpen);
                ComEventsHelper.Remove(ocx, Heard, Disconnected, onOver);
                ocx = null;
            }
            base.Dispose(disposing);
        }
    }
}

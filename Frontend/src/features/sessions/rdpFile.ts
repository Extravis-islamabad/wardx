import type { RdpClient } from '@/services/sessions-services';
import { saveBlob } from '@/utils/saveBlob';

const LOCAL = 'localhost';

/** An .rdp file that opens one desktop through PAMX, once. The user name is the ticket. */
export function saveRdpFile(client: RdpClient, name: string): void {
  // Without a public name of its own, the gateway is where this console is.
  const host = client.host === LOCAL ? window.location.hostname : client.host;
  const lines = [
    `full address:s:${host}:${client.port}`,
    `username:s:${client.username}`,
    // The ticket is the sign-in: no password is asked for, by Windows or by PAMX.
    'enablecredsspsupport:i:0',
    'prompt for credentials:i:0',
    'promptcredentialonce:i:0',
    'authentication level:i:2',
    'negotiate security layer:i:1',
    'session bpp:i:32',
    'redirectclipboard:i:1',
    'redirectprinters:i:0',
    'redirectsmartcards:i:0',
    'redirectcomports:i:0',
    'drivestoredirect:s:',
    'audiomode:i:2',
    'smart sizing:i:1',
    'dynamic resolution:i:0',
    'autoreconnection enabled:i:0',
  ];
  const safe = name.replace(/[^\w.-]+/g, '-');
  saveBlob(new Blob([lines.join('\r\n') + '\r\n'], { type: 'application/x-rdp' }), `${safe}.rdp`);
}

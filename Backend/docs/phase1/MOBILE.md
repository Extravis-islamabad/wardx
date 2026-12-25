# PAMX on a phone

Built 2026-12-25. The console is an app that can be installed from the browser, on Android, iPhone,
iPad, Windows and Mac. There is no app store in between, and a deployment updates it.

- **Install**: open PAMX on the phone, then Security, "On your phone" (on an iPhone: Share, "Add to
  Home Screen").
- **Notifications**: everything that rings the bell in PAMX, most of all requests waiting for a
  decision. A tap opens the page it is about; requests have their buttons right there.
- **Sign-in** is that of the console: password, single sign-on, two-step sign-in, and passkeys, which
  phones open with a finger or a face.

## What it needs

- PAMX at an address with **https://** and a certificate the phone trusts. Without it there is
  neither installing nor notifying.
- The phone must reach PAMX to do something there: through the company's Wi-Fi or VPN. Notifications
  arrive without.
- The PAMX server must reach the push services at port 443: `fcm.googleapis.com` (Chrome, Edge on
  Android, Samsung), `*.push.apple.com`, `*.push.services.mozilla.com`, `*.notify.windows.com` (Edge
  on Windows). It sends to nobody else, whatever address a browser gives.

## How it works

```
bell rings ──> scheduler (5 s) ──encrypted for the device──> Google / Apple / … ──> phone
```

- The push services **cannot read** the messages (RFC 8291: a new key for each, agreed with the
  device). They see that something was sent, when, and the console's address, which the standard asks
  for as the contact. A locked phone may show the text: that is the phone's own setting.
- PAMX signs them with a key of the company, sealed in the vault (`notify.push_key`).
- Read in PAMX by then: not sent. The service is away: tried again for a day. Notifications turned
  off on the phone: the device is forgotten.
- Signing out turns them off on that device, and so does somebody else signing in there. A session
  that only ran out leaves them on, or an approver would miss requests.
- Nothing of PAMX is stored on the phone except the sign-in, as in any browser, and one page that
  says that PAMX cannot be reached. Audited: `user.push_add`, `user.push_remove`.

Not there yet: approving in the notification itself, without opening PAMX; passwords without a
connection, on purpose.

Tested in CI in a real Chrome, and by hand through Google's push service. **Not yet tried: a real
Android phone and a real iPhone.**

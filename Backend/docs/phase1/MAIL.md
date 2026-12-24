# Notifications by e-mail

**Setup → E-mail** (`policy.manage`): the company's own mail server (SMTP). Each company has its own.
Tables: `notify.mail_server`, `notify.mail_preferences`, and two columns of `notify.notifications`
(`053_mail.sql`).

Everything that rings the bell in the console is also mailed: requests to decide, what became of one's
own requests, reports that are ready, event rules, and trouble with what one set up. The notification
in PAMX stays the original; a message only repeats it and links to the console.

- **Who:** active people with an e-mail address. It comes from the directory or single sign-on, or is
  set under **People → Users** for those with a PAMX password.
- **What:** each person chooses under **Security**. Without a choice they get everything.
- The scheduler looks every 10 seconds. What one person is to be told at that moment goes in one message, and
  what they have read in PAMX by then is not mailed.
- A server that is away or refuses the login is tried again after 2, 4, 8 minutes and so on, at most
  an hour apart, for a day. An address the server refuses for good is not tried again. The page shows
  the last problem. Setting up a mail server does not mail old notifications.
- **Without details:** messages then say only that there is something new. Otherwise they hold user
  names, account names and reasons, though never a secret.

| Encryption | |
|---|---|
| STARTTLS (587) | Nothing is sent if the server does not offer it. |
| TLS (465) | |
| None (25) | No login is possible, and anyone on the way can read the messages. |

The certificate is always checked; a certificate authority of your own can be given. The password is
sealed in the vault and never shown. Changing the server, login, encryption or authority needs it
again, so that nobody can have it sent elsewhere. PAMX itself and link-local addresses are refused
as a server.

Microsoft 365 and Google mostly refuse a plain login (they want OAuth, which PAMX does not do): use
their relay for your network's address, or an app password where that is allowed.

Tested against mail servers made for the tests; not yet against a real one.

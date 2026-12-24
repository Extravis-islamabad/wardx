# PAMX SDK and command line

For scripts and programs that need a password or key: they fetch it from PAMX when they need it,
instead of keeping it in a file. Three ways in, all on the same API
([`docs/integrations/monetx-credential-provider-api.md`](../docs/integrations/monetx-credential-provider-api.md)):

| | For |
|---|---|
| `pamx` command | Shell scripts, cron jobs, programs that read their environment |
| Python library `pamx` | Python 3.9 or later; needs no other packages |
| PowerShell module `Pamx` | Windows PowerShell 5.1 and PowerShell 7 |

## Once in PAMX

1. People → Applications → Add application. Give it a name and the addresses it calls from
   (without addresses it has no access). Copy the client ID and the client secret.
2. Setup → Folders → the folder → Members → add the application.

The application can fetch what is in that folder and do nothing else. Every fetch is on the audit
trail.

## The command

```sh
pip install ./sdk/python          # or: pipx install ./sdk/python
pamx init --url https://pamx.example.com --client-id wxa_... --ca-file pamx-ca.pem
pamx get db-01 --user app         # prints the password
pamx get web-01 -f private_key    # an SSH key
pamx get db-01 --json             # everything about it
pamx run -e DB_PASSWORD=db-01/app -- ./start.sh
```

- `init` asks for the client secret, tries it, and saves it in `~/.pamx/config.json`: encrypted for
  this user on Windows, readable by this user only elsewhere. Without a file: `PAMX_URL`,
  `PAMX_CLIENT_ID`, `PAMX_CLIENT_SECRET` and `PAMX_CA_FILE`.
- `run` gives the program the passwords in its environment, never on its command line, and takes
  `PAMX_CLIENT_SECRET` out. `NAME=TARGET/USER#FIELD` picks another part, such as `#username`.
- Exit codes: 0 fine, 1 refused, 3 no such credential or not available now, 4 PAMX cannot be
  reached, 5 not set up right. `run` ends with the program's own code.
- A machine without internet: `python -m zipapp sdk/python -o pamx.pyz -m "pamx.cli:main"` makes
  one file to copy there; start it with `python pamx.pyz`.

## Python

```python
from pamx import Client, Refused

pamx = Client.from_env()          # or Client(url, client_id, client_secret, ca_file=...)

def connect():
    login = pamx.get("db-01", username="app")
    try:
        return database(login.address, login.username, login.password)
    except LoginFailed:           # PAMX may just have changed the password
        login = pamx.get("db-01", username="app", fresh=True)
        return database(login.address, login.username, login.password)
```

Make one client and keep it: it reuses its token and keeps credentials in memory for as long as
their folder allows. `Refused.code` says why PAMX refused; `Unreachable` and `ConfigError` are the
other two, and all are `PamxError`.

## PowerShell

```powershell
Import-Module .\sdk\powershell\Pamx
Connect-Pamx -Url https://pamx.example.com -Credential (Get-Credential)  # client ID and secret
$login = Get-PamxCredential db-01 -UserName app
Invoke-Command -ComputerName $login.Address -Credential $login.Credential { hostname }
```

For a scheduled task, save the sign-in once as the task's user with
`Get-Credential | Export-Clixml pamx.xml` and use `-Credential (Import-Clixml pamx.xml)`; Windows
encrypts it for that user on that machine. A private CA has to be in the Windows certificate store.

## Tests

`cd sdk/python && python -m unittest discover -s tests` (also tries the PowerShell module, where
there is a PowerShell). `Backend/tests/integration/provider/test_sdk.py` runs the library against
the real API.

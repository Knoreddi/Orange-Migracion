# Orange Jira Subscription Manager

Phase 1 is a local Streamlit application that reads a Jira subscription from one Microsoft 365 shared mailbox folder, previews up to four issue rows, and submits a test email only after a separate click. It does not call Jira APIs.

## Abrir la interfaz en Windows con doble clic

1. Instala Python 3.12 o posterior desde [python.org](https://www.python.org/downloads/windows/) y marca **Add python.exe to PATH** durante la instalación.
2. En GitHub, pulsa **Code → Download ZIP**. Extrae el ZIP en una carpeta de tu ordenador.
3. Dentro de esa carpeta, haz doble clic en **INICIAR_EN_WINDOWS.bat**. La primera vez instalará las dependencias; después abrirá la interfaz en tu navegador. Mantén abierta la ventana de comandos mientras uses la aplicación.

La interfaz necesita las credenciales de Microsoft Graph autorizadas para leer el buzón real. No las introduzcas en GitHub ni en este chat; escríbelas en los campos de la aplicación.

## Windows 11 setup (VS Code)

Install Python 3.12 or newer and open this folder in VS Code. In its PowerShell terminal:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
streamlit run app.py --server.address 127.0.0.1
```

If PowerShell blocks activation, use `.venv\Scripts\python.exe -m pip install -r requirements.txt` and `.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1` directly.

Fill `.env` locally or enter values in the sidebar. Never commit `.env`. Jira Base URL and Jira API Token are optional and unused in Phase 1. The test recipient is limited to `knoreddi@emeal.nttdata.com`.

## Microsoft 365 prerequisites

An administrator must register a confidential client application, grant Microsoft Graph **application** permissions `Mail.Read` and `Mail.Send` with admin consent, and scope mailbox access through Exchange application RBAC or the organization's approved mechanism. Obtain the Tenant ID, Client ID and Client Secret through your organization's approved process. The configured sender mailbox must permit the application to send. The app uses the client credentials flow with `https://graph.microsoft.com/.default`; it does not use a user's password.

The app resolves `ADT_SYNC/OrangeSouscription` using folder names, then lists matching messages in that folder. The subject must contain the configured filter and the Jira project key as a separate token. Select a message, click **Extract Subscription**, review the issue table, then click **Send Test Email**. If equally likely issue tables are found, select the correct candidate and extract again.

Graph's `202 Accepted` confirms that the send request was accepted; it does not verify delivery. A timeout or network error after send is reported as `SEND_UNCERTAIN` and is never retried automatically. `.orange_history/` records one attempt per source message, sender, recipient and selected data digest; it contains no credentials or original body. A repeated send for the same combination is blocked. Review delivery and history before intentionally removing a journal entry for a fresh attempt.

The application binds to localhost in the command above. It keeps tokens and credentials in memory for the running session only. Keep `.env` and your machine protected. The app does not display the original HTML body; it only renders an escaped preview of extracted rows.

## Tests

```powershell
python -m pytest -q
```

Tests use synthetic HTML and mocked Graph responses. They do not access corporate mailboxes or send email. Real authentication, mailbox access, extraction from a real Jira email, and send acceptance require authorized credentials and must be checked in the running app.

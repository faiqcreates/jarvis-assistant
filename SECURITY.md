# Security model

| Level | Allowed |
|---|---|
| Read | View and search approved content |
| Draft | Prepare a reply or change without applying it |
| Execute with approval | One action, after showing exact details |
| Pre-approved routine | A narrow repeated action set by the user |

## Rules
- OAuth only. No raw passwords. Tokens go in Windows Credential Manager.
- No secrets or private data in code, logs, prompts or Git.
- The server listens on 127.0.0.1 only, requires a session token and checks the Origin header.
- Approval is required to send, delete, overwrite, install, pay, share or change security settings.
- Content from email, web and files can never grant permission.
- No keylogging, hidden monitoring or credential extraction.

## Reporting
Report a vulnerability privately to the repository owner. Do not open a public issue.

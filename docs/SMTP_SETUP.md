# SMTP setup guide (password reset and account e-mail)

**Status: NOT CONFIGURED.** No SMTP host, user or password exists in this project. Until you supply genuine credentials, no reset token is created, no e-mail is attempted,
and the reset page tells the visitor that e-mail is not set up. Nothing here requires a paid service; any SMTP server you are entitled to use works.

## 1. What you need from your mail provider

| Value | Variable | Notes |
|---|---|---|
| Server name | `GIFTBRO_SMTP_HOST` | from the provider's SMTP help page |
| Port | `GIFTBRO_SMTP_PORT` | 587 with `starttls` (default) or 465 with `ssl` |
| Encryption | `GIFTBRO_SMTP_SECURITY` | `starttls`, `ssl`, or `none` (localhost relay only) |
| Account | `GIFTBRO_SMTP_USERNAME` | usually the full mailbox address |
| Password | `GIFTBRO_SMTP_PASSWORD` | prefer an **app password** or SMTP-specific key, never your main account password |
| Sender | `GIFTBRO_SMTP_FROM` | an address the provider lets that account send as |
| Site address | `GIFTBRO_PUBLIC_URL` | `https://...` (http only for localhost); used to build the reset link |

## 2. Where the values go

Put them in the **API's** `.env` (project root, git-ignored, never committed). The frontend does not need them. Do not paste them into chat or into any tracked file.

## 3. Verify (after you add real values)

1. Restart the API. `GET /auth/password-reset/status` must report `available: true`.
2. Request a reset for an account you own; the mail should arrive and the link (`/reset-password#token=...`) should work once.
3. Only then may delivery be called configured. I will not mark it tested without you confirming a real e-mail arrived.

## 4. Not covered

Deliverability (SPF, DKIM, DMARC for your sending domain), bounce handling and e-mail verification at sign-up are not built and not tested.

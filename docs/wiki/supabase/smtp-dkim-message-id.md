# Hosted Supabase auth mail fails DKIM when the relay adds a Message-ID after signing

**Origin:** Auth email deliverability on the hosted Supabase project (dev and production), custom SMTP via cPanel | 2026-11-30
**Tags:** supabase, custom SMTP, DKIM, DMARC, Message-ID, oversigning, relay, cPanel, Fabweb, bh=

> Gmail shows DKIM fail on Supabase auth mail when the SMTP relay inserts a `Message-Id` header after the message was signed. The DKIM key is not the problem: check the signed header list before the key.

---

## What it is

The hosted Supabase project sends auth email (sign-in codes, confirmations) through custom SMTP. The mailbox is a cPanel account `noreply@devteamagents.com` on `mail.astrotech.solutions`, port 587. Outbound mail leaves through the hosting provider's relay, `smtp-e.emailprotegido.com` (Fabweb). SPF authorises that relay through `include:_spf.srvhr.com.br`.

## How it works

| Stage | What happens |
|---|---|
| Supabase | Sends the message with no `Message-ID` header. |
| cPanel (Exim) | Signs with DKIM. `h=` lists `Message-ID`, so the signature covers a header that is absent at signing time. Exim oversigns, so any header added later also breaks the signature. |
| Relay | Adds `Message-Id: <...@smtp-e.emailprotegido.com>` after signing. The signed header no longer matches, so DKIM fails. |
| Gmail | Adds `SMTPIN_ADDED_MISSING@mx.google.com` on receipt. This does not break DKIM. |

Evidence from the failing messages:

- Gmail reported SPF pass, DKIM fail (`d=devteamagents.com`, `s=default`) and DMARC pass, the last through SPF alignment.
- The DKIM-Signature `bh=` body hash matched the one in Google's ARC-Message-Signature. The body was intact, so a header changed after signing.
- cPanel "Email Deliverability" reported the DKIM key as valid, and the published TXT record was well formed.

## Gotchas

- **Do not rotate the DKIM key first.** The key checks out. The failure comes from the header set at relay time.
- **Neither Supabase nor Cloudflare can fix this.** The Message-ID is added in the relay path, outside both.
- **The fix belongs to the relay operator.** The provider must generate the Message-ID before signing, or leave it out of the signed headers.
- **Status after the fix.** Fabweb adjusted the relay on 2026-11-30. A new test showed SPF, DKIM and DMARC pass.
- **Keep DMARC at `p=none` until DKIM passes** on live auth mail. Tightening the policy first turns a signing fault into rejected mail.
- **If a provider cannot fix this,** send auth mail through a transactional email service instead of a shared mailbox relay.

## References

- `infra/supabase/README.md`
- `docs/wiki/supabase/hosted-config-push.md` (custom SMTP is required for email OTP on hosted)

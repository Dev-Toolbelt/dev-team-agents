"""The page the loopback listener shows after the provider redirects the browser back.

Static by construction: the text comes from a fixed catalog, the language from a fixed whitelist
and nothing from the request is placed in the page. No script, no external fetch; the only
resources are the style block (allowed by hash) and the logo as a data URI.
"""

from __future__ import annotations

import base64
import hashlib

LANGUAGES = ("en", "pt")
DEFAULT_LANGUAGE = "en"

_STRINGS = {
    "en": {
        "ok": ("You're signed in", "You can close this tab and go back to Dev Team Agents."),
        "failed": ("Sign-in did not complete", "Go back to Dev Team Agents and try again."),
        "bad": ("Request not recognised", "This page only answers the sign-in redirect."),
    },
    "pt": {
        "ok": ("Login concluído", "Você pode fechar esta aba e voltar ao Dev Team Agents."),
        "failed": ("O login não foi concluído", "Volte ao Dev Team Agents e tente de novo."),
        "bad": ("Requisição não reconhecida", "Esta página só responde ao redirecionamento do login."),
    },
}

_ICONS = {
    "ok": '<svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" '
    'stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
    "failed": '<svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" '
    'stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M6 6l12 12M18 6L6 18"/></svg>',
    "bad": '<svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" '
    'stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M12 6.5v7M12 17.5v.01"/></svg>',
}

_STYLE = """
:root{color-scheme:light dark;--bg:#EEEDEA;--card:#FFFFFF;--ink:#1D1C1A;--muted:#5E5B56;\
--line:#D9D6D0;--band:#262626;--accent:#C65E26;--ok:#C65E26;--bad:#B3261E;--tint:#FBEDE4}
@media (prefers-color-scheme:dark){:root{--bg:#181818;--card:#262626;--ink:#F2F0EC;\
--muted:#B5B1AA;--line:#3A3A3A;--band:#1F1F1F;--tint:#3A2619;--bad:#F2877F}}
*{box-sizing:border-box}
html,body{height:100%;margin:0}
body{display:flex;align-items:center;justify-content:center;padding:24px;background:var(--bg);\
color:var(--ink);font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,\
sans-serif}
main{width:100%;max-width:420px;background:var(--card);border:1px solid var(--line);\
border-radius:12px;overflow:hidden;box-shadow:0 8px 28px rgba(0,0,0,.14)}
header{display:flex;justify-content:center;padding:22px 24px;background:var(--band);\
border-bottom:3px solid var(--accent)}
header img{display:block;width:160px;height:auto}
section{padding:32px 28px 36px;text-align:center}
.icon{display:inline-flex;align-items:center;justify-content:center;width:56px;height:56px;\
margin-bottom:18px;border-radius:50%;background:var(--tint);color:var(--ok)}
.failed .icon,.bad .icon{color:var(--bad);background:transparent;border:2px solid var(--bad)}
h1{margin:0 0 8px;font-size:22px;line-height:1.25;font-weight:650}
p{margin:0;color:var(--muted)}
"""
_CSP_TEMPLATE = (
    "default-src 'none'; style-src 'sha256-{digest}'; img-src data:; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)

_LOGO_PNG_BASE64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAUAAAACACAMAAABN0UCYAAAAwFBMVEVHcEzHXibGXibAXyG3ZRyxVwzGXiXGXib/"
    "///////////////////////////////////////////FXib////GXSb////////LYCb////GXib////////HXib/"
    "///////////////////////////////////////////////////////////////////////////HXib////////H"
    "XiXGXiXGXibGXibHXibCgAD////NYSfLYCfHXibKYCfIXyaUfFXFAAAAOnRSTlMAu98QCQPTxRwI0xH87ALx3Bb3"
    "PwV4LcoaoKsll+dsgkuxNuHCqmNF5pA8iVK6QAxa9nR7lCxjUswCj7NKhAAAEGFJREFUeNrsnOeCqjgYhtGxF1RE"
    "sSv2NvYyisD939WmAUmEM4LjrHuW95eDA4Qn+Uq+BAUhVKhQoUKFChUqVKhQoUKFChXqWcWOZb861uIhN6KPSmKr"
    "+9V2m6zEQnZA8dqXZpgBpGmRjxAfMN+IpgMY/qXrWuMS8hPOhm5uGxW/OkSAHZvlkJ/QAAPwFOTEiqFrydANxhKG"
    "kQiEIfZ1043z/x5gLWpqjcDGf/v63w/BWjswwFjkLxuCx0bj0GhUfg0gHIJaJFA+HStT8ej8LtlQ2YDZReP3AEIv"
    "GCQQx49JOnEyv8pvY40gNzv8HkDhdNODnHyMgiTSTshBm9vH95iSRQ3QmF80YXhHc+v/4WHmZGwtAYQBHcGPT8q+"
    "AEDj9FMA0/Nqs5n9JhfUfA95MAABs/bJLkucQb9v38OIwaRM18s/BbBzlQqFzgMs/A5BSJ2yk8spSC+8RAcA0K9F"
    "eQKUh9frVaq6fCPKQM4ttUgt7kc13u5BKmpuy/FfFDcKKkena812zTLo8uHjCYBiVQIAFdmFbD2TySiE7LFt6EY7"
    "6Ucg1HF3BL1gbr+Sv6fIiXXJ7QNGCGzBiGJqtRPIFM7PjMAd4Hfduw1NBX6zsgIxiAHmzY9M3eBcXg1EZX/XeFIa"
    "bQGAgKltG+ULSARNMrc6HqLagxmGF0BvC0YAc33bo221m+FHoPl8oCsnNM34RWm6A/BSgZEDIIyc48ClaxHh4xzZ"
    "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"
)

_TEMPLATE = (
    '<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
    '<meta name="viewport" content="width=device-width, initial-scale=1">'
    '<meta name="color-scheme" content="light dark">'
    "<title>{title}</title><style>{style}</style></head>"
    '<body><main class="{state}"><header><img alt="Dev Team Agents" src="data:image/png;base64,{logo}">'
    '</header><section><div class="icon">{icon}</div><h1>{title}</h1><p>{body}</p></section>'
    "</main></body></html>"
)


def style_digest():
    return base64.b64encode(hashlib.sha256(_STYLE.encode("utf-8")).digest()).decode("ascii")


def content_security_policy():
    return _CSP_TEMPLATE.format(digest=style_digest())


def pick_language(accept_language):
    """The first whitelisted language the header lists, by its order of appearance."""
    for part in (accept_language or "")[:256].split(","):
        tag = part.split(";", 1)[0].strip().lower()
        primary = tag.split("-", 1)[0]
        if primary in LANGUAGES:
            return primary
    return DEFAULT_LANGUAGE


def render(state, accept_language=None):
    lang = pick_language(accept_language)
    title, body = _STRINGS[lang][state]
    return _TEMPLATE.format(
        lang=lang,
        state=state,
        title=title,
        body=body,
        style=_STYLE,
        icon=_ICONS[state],
        logo=_LOGO_PNG_BASE64,
    )

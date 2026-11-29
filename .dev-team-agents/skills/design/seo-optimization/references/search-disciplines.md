# Search Disciplines — SEO, AEO, GEO, AIO, SXO, AX

Load when a user, a brief or a third-party framework uses these acronyms, or asks what each one covers. It maps each term to what a primary source actually says and to the section of this skill that owns the practice, so a request phrased in any of them lands on the same rules. Sources were last verified 2026-11-27.

## The acronyms

Only one of these terms is defined by a search engine operator. The others are industry labels: use them to understand a request, never as a separate checklist with its own rules.

| Term | Expansion | Who defines it | What it maps to here |
|---|---|---|---|
| SEO | Search engine optimization | Google, Bing | This whole skill |
| AEO | Answer engine optimization | No operator. Google treats it as ordinary SEO ([AI optimization guide](https://developers.google.com/search/docs/fundamentals/ai-optimization-guide)) | § AI Search; featured-snippet controls in `search-appearance.md` |
| GEO | Generative engine optimization | An academic paper ([Aggarwal et al., KDD 2024](https://arxiv.org/abs/2311.09735)). Bing calls its AI Performance report an early step toward GEO tooling, without defining the term. Google treats it as ordinary SEO | § AI Search; `answer-engines.md`, `ai-crawlers.md` |
| AIO | "AI optimization", sometimes used for AI Overviews | No operator definition found | § AI Search; `agent-readiness.md` |
| SXO | Search experience optimization | No operator definition found | § Core Web Vitals, § On-Page SEO, `content-quality.md`, `page-type-playbook.md` |
| AX | Agent experience | A product-industry term ([Biilmann, 2025](https://biilmann.blog/articles/introducing-ax/)): the experience AI agents have as users of a product | `agent-readiness.md` |

**The GEO paper's numbers are not search-engine measurements.** Its headline "up to 40%" visibility gain was measured on a simulated engine (top-5 Google results summarized by gpt-3.5-turbo), with a 200-query check on Perplexity. Never quote it as an expected uplift; § AI Search § Rejected third-party claims already covers this.

## What each one can be tracked by

| Term | Real signal | Source |
|---|---|---|
| SEO | Impressions, clicks and position in Search Console; Bing Webmaster Tools | `monitoring.md` |
| AEO / AIO (Google) | AI Overviews and AI Mode are counted in the Search Console Performance report (Web search type); the generative AI performance report is in § AI Search § Measuring | [AI features](https://developers.google.com/search/docs/appearance/ai-features) |
| GEO (Bing, Copilot) | Bing Webmaster Tools AI Performance (preview): citations, cited pages, a sample of grounding queries. Bing states the counts do not indicate ranking or authority | [Bing blog, 2026-02-10](https://blogs.bing.com/webmaster/February-2026/Introducing-AI-Performance-in-Bing-Webmaster-Tools-Public-Preview) |
| GEO (ChatGPT, Claude, Perplexity) | Referral traffic in the site's own analytics. No operator publishes citation data | `answer-engines.md` |
| SXO | Core Web Vitals field data in the Good band at p75, and the site's own conversion events | § Core Web Vitals |
| AX | Whether an agent completes the task, tested against raw HTML and the real flow | `agent-readiness.md` |

A third-party "AI visibility" or "times you're named" score is the tool's own model, not an engine's data (§ AI Search § Measuring).

## Common framework items, mapped

Frameworks that split search into these acronyms list items like the ones below. Each one either maps to an existing rule or has no primary-source backing.

| Item | Position | Owner |
|---|---|---|
| Technical health, on-page basics | Core SEO | § Technical SEO Checklist, § On-Page SEO Checklist |
| Topic coverage | Helpful, people-first content; never one page per query variant (scaled content abuse) | `content-quality.md` |
| Clear brand facts, same facts everywhere | Name the entity in full near the top; keep name, address and phone identical across the site and the Business Profile | § AI Search § What works; NAP in `schema-ecommerce-local.md` |
| Backlinks and mentions, mentions on trusted sites | Advisory, never gated; seeking inauthentic mentions is spam | § Off-Page Signals, § AI Search (counterproductive) |
| Local SEO, reviews | Google ranks local results on relevance, distance and prominence; review count and ratings feed prominence; ranking cannot be bought ([GBP help](https://support.google.com/business/answer/7091)) | This file; NAP consistency in `schema-ecommerce-local.md` |
| Featured snippets | Chosen by Google; cannot be marked up or requested. Opt-out controls live in the owner file ([featured snippets](https://developers.google.com/search/docs/appearance/featured-snippets)) | This file; snippet controls in `search-appearance.md` |
| People Also Ask | No opt-in or markup; Google says sites cannot control it ([visual elements gallery](https://developers.google.com/search/docs/appearance/visual-elements-gallery)) | This file |
| FAQ sections | An FAQ section can still help readers; the FAQ rich result is retired — status and date in the owner file | `schema-status.md` |
| Answer-first pages, questions by persona and stage, scannable content | Answer the reader's question early; meaningful headings, front-loaded paragraphs, lists. Users scan in F and layer-cake patterns ([NN/g, 2020](https://www.nngroup.com/articles/how-people-read-online/)). Google needs no special writing style | § AI Search § What works, `content-quality.md` |
| Voice answers | `speakable` is beta, US English Google Home only, for news ([speakable](https://developers.google.com/search/docs/appearance/structured-data/speakable)). No other voice markup exists | This file |
| AI citations, recommendation tracking | Eligibility only; no engine publishes a citation formula. Track with the signals above | `answer-engines.md` |
| Reddit and YouTube | Platform presence is marketing, outside this skill; never seed inauthentic posts | § Off-Page Signals |
| Crawler access, text AI can read | Per-bot `robots.txt` rules; content present in raw HTML | `ai-crawlers.md`, `agent-readiness.md` |
| Structured data | For rich results only; no AI-specific structured data exists | § Structured Data, § AI Search § Not needed for Google |
| AI Overviews, Google AI Mode | No extra requirement beyond being indexed with a snippet | § AI Search § Eligibility |
| Intent match | Content that gives substantial value against other results for the query | `content-quality.md` |
| Fast mobile pages | Core Web Vitals and mobile rendering | § Core Web Vitals |
| Conversion, proof near the button, return visits | UX and conversion work, not a ranking factor; no primary source ties trust-signal placement to search. Route to `ui-ux-designer`; never invent testimonials or metrics | — |
| Works for AI agents (AX) | Semantic HTML, real links and forms, no JS-only content | `agent-readiness.md` |

## Reporting

- Report every finding under the existing gate sections. Never add an AEO, GEO, AIO or SXO verdict of its own.
- When a user asks for "GEO" or "AEO" work, say once that Google treats it as SEO and run the normal audit.

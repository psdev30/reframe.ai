# Reframe — Wording Rules v1

**Purpose:** Concrete phrasing rules for Reframe's live badge, 1-line takeaway, and expandable receipts. Designed to be blunt and useful for users, legally defensible, and directly usable in LLM prompts and UI mocks.

---

## 1. The 6 Hard Rules

1. **Plain English first, receipts on tap.**
   - **Badge:** 2–4 words max (*`Paid promo`*, *`Pharma payments`*, *`Daily Wire host`*, *`Co-founder`*). It shows before the takeaway, so it must be true on its own: if the tie is over or is a dispute, it says so.
   - **Takeaway:** 1 plain sentence stating the documented fact. Never hide the obvious behind lawyer-speak (*"may have a material connection"*).
   - **Receipts:** Dated primary links right underneath on tap.

2. **State the tie — never the motive.**
   - Give the user the verified context and let *them* connect it to the Reel.
   - Never claim *why* a creator made a Reel unless the Reel itself explicitly says it's a paid ad.

3. **Primary receipts only — no gossip.**
   - **Allowed:** (1) Direct verifiable ties (filings, official bios, employers, Open Payments, FEC, Senate LDA, FARA, agency signings), (2) **reputable, named-source journalism** (NYT, AP, Reuters, WSJ, Bloomberg, ProPublica, STAT, trade press reporting verifiable deals, filings, or appearances), and (3) direct, verifiable **first-party statements/appearances** from the creator themselves (their own posts, interviews, podcasts, rallies — linked directly).
   - **Banned:** Secondhand hearsay, Twitter/Reddit drama, *"people say..."*, *"allegedly"*, *"rumored"*.

4. **Always include time & scale.**
   - Attach the year or date range (`2025`, `2022–present`, `former, 2019–2021`). If the source gives none, the server adds `(checked in 2026)`. Never write `as of 2026` unless the source gives that year: it makes an old tie look current.
   - Show the actual dollar amount or role so a \$250 donation doesn't read like a \$500,000 retainer.

5. **Match phrasing strength to evidence strength — stay silent on Level 0.**
   - Don't force everything into "full label or silence." Use the 4-level scale below so a single verified appearance gets stated as a fact, material ties get framed as documented ties, and only weak/unverified stuff stays silent.
   - If the user taps manually when nothing is found: *"Nothing documented found in public records. This does not mean no ties exist."* Never say *"Clean"*, *"Independent"*, or *"No conflicts"*.
   - If the user taps manually and the lookup fails: *"The lookup did not finish. Try again in a minute."* Never say that nothing was found, and don't show the "No record" tag.

6. **Claim & relevance gate — stay silent when nobody is peddling anything.**
   - **Gate 1 (Claim / Persuasion):** Only trigger on Reels making a claim, taking a stance, framing news/policy, or pitching a product/service. Pure entertainment, banter, comedy, sports highlights, or music stays **100% silent** (skip cold lookups).
   - **Gate 2 (Relevance):** A documented creator tie only surfaces if it connects to *what's being said* (e.g., pharma payments on a health/drug Reel, not a vacation clip; Disney ownership on a Disney/streaming Reel, not studio banter).

---

## 2. Evidence Strength Scale (Defining "Weak" vs. Strong)

| Level | What Qualifies | Example | How Reframe Phrases It |
|---|---|---|---|
| **0 — Weak / Unverified** *(Stay silent)* | Unverified identity / common-name collision; secondhand gossip or TMZ/Reddit rumors (*"people say..."*); anonymous tips; isolated social-media likes/follows with no context; outdated minor ties with no relevance. | *"Rumored on Reddit to be secretly paid by Brand Y"* | **No badge.** Do not surface. |
| **1 — Single verified signal** | One verifiable primary event, appearance, or public statement (photo/video/filing/first-party post) — real, but not enough for a permanent ideological or commercial label. | Mason Rudolph appearing on stage at a Trump rally (verified video/news, 2024). | **State the specific verified event plainly:** *"Appeared at a Trump rally (2024)"* (let the user weigh it — don't overclaim a full label). |
| **2 — Multiple / material ties** | Direct, documented smoke without an explicit self-label: FEC donations, PAC/lobbying filings, CMS Open Payments, multiple appearances, or recurring sponsor codes. | Donated \$3,300 to Campaign X (FEC) + spoke at a PAC event. | **Frame as documented/strong ties:** *"Documented ties to [Movement/Org]"* or *"Strong ties to [X]"* + list the dated receipts. |
| **3 — Explicit / unmistakable** | Official paid role, ownership/co-founder status, disclosed ad/sponsorship, or repeated vocal first-party advocacy (e.g., going on podcasts actively championing a movement). | Daily Wire host, company co-founder, or repeatedly campaigning for MAGA on podcasts. | **Say it straight:** *"MAGA-aligned"*, *"Daily Wire host"*, *"Paid by Brand X"*, *"Co-founded by Y"*. |

---

## 3. Templates by Tie Type

| Category | Badge (2–4 words) | 1-Line Takeaway Template | Receipt Format |
|---|---|---|---|
| **In-post Ad / Sponsor** | `Paid promo` | *Disclosed paid partnership with [Brand] in this post.* | Post caption / IG Ad label (date) |
| **Ownership / Equity** | `Co-founder` / `Owner` | *Co-founded [Company] ([year]–present).* | Company filing / Wikidata / creator bio (date) |
| **Medical / Pharma (CMS)** | `Pharma payments` | *Received \$[Amount] in [consulting/speaking] fees from [Company] (CMS Open Payments, [year]).* | CMS Open Payments NPI record (year) |
| **Political / Media Network** | `[Network] host` / `[Movement]-aligned`\* | **Level 3:** *Host at [Network] ([year]–present).* / **Level 2:** *Documented ties to [Movement] (donated \$[Amount] + spoke at [Event], [year]).* / **Level 1:** *Appeared at [Event] ([date]).* | Wikidata / FEC / primary video or post link (date) |
| **Political Donations (FEC)** | `Campaign donor` | *Donated \$[Amount] to [Candidate/PAC] (FEC, [year]).* | OpenFEC filing link (date) |
| **Institutional / Lobbying** | `Lobbies Congress` / `[Org] fellow` | *Fellow at [Org], which reported \$[Amount] in lobbying expenses for [quarter] (Senate LDA, [year]).* | Org bio + Senate LDA filing (year) |
| **Foreign Agent (FARA)** | `FARA-linked org` | *Works with [Org/Firm], registered under FARA for [Foreign Principal] ([year]).* | DOJ FARA registration (date) |
| **Representation / Agency** | `Rep: [Agency]` | *Represented by [Agency] (signed [year]).* | Trade-press signing / agency email (date) |

*\*Reserve Level 3 direct labels (`[Movement]-aligned`) for explicit/repeated first-party advocacy or official roles; use Level 2 ("Documented/strong ties") for material filings/donations without a self-label, and Level 1 (state the literal event) for a single verified appearance.*

---

## 4. Good vs. Bad Examples

| Scenario | ❌ Bad (Why) | ✅ Good |
|---|---|---|
| Doctor praising a weight-loss drug | *"Shilling for Big Pharma — paid to push Ozempic."* (Claims motive / defamation) | **`Pharma payments`** — *Received \$18,400 in speaking & consulting fees from Novo Nordisk (CMS Open Payments, 2025).* |
| Finance creator talking about a trading app | *"This creator may have a potential commercial relationship with AppX."* (Bureaucratic legalese) | **`Paid promo`** — *Sponsored by AppX (affiliate code in caption; 3 prior paid posts in 2026).* |
| Political commentator on election news | *"Right-wing propagandist pushing a MAGA agenda."* (Editorializing / motive) | **`Daily Wire host`** — *Host at The Daily Wire (2022–present); spoke at Turning Point USA (2025).* |
| Athlete spotted at a political rally | *"MAGA activist."* (Overclaims from one event) | **`Rally appearance`** — *Appeared on stage at a Trump rally (Oct 2024).* |
| Think-tank analyst on energy policy | *"Funded by oil companies to deny climate change."* (Infers motive) | **`Think tank fellow`** — *Senior fellow at Org X; Org X reported \$380K in lobbying expenses for Q4 2025 (Senate LDA, 2025).* |
| Creator rumored on Reddit to have a secret brand deal | *"Rumored to be secretly paid by Brand Y."* (Secondhand gossip) | *(No badge — Level 0, stay silent until primary receipt exists.)* |
| Creator with no public ties found | *"Verified independent — no conflicts found."* (False reassurance) | *(No badge. On manual tap: "Nothing documented found in public records. This does not mean no ties exist.")* |
| Sports desk banter on `@espn` | *"Disney-owned media — Owned 80% by Walt Disney Co."* (Noise / no claim being made) | *(No badge — Gate 1 silent: banter/entertainment, not making a claim or pitch.)* |

---

## 5. Banned Words & Phrases (Prompt Guardrail)

Never output:
- **Motive / editorializing:** `because`, `paid to say`, `paid off`, `shill`, `grifter`, `propaganda`, `biased`, `pushing an agenda`, `corrupt`, `bought`, `conflict of interest` (describe the actual tie instead)
- **Gossip / hedging:** `allegedly`, `rumored`, `people say`, `critics claim`, `reportedly linked`, `accused of`
- **Bureaucratic filler:** `may have a material connection`, `potential affiliation`, `could be influenced by`
- **Misread lobbying filings:** `lobbying payments`, `payments to Congress` / `to the Senate` (lobbying money goes to staff and firms; say `reported $X in lobbying expenses for Q4 2025`, using one amount from the linked filing with its quarter, never a sum). Add `on topics including X` only in a sentence about the organization itself, and only for official topic areas listed on that filing, and never say which side the organization took
- **Unproven effects:** `influencing`, `shaping policy`, `swaying` (a filing shows money spent, not what it achieved). Word-for-word quotes from a web page are exempt.
- **False clearance:** `clean` (except the official topic `Clean Air and Water`), `unbiased`, `independent`, `no conflicts`, `trustworthy`

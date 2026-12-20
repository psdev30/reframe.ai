# Reframe — Wording Rules v1

**Purpose:** Concrete phrasing rules for Reframe's live badge, 1-line takeaway, and expandable receipts. Designed to be blunt and useful for users, legally defensible, and directly usable in LLM prompts and UI mocks.

---

## 1. The 5 Hard Rules

1. **Plain English first, receipts on tap.**
   - **Badge:** 2–4 words max (*`Paid promo`*, *`Pharma payments`*, *`Daily Wire host`*, *`Co-founder`*).
   - **Takeaway:** 1 plain sentence stating the documented fact. Never hide the obvious behind lawyer-speak (*"may have a material connection"*).
   - **Receipts:** Dated primary links right underneath on tap.

2. **State the tie — never the motive.**
   - Give the user the verified context and let *them* connect it to the Reel.
   - Never claim *why* a creator made a Reel unless the Reel itself explicitly says it's a paid ad.

3. **Primary receipts only — no gossip.**
   - **Allowed:** (1) Direct verifiable ties (filings, official bios, employers, Open Payments, FEC, Senate LDA, FARA, agency signings), and (2) direct, verifiable **first-party statements/appearances** from the creator themselves (their own posts, interviews, podcasts, rallies — linked directly).
   - **Banned:** Secondhand hearsay, Twitter/Reddit drama, *"people say..."*, *"allegedly"*, *"rumored"*.

4. **Always include time & scale.**
   - Attach the year or date range (`2025`, `2022–present`, `former, 2019–2021`).
   - Show the actual dollar amount or role so a \$250 donation doesn't read like a \$500,000 retainer.

5. **Silence when weak or unverified.**
   - Unverified identity, thin tie, or nothing found → **no badge**.
   - If the user taps manually: *"Nothing documented found in public records. This does not mean no ties exist."* Never say *"Clean"*, *"Independent"*, or *"No conflicts"*.

---

## 2. Templates by Tie Type

| Category | Badge (2–4 words) | 1-Line Takeaway Template | Receipt Format |
|---|---|---|---|
| **In-post Ad / Sponsor** | `Paid promo` | *Disclosed paid partnership with [Brand] in this post.* | Post caption / IG Ad label (date) |
| **Ownership / Equity** | `Co-founder` / `Owner` | *Co-founded [Company] ([year]–present).* | Company filing / Wikidata / creator bio (date) |
| **Medical / Pharma (CMS)** | `Pharma payments` | *Received \$[Amount] in [consulting/speaking] fees from [Company] (CMS Open Payments, [year]).* | CMS Open Payments NPI record (year) |
| **Political / Media Network** | `[Network] host` / `[Movement]-aligned`\* | *Host at [Network] ([year]–present).* / *Publicly endorsed [Candidate/Movement] ([year]) and spoke at [Event] ([date]).* | Wikidata / primary video or post link (date) |
| **Political Donations (FEC)** | `Campaign donor` | *Donated \$[Amount] to [Candidate/PAC] (FEC, [year]).* | OpenFEC filing link (date) |
| **Institutional / Lobbying** | `Lobbies Congress` / `[Org] fellow` | *Fellow at [Org], which spent \$[Amount] lobbying Congress on [issue] (Senate LDA, [year]).* | Org bio + Senate LDA filing (year) |
| **Foreign Agent (FARA)** | `FARA-linked org` | *Works with [Org/Firm], registered under FARA for [Foreign Principal] ([year]).* | DOJ FARA registration (date) |
| **Representation / Agency** | `Rep: [Agency]` | *Represented by [Agency] (signed [year]).* | Trade-press signing / agency email (date) |

*\*Only use a plain-English ideological label (e.g., `MAGA-aligned`, `Progressive activist`) when backed by **multiple direct first-party receipts** (e.g., creator's own endorsements, official campaign/PAC roles, or aligned media network employment) — never from a single vague quote or third-party label.*

---

## 3. Good vs. Bad Examples

| Scenario | ❌ Bad (Why) | ✅ Good |
|---|---|---|
| Doctor praising a weight-loss drug | *"Shilling for Big Pharma — paid to push Ozempic."* (Claims motive / defamation) | **`Pharma payments`** — *Received \$18,400 in speaking & consulting fees from Novo Nordisk (CMS Open Payments, 2025).* |
| Finance creator talking about a trading app | *"This creator may have a potential commercial relationship with AppX."* (Bureaucratic legalese) | **`Paid promo`** — *Sponsored by AppX (affiliate code in caption; 3 prior paid posts in 2026).* |
| Political commentator on election news | *"Right-wing propagandist pushing a MAGA agenda."* (Editorializing / motive) | **`Daily Wire host`** — *Host at The Daily Wire (2022–present); spoke at Turning Point USA (2025).* |
| Think-tank analyst on energy policy | *"Funded by oil companies to deny climate change."* (Infers motive) | **`Think tank fellow`** — *Senior fellow at Org X; Org X spent \$380K lobbying Congress on energy policy (Senate LDA, 2025).* |
| Creator rumored on Reddit to have a secret brand deal | *"Rumored to be secretly paid by Brand Y."* (Secondhand gossip) | *(No badge — stay silent until primary receipt exists.)* |
| Creator with no public ties found | *"Verified independent — no conflicts found."* (False reassurance) | *(No badge. On manual tap: "Nothing documented found in public records. This does not mean no ties exist.")* |

---

## 4. Banned Words & Phrases (Prompt Guardrail)

Never output:
- **Motive / editorializing:** `because`, `paid to say`, `paid off`, `shill`, `grifter`, `propaganda`, `biased`, `pushing an agenda`, `corrupt`, `bought`, `conflict of interest` (describe the actual tie instead)
- **Gossip / hedging:** `allegedly`, `rumored`, `people say`, `critics claim`, `reportedly linked`, `accused of`
- **Bureaucratic filler:** `may have a material connection`, `potential affiliation`, `could be influenced by`
- **False clearance:** `clean`, `unbiased`, `independent`, `no conflicts`, `trustworthy`

# Reframe — Wording Guide

**Two kinds of note:** the principles below are for creator ties. [Claim Context](#claim-context) has its own at the end.

**Purpose:** Short style and safety principles for the AI researcher and verifier prompts. There are no fixed badge templates and no Python regex word banlists.

## Core Principles

1. **Specific badge (2–4 words).**
   - Name the actual company, payer, or group when possible (for example: `Paid by Novo Nordisk`, `Function Health co-founder`, `Former Acme advisor`).
   - Avoid vague generic labels like `Pharma payments` or `Co-founder tie`.
   - The badge shows before the viewer taps, so it must be true on its own. Mark past roles clearly (`former`).
   - On an organization's own account, say what it is (`Progressive media company`), never only its name. The panel has the specifics. A political label needs a source.

2. **One plain-English takeaway.**
   - State the documented fact in one short sentence with the year/timeframe and amount when available.
   - Skip lawyer-speak like *"may have a material connection."*

3. **Facts only — never motive or unproven effects.**
   - Describe the payment, ownership, or role, and let the viewer connect the dots.
   - For an indirect tie, state exactly who holds the role. A spouse of a founder may have no ownership stake. Avoid unnecessary personal details.
   - Never guess why a creator posted, and never claim lobbying money changed an outcome.

4. **Credible sources only — no gossip.**
   - Primary filings, official bios, Wikipedia, or reputable named-source journalism.
   - Never cite Reddit, TMZ, rumors, or anonymous hearsay.

5. **Never give false clearance.**
   - When nothing relevant is verified, stay silent on screen.
   - On manual tap only: *"Nothing documented found in public records. This does not mean no ties exist."*
   - Never call a creator *"clean,"* *"unbiased,"* or *"no conflicts."*

6. **What goes on the badge.**
   - If a clear fact corrects the claim, such as an overstated cure, that is the badge. The panel gives the specifics and better sources first, then any tie.
   - If several claims are seriously misleading, the badge is `Several claims need context`. The panel corrects each one on its own line. If only one is, name it.
   - If a claim is only partly true, or has real evidence but is not settled, that is a gray badge. Any tie, even a strong one, goes in the panel, unless they recommend something they earn from without saying so. Then the tie is the badge and the evidence goes in the panel (D176). Never use gray to confirm a plain fact (D146, D155).
   - If every claim checks out or is only an opinion, show nothing, not even a tie (D143, D157). Two exceptions show a strong tie: they recommend something they earn from without saying so (D147, D150), or everything is opinion and the advice could lead viewers to something they sell (D159).
   - If data contradicts the part of a claim that can be measured, that is the badge, even when people argue about the cause. State only what was measured. The panel says that the cause is debated.
   - If the evidence itself does not lean either way, a strong tie is the badge. The panel says so plainly, above the tie. Strong means they gain, in any way, when viewers agree with the claim.
   - The panel always explains the claim first, then the tie.
   - Sharing a field is a loose tie, such as a clinic founder saying food is healthy. It only goes in the panel, under a note about the claim.

7. **Badge color shows how serious the finding is.** Orange: a clear fact corrects the claim. Violet: a tie, or strong language that no single fact settles. Gray: very reasonably defensible. There is some real evidence, though not conclusive, and the broader idea is sound. Also gray: a stated fact is clearly wrong, but the main point still holds (D140). A wrong claim with a strong tie is a two-color capsule: the claim on the orange left half, the tie on the violet right half. Android still shows amber and blue (D175). Never rely on color alone: the words must say it too.

## Claim Context

A note about the claim itself, whoever made it. The prompts are in `claim_context.py`.

1. **Say what the evidence shows, not a verdict.** `No proof it cures`, never `False`, `Misinformation` or `Debunked`. No generic labels such as `Fact check`, except `Several claims need context` when two or more are corrected, and `This claim needs context` when the drafted badge would repeat the false claim.
2. **Only when it corrects a wrong impression.** Say nothing about an opinion, a joke or a figure that is close enough. A fact that is plainly wrong while the main point holds gets a gray badge with the right fact (`Closer to 15 cigarettes`). The other gray badge says what evidence there is (`Short walks help too`) and that it is not conclusive, never `True`, `Verified` or praise.
3. **Never overstate.** "Not proven" is different from "disproven".
4. **About the claim, never the person.** Do not guess whether they meant to mislead.
5. **Bullets, not a paragraph.** One sentence per bullet. When several claims are corrected, one bullet each. A single sentence needs no bullet.
6. **Silence is not approval.** Never say a claim is true or checked because no note was found.

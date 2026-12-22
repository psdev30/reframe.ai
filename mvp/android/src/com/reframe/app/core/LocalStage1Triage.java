package com.reframe.app.core;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Pure-Java port of Stage 0 deterministic fast-path and Stage 1 heuristic triage
 * from spikes/claim-first-pipeline/stage1.py and Stage 0 verdict from stage2.py.
 * Raw CC text NEVER leaks into claimQuery.
 */
public final class LocalStage1Triage {
    public static final String MANUAL_TAP_EMPTY_TAKEAWAY =
            "Nothing documented found in public records. This does not mean no ties exist.";

    private static final Set<String> BRAND_STOP_WORDS = new HashSet<String>(Arrays.asList(
            "for", "to", "in", "on", "at", "and", "or", "use", "link",
            "today", "now", "right", "because", "check", "get", "try",
            "my", "the", "this", "that", "is", "are", "with"));

    private static final Pattern COLLAB_SPLIT = Pattern.compile("\\s+and\\s+", Pattern.CASE_INSENSITIVE);

    private static final List<Pattern> DISCLOSURE_BRAND_PATTERNS = Arrays.asList(
            Pattern.compile(
                    "\\bpaid\\s+partnership\\s+with\\s+([A-Za-z0-9][A-Za-z0-9&.'\\-]*(?:\\s+[A-Za-z0-9][A-Za-z0-9&.'\\-]*){0,2})",
                    Pattern.CASE_INSENSITIVE),
            Pattern.compile(
                    "\\bsponsored\\s+by\\s+([A-Za-z0-9][A-Za-z0-9&.'\\-]*(?:\\s+[A-Za-z0-9][A-Za-z0-9&.'\\-]*){0,2})",
                    Pattern.CASE_INSENSITIVE),
            Pattern.compile(
                    "\\bbrought\\s+to\\s+you\\s+by\\s+([A-Za-z0-9][A-Za-z0-9&.'\\-]*(?:\\s+[A-Za-z0-9][A-Za-z0-9&.'\\-]*){0,2})",
                    Pattern.CASE_INSENSITIVE));

    private static final List<Pattern> DISCLOSURE_FLAG_PATTERNS = Arrays.asList(
            Pattern.compile("(?:^|\\s)#ad\\b", Pattern.CASE_INSENSITIVE),
            Pattern.compile("(?:^|\\s)#sponsored\\b", Pattern.CASE_INSENSITIVE),
            Pattern.compile("(?:^|\\s)#paidpartnership\\b", Pattern.CASE_INSENSITIVE),
            Pattern.compile("\\bpaid\\s+partnership\\b", Pattern.CASE_INSENSITIVE),
            Pattern.compile("\\baffiliate\\s+link\\b", Pattern.CASE_INSENSITIVE),
            Pattern.compile("\\bcommission\\s+earned\\b", Pattern.CASE_INSENSITIVE),
            Pattern.compile(
                    "\\buse\\s+(?:my\\s+)?(?:promo\\s+|discount\\s+)?code\\s+([A-Z0-9]{3,16})\\b",
                    Pattern.CASE_INSENSITIVE));

    private static final Pattern HASHTAG_PATTERN = Pattern.compile("#\\S+");
    private static final Pattern WORD_TOKEN_PATTERN = Pattern.compile("[A-Za-z0-9]{2,}");

    private static final Map<String, List<TopicRule>> DOMAIN_TOPICS;
    private static final List<EntityRule> ENTITY_PATTERNS;
    private static final List<Pattern> BANTER_PATTERNS;
    private static final Map<String, String> DOMAIN_LABELS;

    static {
        Map<String, List<TopicRule>> topics = new LinkedHashMap<String, List<TopicRule>>();
        topics.put("health_pharma", Arrays.asList(
                rule("\\b(ozempic|wegovy|semaglutide)\\b", "GLP-1 weight-loss drugs", 3),
                rule("\\b(mounjaro|tirzepatide|glp-?1)\\b", "GLP-1 medication", 3),
                rule("\\b(weight[- ]loss\\s+drugs?|obesity\\s+drugs?)\\b", "weight-loss drugs", 3),
                rule("\\b(statins?|cholesterol\\s+meds?|blood\\s+pressure\\s+meds?)\\b", "prescription heart medication", 3),
                rule("\\b(vaccines?|mrna|booster|immunization)\\b", "vaccines", 3),
                rule("\\b(fda|clinical\\s+trials?|big\\s+pharma|pharmaceuticals?|prescription)\\b", "pharma regulation", 2),
                rule("\\b(peptides?|insulin|metformin|ssri|antidepressants?|hormone\\s+therapy|testosterone)\\b", "prescription therapy", 2),
                rule("\\b(supplements?|magnesium|creatine|collagen|electrolytes?|greens\\s+powder|seed\\s+oils?)\\b", "nutrition supplements", 2),
                rule("\\b(side\\s+effects?|dosage|patients|prescribe|blood\\s+sugar|gut\\s+health)\\b", "medical guidance", 1)));
        topics.put("politics_policy", Arrays.asList(
                rule("\\b(jd\\s+vance|pete\\s+hegset+h|donald\\s+trump|trump|biden|kamala\\s+harris)\\b", "US political figures", 3),
                rule("\\b(congress|senate|house\\s+bill|legislation|executive\\s+order|supreme\\s+court)\\b", "federal legislation", 3),
                rule("\\b(tariffs?|trade\\s+policy|american\\s+manufacturing|steel\\s+workers?|domestic\\s+jobs?)\\b", "trade and manufacturing policy", 3),
                rule("\\b(elections?|voting|ballots?|primaries|swing\\s+states?|campaign)\\b", "elections and voting", 3),
                rule("\\b(tax\\s+cuts?|tax\\s+bill|taxes|deficit|national\\s+debt|spending\\s+bill|subsidy|subsidies)\\b", "fiscal policy", 2),
                rule("\\b(immigration|border\\s+policy|deportations?|asylum|foreign\\s+policy|nato|pentagon)\\b", "immigration and foreign policy", 3),
                rule("\\b(energy\\s+policy|climate\\s+bill|oil\\s+and\\s+gas|renewables?|grid|epa)\\b", "energy and climate policy", 3),
                rule("\\b(maga|republicans?|democrats?|gop|dnc|white\\s+house|administration|cabinet)\\b", "partisan politics", 2),
                rule("\\b(abortion|gun\\s+control|second\\s+amendment|lobbying|pac|regulation|deregulation|policy|speech)\\b", "policy framing", 2),
                rule("\\b(mayor|governor|city\\s+council|union|unioniz\\w*|labor\\s+law|minimum\\s+wage|regulat\\w*|socialis\\w*|progressive|conservative)\\b", "labor and municipal policy", 3),
                rule("\\b(american\\s+workers?|working\\s+class|economic\\s+revival|rally|town\\s+hall|healthcare\\s+bill)\\b", "civic policy", 2)));
        topics.put("finance_crypto", Arrays.asList(
                rule("\\b(hedging|gpu\\s+compute|compute\\s+prices?|derivatives?|options\\s+trading)\\b", "compute and derivatives hedging", 3),
                rule("\\b(stock\\s+market|stocks|etfs?|s&p\\s*500|index\\s+funds?|dividend|valuation|short\\s+selling)\\b", "equity investing", 3),
                rule("\\b(bitcoin|crypto|ethereum|solana|stablecoins?|blockchain|token)\\b", "cryptocurrency", 3),
                rule("\\b(trading\\s+app|brokerage|roth\\s+ira|401k|mortgage\\s+rates?|interest\\s+rates?|fed\\s+rate|inflation|yield)\\b", "personal finance and markets", 2),
                rule("\\b(portfolio|hedge\\s+fund|venture\\s+capital|passive\\s+income|real\\s+estate\\s+investing|apr|credit\\s+card)\\b", "financial strategy", 2)));
        topics.put("product_promo", Arrays.asList(
                rule("\\b(prime\\s+hydration|drink\\s+prime|better\\s+than\\s+gatorade|hydration\\s+drink)\\b", "beverage product pitch", 3),
                rule("\\b(ag1|athletic\\s+greens|whoop|oura\\s+ring|eight\\s+sleep|betterhelp|factor\\s+meals)\\b", "consumer brand pitch", 3),
                rule("\\b(link\\s+in\\s+bio|free\\s+trial|discount\\s+code|promo\\s+code|sign\\s+up\\s+today|zero\\s+sugar\\s+electrolytes?)\\b", "promotional call to action", 2),
                rule("\\b(game\\s+changer|best\\s+app|switch\\s+to|you\\s+need\\s+this|stopped\\s+buying)\\b", "product endorsement", 2)));
        topics.put("corporate_tech", Arrays.asList(
                rule("\\b(ai\\s+compan(?:y|ies)|ai\\s+logos?|openai|anthropic|deepmind|llm|data\\s+centers?)\\b", "AI industry commentary", 2),
                rule("\\b(disney\\+?|streaming\\s+prices?|bundling|espn\\+|hulu)\\b", "media company strategy", 2),
                rule("\\b(nvidia|microsoft|google|meta|apple|amazon|tesla|antitrust|monopoly|layoffs)\\b", "big tech business claims", 2)));
        DOMAIN_TOPICS = Collections.unmodifiableMap(topics);

        ENTITY_PATTERNS = Collections.unmodifiableList(Arrays.asList(
                entity("\\bjd\\s+vance\\b", "JD Vance"),
                entity("\\bpete\\s+hegset+h\\b", "Pete Hegseth"),
                entity("\\b(?:donald\\s+)?trump\\b", "Donald Trump"),
                entity("\\bbiden\\b", "Joe Biden"),
                entity("\\b(?:ozempic|wegovy|semaglutide)\\b", "Novo Nordisk"),
                entity("\\b(?:mounjaro|tirzepatide)\\b", "Eli Lilly"),
                entity("\\bprime(?:\\s+hydration)?\\b", "Prime Hydration"),
                entity("\\bgatorade\\b", "Gatorade"),
                entity("\\bag1\\b", "AG1"),
                entity("\\bphrma\\b", "PhRMA"),
                entity("\\bheritage\\s+foundation\\b", "Heritage Foundation"),
                entity("\\bdaily\\s+wire\\b", "The Daily Wire"),
                entity("\\bturning\\s+point\\s+usa\\b", "Turning Point USA"),
                entity("\\bdisney\\+?\\b", "Walt Disney Company"),
                entity("\\bgpu\\s+compute\\b", "GPU compute"),
                entity("\\bopenai\\b", "OpenAI"),
                entity("\\banthropic\\b", "Anthropic"),
                entity("\\bnvidia\\b", "NVIDIA"),
                entity("\\bmedicare\\b", "Medicare"),
                entity("\\bfda\\b", "FDA"),
                entity("\\bbitcoin\\b", "Bitcoin"),
                entity("\\bthe\\s+onion\\b", "The Onion"),
                entity("\\bamerican\\s+manufacturing\\b", "US manufacturing"),
                entity("\\bpennsylvania\\b", "Pennsylvania")));

        BANTER_PATTERNS = Collections.unmodifiableList(Arrays.asList(
                ci("\\bhair\\s+done\\b"),
                ci("\\browing\\s+team\\b"),
                ci("\\bcount\\s+from\\s+one\\s+to\\s+five\\b"),
                ci("\\bsecond\\s+and\\s+ten\\b|\\bbackfield\\b|\\bfootwork\\b|\\bdropback\\b|\\bpocket\\s+presence\\b"),
                ci("\\bcorporate\\s+culture\\b|\\blet'?s\\s+take\\s+it\\s+offline\\b"),
                ci("\\bwhat\\s+happened\\?|oh\\s+man\\.\\s+hey\\b"),
                ci("\\bwould\\s+you\\s+rather\\b|\\brather\\s+have\\s+your\\s+dad\\b"),
                ci("\\bsnatched\\s+my\\s+drink\\b|\\bnot\\s+like\\s+those\\s+other\\b"),
                ci("\\bvacation\\b|\\bsunset\\b|\\bbeach\\b|\\bmaui\\b|\\bout\\s+of\\s+office\\b|\\bno\\s+emails\\b"),
                ci("\\bno\\s+speech\\b|\\bmusic\\s+only\\b")));

        Map<String, String> labels = new LinkedHashMap<String, String>();
        labels.put("health_pharma", "health or medication claim");
        labels.put("politics_policy", "political or policy commentary");
        labels.put("finance_crypto", "finance or market claim");
        labels.put("product_promo", "product endorsement claim");
        labels.put("corporate_tech", "tech or media industry commentary");
        labels.put("sports_entertainment", "sports or entertainment banter");
        labels.put("general_claim", "factual claim");
        labels.put("none", "");
        DOMAIN_LABELS = Collections.unmodifiableMap(labels);
    }

    private LocalStage1Triage() {
    }

    public static String normalizeHandle(String rawHandle) {
        if (rawHandle == null) {
            return "";
        }
        String cleaned = rawHandle.replace('\u00a0', ' ').trim();
        int i = 0;
        while (i < cleaned.length() && cleaned.charAt(i) == '@') {
            i++;
        }
        cleaned = cleaned.substring(i);
        String[] parts = COLLAB_SPLIT.split(cleaned, 2);
        return parts[0].trim();
    }

    /**
     * Deterministic silence shared by every classifier: native ads and in-post disclosures.
     *
     * @return the decision, or null when a classifier has to look at the Reel
     */
    static Stage1TriageOutput runStage0(
            ReelSnapshot snapshot,
            List<CCChunk> ccChunks,
            boolean manualTap,
            double ccWindowSec) {
        long t0 = System.nanoTime();
        String handle = normalizeHandle(snapshot.handle);
        String displayName = snapshot.displayName;
        String caption = snapshot.captionLine1.trim();
        List<CCChunk> earlyChunks = chunksWithin(ccChunks, ccWindowSec);

        // Stage 0a: Native Instagram Ad flag — already disclosed by IG, so stay silent (unless manual tap).
        if (snapshot.isAd) {
            DisclosureResult capDisc = detectDisclosure(caption);
            String brand = nonEmpty(capDisc.brand)
                    ? capDisc.brand
                    : (nonEmpty(displayName) ? displayName.trim() : handle);
            if (manualTap) {
                return new Stage1TriageOutput(
                        true, "manual_tap", 0.0, handle, displayName, true,
                        nonEmpty(brand) ? brand : null,
                        "none", "manual creator context lookup",
                        extractEntities(caption), elapsedMs(t0));
            }
            return new Stage1TriageOutput(
                    false, "ig_ad", 0.0, handle, displayName, true,
                    nonEmpty(brand) ? brand : null,
                    "none", "", Collections.<String>emptyList(), elapsedMs(t0));
        }

        // Stage 0b: Explicit in-post disclosure in caption line 1 — already disclosed, stay silent (unless manual tap).
        DisclosureResult capDisclosure = detectDisclosure(caption);
        if (capDisclosure.disclosed) {
            if (manualTap) {
                return new Stage1TriageOutput(
                        true, "manual_tap", 0.0, handle, displayName, false,
                        capDisclosure.brand, "none", "manual creator context lookup",
                        extractEntities(caption), elapsedMs(t0));
            }
            return new Stage1TriageOutput(
                    false, "in_post_disclosure", 0.0, handle, displayName, false,
                    capDisclosure.brand, "none", "", Collections.<String>emptyList(), elapsedMs(t0));
        }

        // Stage 0c: Explicit in-post disclosure spoken in early CC — already disclosed, stay silent (unless manual tap).
        for (CCChunk chunk : earlyChunks) {
            DisclosureResult ccDisc = detectDisclosure(chunk.text);
            if (ccDisc.disclosed) {
                if (manualTap) {
                    return new Stage1TriageOutput(
                            true, "manual_tap", chunk.tSec, handle, displayName, false,
                            ccDisc.brand, "none", "manual creator context lookup",
                            extractEntities(chunk.text), elapsedMs(t0));
                }
                return new Stage1TriageOutput(
                        false, "in_post_disclosure", chunk.tSec, handle, displayName, false,
                        ccDisc.brand, "none", "", Collections.<String>emptyList(), elapsedMs(t0));
            }
        }

        return null;
    }

    public static Stage1TriageOutput runStage1(
            ReelSnapshot snapshot,
            List<CCChunk> ccChunks,
            boolean manualTap,
            double ccWindowSec) {
        long t0 = System.nanoTime();
        Stage1TriageOutput stage0 = runStage0(snapshot, ccChunks, manualTap, ccWindowSec);
        if (stage0 != null) {
            return stage0;
        }
        String handle = normalizeHandle(snapshot.handle);
        String displayName = snapshot.displayName;
        String caption = snapshot.captionLine1.trim();
        List<CCChunk> earlyChunks = chunksWithin(ccChunks, ccWindowSec);
        String earlyCcText = joinText(earlyChunks);
        String combinedText = (caption + " " + earlyCcText).trim();

        // Stage 0d: No native IG CC and no substantive line-1 caption -> silent (unless manual tap).
        DomainScore capDomainScore = scoreDomains(caption);
        if (earlyChunks.isEmpty() && (capDomainScore.score < 2 || isEmptyCaption(caption))) {
            if (!manualTap) {
                return new Stage1TriageOutput(
                        false, "silent_no_cc", 0.0, handle, displayName, false,
                        null, "none", "", Collections.<String>emptyList(), elapsedMs(t0));
            }
            List<String> entities = extractEntities(caption);
            return new Stage1TriageOutput(
                    true, "manual_tap", 0.0, handle, displayName, false,
                    null,
                    capDomainScore.score >= 2 ? capDomainScore.domain : "none",
                    "manual creator context lookup",
                    entities,
                    elapsedMs(t0));
        }

        double triggerTime = earlyChunks.isEmpty() ? 0.0 : earlyChunks.get(earlyChunks.size() - 1).tSec;

        // Stage 1 heuristic classifier.
        DomainScore ds = scoreDomains(combinedText);
        List<String> entities = extractEntities(combinedText);
        int banterHits = 0;
        for (Pattern pat : BANTER_PATTERNS) {
            if (pat.matcher(combinedText).find()) {
                banterHits++;
            }
        }

        boolean shouldInv;
        if (banterHits > 0 && ds.score < 4) {
            shouldInv = false;
        } else if (ds.score >= 2) {
            shouldInv = true;
        } else {
            shouldInv = false;
        }

        if (manualTap && !shouldInv) {
            return new Stage1TriageOutput(
                    true, "manual_tap", triggerTime, handle, displayName, false,
                    null, "none", "manual creator context lookup", entities, elapsedMs(t0));
        }

        if (!shouldInv) {
            return new Stage1TriageOutput(
                    false, "silent_banter", triggerTime, handle, displayName, false,
                    null, "none", "", Collections.<String>emptyList(), elapsedMs(t0));
        }

        return new Stage1TriageOutput(
                true,
                "claim_detected",
                triggerTime,
                handle,
                displayName,
                false,
                null,
                ds.domain,
                buildSafeQuery(ds.domain, ds.topics, entities),
                entities,
                elapsedMs(t0));
    }

    private static String cleanBrand(String raw) {
        String trimmed = stripEdgeChars(raw, " .,!?;:\"'");
        if (trimmed.isEmpty()) {
            return "";
        }
        String[] tokens = trimmed.split("\\s+");
        List<String> kept = new ArrayList<String>();
        for (String tok : tokens) {
            String low = stripEdgeChars(tok.toLowerCase(Locale.ROOT), ".,!?;:\"'");
            if (BRAND_STOP_WORDS.contains(low) && !kept.isEmpty()) {
                break;
            }
            if (BRAND_STOP_WORDS.contains(low)) {
                continue;
            }
            String cleanTok = stripEdgeChars(tok, ".,!?;:\"'");
            if (!cleanTok.isEmpty()) {
                kept.add(cleanTok);
            }
            if (kept.size() >= 3) {
                break;
            }
        }
        return join(kept, " ").trim();
    }

    private static DisclosureResult detectDisclosure(String text) {
        if (text == null || text.isEmpty()) {
            return new DisclosureResult(false, null);
        }
        for (Pattern pat : DISCLOSURE_BRAND_PATTERNS) {
            Matcher m = pat.matcher(text);
            if (m.find()) {
                String brand = m.group(1) != null ? cleanBrand(m.group(1)) : "";
                return new DisclosureResult(true, brand.isEmpty() ? null : brand);
            }
        }
        for (Pattern pat : DISCLOSURE_FLAG_PATTERNS) {
            if (pat.matcher(text).find()) {
                return new DisclosureResult(true, null);
            }
        }
        return new DisclosureResult(false, null);
    }

    private static List<String> extractEntities(String text) {
        List<String> found = new ArrayList<String>();
        Set<String> seen = new HashSet<String>();
        for (EntityRule er : ENTITY_PATTERNS) {
            if (er.pattern.matcher(text).find() && seen.add(er.canonical)) {
                found.add(er.canonical);
            }
        }
        return found;
    }

    private static DomainScore scoreDomains(String text) {
        String bestDomain = "none";
        int bestScore = 0;
        List<String> bestTopics = Collections.emptyList();
        for (Map.Entry<String, List<TopicRule>> entry : DOMAIN_TOPICS.entrySet()) {
            int score = 0;
            List<String> matchedTopics = new ArrayList<String>();
            for (TopicRule tr : entry.getValue()) {
                if (tr.pattern.matcher(text).find()) {
                    score += tr.weight;
                    if (!matchedTopics.contains(tr.label)) {
                        matchedTopics.add(tr.label);
                    }
                }
            }
            if (score > bestScore) {
                bestDomain = entry.getKey();
                bestScore = score;
                bestTopics = matchedTopics;
            }
        }
        return new DomainScore(bestDomain, bestScore, bestTopics);
    }

    static List<CCChunk> chunksWithin(List<CCChunk> ccChunks, double ccWindowSec) {
        List<CCChunk> early = new ArrayList<CCChunk>();
        if (ccChunks != null) {
            for (CCChunk chunk : ccChunks) {
                if (chunk != null && chunk.tSec <= ccWindowSec) {
                    early.add(chunk);
                }
            }
        }
        return early;
    }

    static String joinText(List<CCChunk> chunks) {
        StringBuilder sb = new StringBuilder();
        for (CCChunk chunk : chunks) {
            if (sb.length() > 0) {
                sb.append(' ');
            }
            sb.append(chunk.text);
        }
        return sb.toString().trim();
    }

    static boolean isKnownDomain(String domain) {
        return DOMAIN_LABELS.containsKey(domain);
    }

    static boolean isEmptyCaption(String caption) {
        String stripped = caption == null ? "" : caption.trim();
        if (stripped.isEmpty()) {
            return true;
        }
        if ("see more".equalsIgnoreCase(stripped)
                || "more".equalsIgnoreCase(stripped)
                || "...".equals(stripped)) {
            return true;
        }
        String withoutTags = HASHTAG_PATTERN.matcher(stripped).replaceAll("");
        Matcher wordMatcher = WORD_TOKEN_PATTERN.matcher(withoutTags);
        int count = 0;
        while (wordMatcher.find()) {
            count++;
            if (count >= 3) {
                return false;
            }
        }
        return true;
    }

    static String buildSafeQuery(String domain, List<String> topics, List<String> entities) {
        String label = DOMAIN_LABELS.containsKey(domain) ? DOMAIN_LABELS.get(domain) : "claim";
        List<String> parts = new ArrayList<String>();
        if (!topics.isEmpty()) {
            parts.add(topics.get(0));
        } else if (nonEmpty(label)) {
            parts.add(label);
        }
        if (!entities.isEmpty()) {
            int limit = Math.min(3, entities.size());
            parts.add("involving " + join(entities.subList(0, limit), ", "));
        }
        String query = join(parts, " ").trim();
        if (query.isEmpty()) {
            return "";
        }
        String[] words = query.split("\\s+");
        if (words.length <= 15) {
            return join(Arrays.asList(words), " ");
        }
        return join(Arrays.asList(words).subList(0, 15), " ");
    }

    private static double elapsedMs(long startNano) {
        double ms = (System.nanoTime() - startNano) / 1_000_000.0;
        return Math.round(ms * 100.0) / 100.0;
    }

    private static boolean nonEmpty(String s) {
        return s != null && !s.trim().isEmpty();
    }

    private static String stripEdgeChars(String value, String stripChars) {
        int start = 0;
        int end = value.length();
        while (start < end && stripChars.indexOf(value.charAt(start)) >= 0) {
            start++;
        }
        while (end > start && stripChars.indexOf(value.charAt(end - 1)) >= 0) {
            end--;
        }
        return value.substring(start, end);
    }

    private static String join(List<String> items, String delimiter) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < items.size(); i++) {
            if (i > 0) {
                sb.append(delimiter);
            }
            sb.append(items.get(i));
        }
        return sb.toString();
    }

    private static TopicRule rule(String regex, String label, int weight) {
        return new TopicRule(ci(regex), label, weight);
    }

    private static EntityRule entity(String regex, String canonical) {
        return new EntityRule(ci(regex), canonical);
    }

    private static Pattern ci(String regex) {
        return Pattern.compile(regex, Pattern.CASE_INSENSITIVE);
    }

    private static final class TopicRule {
        final Pattern pattern;
        final String label;
        final int weight;

        TopicRule(Pattern pattern, String label, int weight) {
            this.pattern = pattern;
            this.label = label;
            this.weight = weight;
        }
    }

    private static final class EntityRule {
        final Pattern pattern;
        final String canonical;

        EntityRule(Pattern pattern, String canonical) {
            this.pattern = pattern;
            this.canonical = canonical;
        }
    }

    private static final class DisclosureResult {
        final boolean disclosed;
        final String brand;

        DisclosureResult(boolean disclosed, String brand) {
            this.disclosed = disclosed;
            this.brand = brand;
        }
    }

    private static final class DomainScore {
        final String domain;
        final int score;
        final List<String> topics;

        DomainScore(String domain, int score, List<String> topics) {
            this.domain = domain;
            this.score = score;
            this.topics = topics;
        }
    }
}

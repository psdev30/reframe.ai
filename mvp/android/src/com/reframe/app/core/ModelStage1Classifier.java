package com.reframe.app.core;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

/**
 * Stage 1 decided by a language model, which runs on our server.
 *
 * Ads, approved news and Reels without words never reach it. What comes back is stripped of wording
 * copied from the Reel, because it can end up in a web search.
 */
public final class ModelStage1Classifier implements Stage1Classifier {
    private static final Map<String, String> TOPIC_LABELS = Map.of(
            "health_pharma", "health or medication claim",
            "politics_policy", "political or policy commentary",
            "finance_crypto", "finance or market claim",
            "product_promo", "product endorsement claim",
            "corporate_tech", "tech or media industry commentary",
            "sports_entertainment", "sports or entertainment commentary",
            "general_claim", "factual claim");

    private static final int MAX_CAPTION_CHARS = 400;
    private static final int MAX_SPEECH_CHARS = 1500;
    private static final int MAX_QUERY_WORDS = 15;
    private static final int MAX_ENTITY_WORDS = 4;
    private static final int LEAK_WORDS = 5;

    private final ClaimModel model;

    public ModelStage1Classifier(ClaimModel model) {
        if (model == null) {
            throw new IllegalArgumentException("ClaimModel must be non-null");
        }
        this.model = model;
    }

    @Override
    public Stage1TriageOutput classify(
            ReelSnapshot snapshot, List<CCChunk> ccChunks, boolean manualTap, double ccWindowSec) {
        long t0 = System.nanoTime();
        Stage1TriageOutput stage0 = Stage0Rules.check(snapshot, manualTap);
        if (stage0 != null) {
            return stage0;
        }

        List<CCChunk> chunks = Stage0Rules.chunksWithin(ccChunks, ccWindowSec);
        String caption = snapshot.captionLine1.trim();
        String speech = Stage0Rules.joinText(chunks);
        double triggerTime = chunks.isEmpty() ? 0.0 : chunks.get(chunks.size() - 1).tSec;
        if (chunks.isEmpty() && Stage0Rules.isEmptyCaption(caption)) {
            return Stage0Rules.noClaim(snapshot, manualTap, "silent_no_cc", triggerTime, t0);
        }

        Map<String, Object> answer = parse(model.judge(
                Stage0Rules.normalizeHandle(snapshot.handle),
                snapshot.displayName,
                truncate(snapshot.sponsorLabel.isEmpty()
                        ? caption : snapshot.sponsorLabel + "\n" + caption, MAX_CAPTION_CHARS),
                truncate(speech, MAX_SPEECH_CHARS),
                snapshot.visitId));
        Object decision = answer.get("should_investigate");
        if (!Boolean.TRUE.equals(decision)) {
            String reason = decision == null ? "silent_bad_answer" : "silent_banter";
            return Stage0Rules.noClaim(snapshot, manualTap, reason, triggerTime, t0);
        }

        Object rawDomain = answer.get("domain");
        String domain = rawDomain instanceof String && TOPIC_LABELS.containsKey(rawDomain)
                ? (String) rawDomain : "general_claim";
        String source = caption + " " + speech;
        List<String> entities = safeEntities(answer.get("mentioned_entities"), source);
        return new Stage1TriageOutput(
                true, "claim_detected", triggerTime,
                Stage0Rules.normalizeHandle(snapshot.handle), snapshot.displayName,
                false, null, domain,
                safeQuery(answer.get("claim_query"), source, domain, entities),
                entities, Stage0Rules.elapsedMs(t0));
    }

    /** An unreadable answer counts as "no claim": stay silent rather than guess. */
    private static Map<String, Object> parse(String answer) {
        try {
            Map<String, Object> parsed = MiniJson.parseObject(answer);
            return parsed != null ? parsed : Collections.<String, Object>emptyMap();
        } catch (RuntimeException e) {
            return Collections.emptyMap();
        }
    }

    private static String safeQuery(Object raw, String source, String domain, List<String> entities) {
        String[] words = raw instanceof String ? ((String) raw).trim().split("\\s+") : new String[0];
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < Math.min(words.length, MAX_QUERY_WORDS); i++) {
            sb.append(i > 0 ? " " : "").append(words[i]);
        }
        String query = sb.toString();
        return query.isEmpty() || copiesTranscript(query, source)
                ? plainQuery(domain, entities)
                : query;
    }

    /** A query built only from the topic and names, for when the model copied the transcript. */
    private static String plainQuery(String domain, List<String> entities) {
        String label = TOPIC_LABELS.get(domain);
        return entities.isEmpty() ? label : label + " involving "
                + String.join(", ", entities.subList(0, Math.min(3, entities.size())));
    }

    /** Names are short; anything longer could be a copied phrase, so drop it. */
    private static List<String> safeEntities(Object raw, String source) {
        List<String> out = new ArrayList<String>();
        if (raw instanceof List) {
            for (Object item : (List<?>) raw) {
                String name = item instanceof String ? ((String) item).trim() : "";
                if (!name.isEmpty() && name.split("\\s+").length <= MAX_ENTITY_WORDS
                        && !out.contains(name)) {
                    out.add(name);
                }
            }
        }
        // Names listed in spoken order must not add up to a copied phrase either.
        return copiesTranscript(String.join(" ", out), source)
                ? Collections.<String>emptyList() : out;
    }

    /** True if {@code text} repeats five or more consecutive words of {@code source}. */
    static boolean copiesTranscript(String text, String source) {
        List<String> words = words(text);
        List<String> sourceWords = words(source);
        Set<List<String>> runs = new HashSet<List<String>>();
        for (int i = 0; i + LEAK_WORDS <= sourceWords.size(); i++) {
            runs.add(sourceWords.subList(i, i + LEAK_WORDS));
        }
        for (int i = 0; i + LEAK_WORDS <= words.size(); i++) {
            if (runs.contains(words.subList(i, i + LEAK_WORDS))) {
                return true;
            }
        }
        return false;
    }

    private static List<String> words(String text) {
        List<String> out = new ArrayList<String>();
        for (String w : text.toLowerCase(Locale.ROOT).split("[^\\p{L}\\p{N}'%$]+")) {
            if (!w.isEmpty()) {
                out.add(w);
            }
        }
        return out;
    }

    private static String truncate(String text, int max) {
        return text.length() <= max ? text : text.substring(0, max);
    }
}

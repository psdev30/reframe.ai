package com.reframe.app.core;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

/**
 * Stage 1 decided by an on-device language model instead of keywords.
 *
 * The transcript goes to the model only. What comes back is stripped of copied wording before it
 * can leave the phone. Keywords are used only while no model is loaded.
 */
public final class ModelStage1Classifier implements Stage1Classifier {
    /** Keep in step with SYSTEM_PROMPT in spikes/claim-first-pipeline/bench_ondevice.py. */
    static final String SYSTEM_PROMPT =
            "You classify Instagram Reels for Reframe. Return JSON only.\n"
            + "Rules:\n"
            + "- should_investigate=true ONLY if the creator makes a factual, health, finance, policy or"
            + " corporate claim, takes a stance, frames news, or recommends a product or brand without"
            + " disclosing a sponsor.\n"
            + "- should_investigate=false for comedy, skits, memes, sports play-by-play, music, personal"
            + " vlogs, and posts that already disclose a sponsor, partner or discount code.\n"
            + "- claim_query: at most 10 words, an abstract topic summary (no copied sentences).\n"
            + "- mentioned_entities: up to 4 proper nouns (people, companies, agencies, brands).";

    /**
     * "No" ends the answer at once, so most Reels cost only a few output tokens. No spaces after
     * colons or commas: LiteRT-LM 0.19 fails on them ("token doesn't satisfy the grammar").
     */
    static final String ANSWER_PATTERN =
            "\\{\"should_investigate\":(false\\}|true,\"domain\":\"(health_pharma|politics_policy"
            + "|finance_crypto|product_promo|corporate_tech|sports_entertainment|general_claim)\""
            + ",\"claim_query\":\"[^\"\\\\\\n]{1,100}\""
            + ",\"mentioned_entities\":\\[(\"[^\"\\\\\\n]{1,40}\"(,\"[^\"\\\\\\n]{1,40}\"){0,3})?\\]\\})";

    private static final int MAX_CAPTION_CHARS = 400;
    private static final int MAX_SPEECH_CHARS = 1500;
    private static final int MAX_QUERY_WORDS = 15;
    private static final int MAX_ENTITY_WORDS = 4;
    private static final int LEAK_WORDS = 5;

    private final LocalModel model;

    public ModelStage1Classifier(LocalModel model) {
        if (model == null) {
            throw new IllegalArgumentException("LocalModel must be non-null");
        }
        this.model = model;
    }

    @Override
    public String backendName() {
        return model.isReady() ? model.name() : "heuristic_legacy";
    }

    @Override
    public boolean isAvailable() {
        return model.isReady();
    }

    @Override
    public Stage1TriageOutput classify(
            ReelSnapshot snapshot, List<CCChunk> ccChunks, boolean manualTap, double ccWindowSec) {
        if (!model.isReady()) {
            return LocalStage1Triage.runStage1(snapshot, ccChunks, manualTap, ccWindowSec);
        }
        long t0 = System.nanoTime();
        Stage1TriageOutput stage0 =
                LocalStage1Triage.runStage0(snapshot, ccChunks, manualTap, ccWindowSec);
        if (stage0 != null) {
            return stage0;
        }

        List<CCChunk> chunks = LocalStage1Triage.chunksWithin(ccChunks, ccWindowSec);
        String caption = snapshot.captionLine1.trim();
        String speech = LocalStage1Triage.joinText(chunks);
        double triggerTime = chunks.isEmpty() ? 0.0 : chunks.get(chunks.size() - 1).tSec;
        if (chunks.isEmpty() && LocalStage1Triage.isEmptyCaption(caption)) {
            return noClaim(snapshot, manualTap, "silent_no_cc", triggerTime, t0);
        }

        Map<String, Object> answer = parse(model.generate(
                SYSTEM_PROMPT,
                "Handle: @" + LocalStage1Triage.normalizeHandle(snapshot.handle)
                        + "\nName: " + snapshot.displayName
                        + "\nCaption: " + truncate(caption, MAX_CAPTION_CHARS)
                        + "\nSpeech: " + truncate(speech, MAX_SPEECH_CHARS),
                ANSWER_PATTERN));
        if (!Boolean.TRUE.equals(answer.get("should_investigate"))) {
            return noClaim(snapshot, manualTap, "silent_banter", triggerTime, t0);
        }

        Object rawDomain = answer.get("domain");
        String domain = rawDomain instanceof String && LocalStage1Triage.isKnownDomain((String) rawDomain)
                ? (String) rawDomain : "general_claim";
        String source = caption + " " + speech;
        List<String> entities = safeEntities(answer.get("mentioned_entities"), source);
        return new Stage1TriageOutput(
                true, "claim_detected", triggerTime,
                LocalStage1Triage.normalizeHandle(snapshot.handle), snapshot.displayName,
                false, null, domain,
                safeQuery(answer.get("claim_query"), source, domain, entities),
                entities, elapsedMs(t0));
    }

    private static Stage1TriageOutput noClaim(
            ReelSnapshot snapshot, boolean manualTap, String reason, double triggerTime, long t0) {
        return new Stage1TriageOutput(
                manualTap, manualTap ? "manual_tap" : reason, triggerTime,
                LocalStage1Triage.normalizeHandle(snapshot.handle), snapshot.displayName,
                false, null, "none", manualTap ? "manual creator context lookup" : "",
                Collections.<String>emptyList(), elapsedMs(t0));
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
                ? LocalStage1Triage.buildSafeQuery(domain, Collections.<String>emptyList(), entities)
                : query;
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

    private static double elapsedMs(long t0) {
        return (System.nanoTime() - t0) / 1_000_000.0;
    }
}

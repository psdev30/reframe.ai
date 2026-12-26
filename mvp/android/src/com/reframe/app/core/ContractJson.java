package com.reframe.app.core;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Contract serialization and parsing matching spikes/claim-first-pipeline/schemas.py.
 */
public final class ContractJson {
    private ContractJson() {
    }

    /**
     * Emits ONLY the 11 locked snake_case fields of Stage1TriageOutput.
     * NEVER emits raw CC transcripts or caption_line_1.
     */
    public static String serializeStage1(Stage1TriageOutput t) {
        if (t == null) {
            throw new IllegalArgumentException("Stage1TriageOutput is null");
        }
        Map<String, Object> obj = new LinkedHashMap<String, Object>();
        obj.put("should_investigate", Boolean.valueOf(t.shouldInvestigate));
        obj.put("trigger_reason", t.triggerReason);
        obj.put("trigger_time_sec", Double.valueOf(finiteNonNegative(t.triggerTimeSec)));
        obj.put("handle", t.handle);
        obj.put("display_name", t.displayName);
        obj.put("is_ad", Boolean.valueOf(t.isAd));
        obj.put("in_post_brand", t.inPostBrand);
        obj.put("domain", t.domain);
        obj.put("claim_query", t.claimQuery);
        obj.put("mentioned_entities", new ArrayList<String>(t.mentionedEntities));
        obj.put("latency_ms", Double.valueOf(finiteNonNegative(t.latencyMs)));
        if (t.transcriptSummary != null) {
            obj.put("transcript_summary", t.transcriptSummary);
        }
        return MiniJson.stringify(obj);
    }

    /**
     * Opt-in dev-only serializer matching ReelCaptureInput for /v1/dev/triage.
     */
    public static String serializeDevCaptureInput(
            ReelSnapshot snap,
            List<CCChunk> chunks,
            boolean manualTap) {
        if (snap == null) {
            throw new IllegalArgumentException("ReelSnapshot is null");
        }
        Map<String, Object> obj = new LinkedHashMap<String, Object>();
        obj.put("reel_id", snap.reelKey);
        obj.put("handle", snap.handle);
        obj.put("display_name", snap.displayName);
        obj.put("is_ad", Boolean.valueOf(snap.isAd));
        obj.put("caption_line_1", snap.captionLine1);
        List<Map<String, Object>> ccList = new ArrayList<Map<String, Object>>();
        if (chunks != null) {
            for (CCChunk chunk : chunks) {
                if (chunk == null) {
                    continue;
                }
                Map<String, Object> item = new LinkedHashMap<String, Object>();
                item.put("t_sec", Double.valueOf(finiteNonNegative(chunk.tSec)));
                item.put("text", chunk.text);
                ccList.add(item);
            }
        }
        obj.put("cc_chunks", ccList);
        obj.put("manual_tap", Boolean.valueOf(manualTap));
        obj.put("co_handles", new ArrayList<String>(snap.coHandles));
        return MiniJson.stringify(obj);
    }

    public static Stage1TriageOutput parseStage1(String json) {
        Map<String, Object> obj = MiniJson.parseObject(json);
        return new Stage1TriageOutput(
                asBoolean(obj.get("should_investigate"), false),
                asString(obj.get("trigger_reason"), "silent_no_cc"),
                asDouble(obj.get("trigger_time_sec"), 0.0),
                asString(obj.get("handle"), ""),
                asString(obj.get("display_name"), ""),
                asBoolean(obj.get("is_ad"), false),
                asNullableString(obj.get("in_post_brand")),
                asString(obj.get("domain"), "none"),
                asString(obj.get("claim_query"), ""),
                asStringList(obj.get("mentioned_entities")),
                asDouble(obj.get("latency_ms"), 0.0),
                asNullableString(obj.get("transcript_summary")));
    }

    public static Stage2Verdict parseStage2Verdict(String json) {
        Map<String, Object> obj = MiniJson.parseObject(json);
        int level = (int) asLong(obj.get("level"), 0L);
        String badge = asNullableString(obj.get("badge"));
        String takeaway = asString(obj.get("takeaway"), "");
        List<Receipt> receipts = new ArrayList<Receipt>();
        Object rawReceipts = obj.get("receipts");
        if (rawReceipts instanceof List) {
            for (Object item : (List<?>) rawReceipts) {
                if (item instanceof Map) {
                    @SuppressWarnings("unchecked")
                    Map<String, Object> r = (Map<String, Object>) item;
                    receipts.add(new Receipt(
                            asString(r.get("title"), ""),
                            asString(r.get("source_type"), ""),
                            asString(r.get("url"), ""),
                            asString(r.get("date"), ""),
                            asString(r.get("detail"), "")));
                }
            }
        }
        String tieCategory = asString(obj.get("tie_category"), "none");
        boolean gate2Relevant = asBoolean(obj.get("gate2_relevant"), false);
        boolean identityResolved = asBoolean(obj.get("identity_resolved"), false);
        List<String> validationErrors = asStringList(obj.get("validation_errors"));
        return new Stage2Verdict(
                level,
                badge,
                takeaway,
                receipts,
                tieCategory,
                gate2Relevant,
                identityResolved,
                validationErrors);
    }

    public static String serializeDisputeReport(String handle, Stage2Verdict verdict) {
        Map<String, Object> obj = new LinkedHashMap<String, Object>();
        obj.put("type", "reframe_dispute");
        obj.put("handle", handle == null ? "" : handle);
        if (verdict == null) {
            obj.put("level", Integer.valueOf(0));
            obj.put("badge", null);
            obj.put("takeaway", "");
            obj.put("tie_category", "none");
            obj.put("receipts", new ArrayList<Map<String, Object>>());
            return MiniJson.stringify(obj);
        }
        obj.put("level", Integer.valueOf(verdict.level));
        obj.put("badge", verdict.badge);
        obj.put("takeaway", verdict.takeaway);
        obj.put("tie_category", verdict.tieCategory);
        List<Map<String, Object>> rcpts = new ArrayList<Map<String, Object>>(verdict.receipts.size());
        for (Receipt r : verdict.receipts) {
            Map<String, Object> item = new LinkedHashMap<String, Object>();
            item.put("title", r.title);
            item.put("source_type", r.sourceType);
            item.put("url", r.url);
            item.put("date", r.date);
            item.put("detail", r.detail);
            rcpts.add(item);
        }
        obj.put("receipts", rcpts);
        return MiniJson.stringify(obj);
    }

    private static double finiteNonNegative(double value) {
        if (Double.isNaN(value) || Double.isInfinite(value) || value < 0.0) {
            return 0.0;
        }
        return value;
    }

    private static boolean asBoolean(Object value, boolean fallback) {
        if (value instanceof Boolean) {
            return ((Boolean) value).booleanValue();
        }
        return fallback;
    }

    private static long asLong(Object value, long fallback) {
        if (value instanceof Number) {
            return ((Number) value).longValue();
        }
        return fallback;
    }

    private static double asDouble(Object value, double fallback) {
        if (value instanceof Number) {
            double d = ((Number) value).doubleValue();
            if (!Double.isNaN(d) && !Double.isInfinite(d)) {
                return d;
            }
        }
        return fallback;
    }

    private static String asString(Object value, String fallback) {
        if (value instanceof String) {
            return (String) value;
        }
        return fallback;
    }

    private static String asNullableString(Object value) {
        if (value instanceof String) {
            return (String) value;
        }
        return null;
    }

    private static List<String> asStringList(Object value) {
        List<String> out = new ArrayList<String>();
        if (value instanceof List) {
            for (Object item : (List<?>) value) {
                if (item instanceof String) {
                    out.add((String) item);
                }
            }
        }
        return out;
    }
}

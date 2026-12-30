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
     * Emits only the locked snake_case fields of Stage1TriageOutput. The caption and speech are left
     * out until {@link Stage1TriageOutput#withWords} adds them.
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
        obj.put("claims", new ArrayList<String>(t.claims));
        obj.put("mentioned_entities", new ArrayList<String>(t.mentionedEntities));
        obj.put("latency_ms", Double.valueOf(finiteNonNegative(t.latencyMs)));
        if (t.speech != null) {
            obj.put("caption", t.caption);
            obj.put("speech", t.speech);
            obj.put("visit", t.visitId);
            obj.put("seconds_in", t.secondsIn);
        }
        return MiniJson.stringify(obj);
    }

    public static Stage1TriageOutput parseStage1(String json) {
        Map<String, Object> obj = MiniJson.parseObject(json);
        Stage1TriageOutput out = new Stage1TriageOutput(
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
                asDouble(obj.get("latency_ms"), 0.0));
        List<String> claims = asStringList(obj.get("claims"));
        return claims.isEmpty() ? out : out.withClaims(claims);
    }

    public static Stage2Verdict parseStage2Verdict(String json) {
        Map<String, Object> obj = MiniJson.parseObject(json);
        int level = (int) asLong(obj.get("level"), 0L);
        String badge = asNullableString(obj.get("badge"));
        String takeaway = asString(obj.get("takeaway"), "");
        List<Receipt> receipts = parseReceipts(obj.get("receipts"));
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
                validationErrors,
                parseClaimContext(obj.get("claim_context")),
                asBoolean(obj.get("tie_is_strong"), false));
    }

    /** Null unless there is both a badge and a takeaway to show. */
    private static ClaimContext parseClaimContext(Object raw) {
        if (!(raw instanceof Map)) {
            return null;
        }
        Map<?, ?> c = (Map<?, ?>) raw;
        ClaimContext context = new ClaimContext(
                asString(c.get("badge"), ""),
                asString(c.get("takeaway"), ""),
                asString(c.get("context_category"), "none"),
                asString(c.get("finding"), "corrected"),
                parseReceipts(c.get("receipts")));
        return context.badge.isEmpty() || context.takeaway.isEmpty() ? null : context;
    }

    private static List<Receipt> parseReceipts(Object raw) {
        List<Receipt> receipts = new ArrayList<Receipt>();
        if (raw instanceof List) {
            for (Object item : (List<?>) raw) {
                if (item instanceof Map) {
                    Map<?, ?> r = (Map<?, ?>) item;
                    receipts.add(new Receipt(
                            asString(r.get("title"), ""),
                            asString(r.get("source_type"), ""),
                            asString(r.get("url"), ""),
                            asString(r.get("date"), ""),
                            asString(r.get("detail"), "")));
                }
            }
        }
        return receipts;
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
        obj.put("receipts", reportReceipts(verdict.receipts));
        obj.put("tie_leads", Boolean.valueOf(verdict.tieLeads()));
        obj.put("severity", verdict.severity());
        obj.put("shows_both", Boolean.valueOf(verdict.showsBoth()));
        if (verdict.hasClaimContext()) {
            Map<String, Object> context = new LinkedHashMap<String, Object>();
            context.put("badge", verdict.claimContext.badge);
            context.put("takeaway", verdict.claimContext.takeaway);
            context.put("context_category", verdict.claimContext.contextCategory);
            context.put("finding", verdict.claimContext.finding);
            context.put("receipts", reportReceipts(verdict.claimContext.receipts));
            obj.put("claim_context", context);
        }
        return MiniJson.stringify(obj);
    }

    private static List<Map<String, Object>> reportReceipts(List<Receipt> receipts) {
        List<Map<String, Object>> out = new ArrayList<Map<String, Object>>(receipts.size());
        for (Receipt r : receipts) {
            Map<String, Object> item = new LinkedHashMap<String, Object>();
            item.put("title", r.title);
            item.put("source_type", r.sourceType);
            item.put("url", r.url);
            item.put("date", r.date);
            item.put("detail", r.detail);
            out.add(item);
        }
        return out;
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

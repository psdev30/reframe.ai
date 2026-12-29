import com.reframe.app.core.CCChunk;
import com.reframe.app.core.ContractJson;
import com.reframe.app.core.MiniJson;
import com.reframe.app.core.LocalModel;
import com.reframe.app.core.ModelStage1Classifier;
import com.reframe.app.core.NativeText;
import com.reframe.app.core.NodeView;
import com.reframe.app.core.Receipt;
import com.reframe.app.core.ReelDwellController;
import com.reframe.app.core.ReelSnapshot;
import com.reframe.app.core.ReelTreeParser;
import com.reframe.app.core.Stage0Rules;
import com.reframe.app.core.Stage1Classifier;
import com.reframe.app.core.Stage1TriageOutput;
import com.reframe.app.core.Stage2Verdict;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URI;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.PriorityQueue;
import java.util.Set;

/**
 * Pure-JVM test runner for com.reframe.app.core.* (zero android.* or org.json.* deps).
 * Optional: pass `--wire-test <baseUrl>` to run live HTTP contract smoke tests.
 */
public final class CoreTestRunner {
    private static int passed = 0;
    private static int failed = 0;

    public static void main(String[] args) throws Exception {
        if (args.length >= 2 && "--wire-test".equals(args[0])) {
            runWireSmokeTest(args[1]);
            finish();
            return;
        }

        // MiniJson & ContractJson
        testMiniJsonPrimitivesAndNesting();
        testMiniJsonEscapesAndSurrogates();
        testMiniJsonRejectsMalformed();
        testContractJsonStage1RoundTripAndPrivacy();
        testContractJsonStage2VerdictAndDispute();

        // ReelTreeParser
        testParseReelHappyPath();
        testParseReelIgnoresInvisibleAndOffscreen();
        testParseReelIgnoresThreadsAndSeries();
        testParseReelCollabHandles();
        testParseReelAdDetectionAndDisplayNameFallback();
        testParseReelAdWithoutUsernameAndSeriesFrom();
        testExtractLiveCaptionFilters();

        // Stage0Rules
        testNormalizeHandle();
        testStage0AdsAndSponsors();
        testStage0dNoCcAndManualTap();
        testStage0eApprovedNews();

        // ReelDwellController
        testDwellDebounceCancelsOnQuickSwipe();
        testDwellRepeatedSameReelNoReset();
        testDwellStage0InstantAndCaptionClaimWaits();
        testDwellSpokenSponsorIsStillChecked();
        testDwellHoldUntil3sAndPrimaryGate();
        testDwellLateHookAndWorkerStage1Recheck();
        testDwellKeepsCheckingForAsLongAsTheyWatch();
        testDwellIgnoresStaleCallbacksAfterSwipe();
        testFailedLookupIsNotAnEmptyResult();
        testClaimContextContract();
        testDwellLeaveAndNullTreeClearState();
        testDwellManualTapNoCcAndDebugSummaryPrivacy();
        testDwellCustomStage1Classifier();
        testDwellBackgroundStage1();
        testModelStage1Classifier();
        testNativeTextDropsEmoji();

        finish();
    }

    private static void finish() {
        System.out.println("Tests passed: " + passed + ", failed: " + failed);
        if (failed > 0) {
            System.exit(1);
        }
    }

    private static void runTest(String name, Runnable body) {
        try {
            body.run();
            passed++;
            System.out.println("[PASS] " + name);
        } catch (Throwable t) {
            failed++;
            System.out.println("[FAIL] " + name + " -> " + t);
            t.printStackTrace(System.out);
        }
    }

    private static void assertTrue(boolean condition, String message) {
        if (!condition) {
            throw new AssertionError(message);
        }
    }

    private static void assertFalse(boolean condition, String message) {
        assertTrue(!condition, message);
    }

    private static void assertEquals(Object expected, Object actual, String message) {
        if (expected == null ? actual != null : !expected.equals(actual)) {
            throw new AssertionError(message + " (expected=" + expected + ", actual=" + actual + ")");
        }
    }

    private static void assertNull(Object actual, String message) {
        if (actual != null) {
            throw new AssertionError(message + " (expected=null, actual=" + actual + ")");
        }
    }

    private static void assertNotNull(Object actual, String message) {
        if (actual == null) {
            throw new AssertionError(message + " (expected non-null)");
        }
    }

    private static void assertThrows(Runnable action, String message) {
        try {
            action.run();
        } catch (IllegalArgumentException expected) {
            return;
        }
        throw new AssertionError(message + " (expected IllegalArgumentException)");
    }

    // -------------------------------------------------------------------------
    // MiniJson & ContractJson tests
    // -------------------------------------------------------------------------

    private static void testMiniJsonPrimitivesAndNesting() {
        runTest("MiniJson primitives and nesting", new Runnable() {
            @Override
            public void run() {
                Map<String, Object> obj = MiniJson.parseObject(
                        " { \"a\": 42, \"b\": -3.5e1, \"c\": true, \"d\": false, \"e\": null, \"f\": [1, {}, []] } ");
                assertEquals(Long.valueOf(42L), obj.get("a"), "int parsed as Long");
                assertEquals(Double.valueOf(-35.0), obj.get("b"), "sci notation parsed as Double");
                assertEquals(Boolean.TRUE, obj.get("c"), "true");
                assertEquals(Boolean.FALSE, obj.get("d"), "false");
                assertNull(obj.get("e"), "null");
                @SuppressWarnings("unchecked")
                List<Object> f = (List<Object>) obj.get("f");
                assertEquals(Integer.valueOf(3), Integer.valueOf(f.size()), "array length");
                String out = MiniJson.stringify(obj);
                Map<String, Object> reparsed = MiniJson.parseObject(out);
                assertEquals(Long.valueOf(42L), reparsed.get("a"), "roundtrip int");
                assertEquals(Double.valueOf(-35.0), reparsed.get("b"), "roundtrip double");
            }
        });
    }

    private static void testMiniJsonEscapesAndSurrogates() {
        runTest("MiniJson escapes and surrogate pairs", new Runnable() {
            @Override
            public void run() {
                String json = "{\"s\":\"q\\\"b\\\\sl\\/\\b\\f\\n\\r\\t\\u0041\\u00a0\\uD83D\\uDE02\"}";
                Map<String, Object> parsed = MiniJson.parseObject(json);
                String expected = "q\"b\\sl/\b\f\n\r\tA\u00a0\uD83D\uDE02";
                assertEquals(expected, parsed.get("s"), "unescaped string with emoji surrogate pair");
                String reencoded = MiniJson.stringify(parsed);
                Map<String, Object> reparsed = MiniJson.parseObject(reencoded);
                assertEquals(expected, reparsed.get("s"), "roundtrip escaped string");
            }
        });
    }

    private static void testMiniJsonRejectsMalformed() {
        runTest("MiniJson rejects malformed input and non-finite numbers", new Runnable() {
            @Override
            public void run() {
                assertThrows(new Runnable() {
                    @Override public void run() { MiniJson.parse("{\"a\":1,}"); }
                }, "trailing comma");
                assertThrows(new Runnable() {
                    @Override public void run() { MiniJson.parse("{\"a\":1} garbage"); }
                }, "trailing garbage");
                assertThrows(new Runnable() {
                    @Override public void run() { MiniJson.parse("{\"a\":\"line1\nline2\"}"); }
                }, "unescaped newline");
                assertThrows(new Runnable() {
                    @Override public void run() { MiniJson.parse("{\"a\":\"\\x20\"}"); }
                }, "invalid escape");
                assertThrows(new Runnable() {
                    @Override public void run() { MiniJson.parseObject("[1,2,3]"); }
                }, "array root in parseObject");
                assertThrows(new Runnable() {
                    @Override public void run() { MiniJson.stringify(Double.valueOf(Double.NaN)); }
                }, "NaN stringify");
                assertThrows(new Runnable() {
                    @Override public void run() { MiniJson.stringify(Double.valueOf(Double.POSITIVE_INFINITY)); }
                }, "Infinity stringify");
            }
        });
    }

    private static void testContractJsonStage1RoundTripAndPrivacy() {
        runTest("ContractJson Stage1 exact 11 keys and privacy", new Runnable() {
            @Override
            public void run() {
                String secretWord = "ULTRASECRETRAWCC9988";
                ReelSnapshot snap = new ReelSnapshot(
                        "aaronparnas",
                        Collections.<String>emptyList(),
                        "Aaron Parnas",
                        false,
                        "Breaking news " + secretWord);
                Stage1TriageOutput triage = stubModel().classify(
                        snap,
                        Collections.singletonList(new CCChunk(0.9, "JD Vance spoke about " + secretWord)),
                        false,
                        5.0);
                String json = ContractJson.serializeStage1(triage);
                Map<String, Object> map = MiniJson.parseObject(json);
                Set<String> expectedKeys = new HashSet<String>(Arrays.asList(
                        "should_investigate",
                        "trigger_reason",
                        "trigger_time_sec",
                        "handle",
                        "display_name",
                        "is_ad",
                        "in_post_brand",
                        "domain",
                        "claim_query",
                        "mentioned_entities",
                        "latency_ms"));
                assertEquals(expectedKeys, map.keySet(), "exact 11 keys");
                assertFalse(json.contains("cc_chunks"), "no cc_chunks key");
                assertFalse(json.contains("caption_line_1"), "no caption_line_1 key");
                assertFalse(json.contains(secretWord), "raw CC / caption secret leaked");

                // A lookup carries the words themselves, and then no summary.
                Map<String, Object> shared = MiniJson.parseObject(
                        ContractJson.serializeStage1(triage.withWords("a caption", "some speech")));
                assertEquals("a caption", shared.get("caption"), "caption shared on request");
                assertEquals("some speech", shared.get("speech"), "speech shared on request");
                assertFalse(shared.containsKey("transcript_summary"), "no summary next to the speech");
                assertEquals(triage.claimQuery, shared.get("claim_query"), "claim kept");

                Stage1TriageOutput reparsed = ContractJson.parseStage1(json);
                assertEquals(Boolean.valueOf(triage.shouldInvestigate), Boolean.valueOf(reparsed.shouldInvestigate), "shouldInvestigate");
                assertEquals(triage.triggerReason, reparsed.triggerReason, "triggerReason");
                assertEquals(triage.handle, reparsed.handle, "handle");
                assertEquals(triage.domain, reparsed.domain, "domain");
                assertEquals(triage.claimQuery, reparsed.claimQuery, "claimQuery");
                assertEquals(triage.mentionedEntities, reparsed.mentionedEntities, "entities");
                assertNull(reparsed.inPostBrand, "nullable inPostBrand");
            }
        });
    }

    private static void testContractJsonStage2VerdictAndDispute() {
        runTest("ContractJson Stage2Verdict parse and dispute report", new Runnable() {
            @Override
            public void run() {
                String json = "{"
                        + "\"level\":2,"
                        + "\"badge\":\"Industry lobby\","
                        + "\"takeaway\":\"PhRMA disclosed federal lobbying in 2025.\","
                        + "\"receipts\":[{\"title\":\"Senate LDA LD-2\",\"source_type\":\"lda\","
                        + "\"url\":\"https://lda.senate.gov/filings/123\",\"date\":\"2025-Q4\","
                        + "\"detail\":\"Reported $7M in Q4 2025.\"}],"
                        + "\"tie_category\":\"institutional_lobbying\","
                        + "\"gate2_relevant\":true,"
                        + "\"identity_resolved\":true,"
                        + "\"timing_ms\":{\"total_ms\":142.5},"
                        + "\"validation_errors\":[]"
                        + "}";
                Stage2Verdict v = ContractJson.parseStage2Verdict(json);
                assertEquals(Integer.valueOf(2), Integer.valueOf(v.level), "level");
                assertEquals("Industry lobby", v.badge, "badge");
                assertEquals("institutional_lobbying", v.tieCategory, "tieCategory");
                assertTrue(v.gate2Relevant, "gate2Relevant");
                assertTrue(v.identityResolved, "identityResolved");
                assertEquals(Integer.valueOf(1), Integer.valueOf(v.receipts.size()), "receipts size");
                assertEquals("https://lda.senate.gov/filings/123", v.receipts.get(0).url, "receipt url");

                String dispute = ContractJson.serializeDisputeReport("phrma", v);
                Map<String, Object> dObj = MiniJson.parseObject(dispute);
                assertEquals("phrma", dObj.get("handle"), "dispute handle");
                assertEquals(Long.valueOf(2L), dObj.get("level"), "dispute level");
                assertEquals("Industry lobby", dObj.get("badge"), "dispute badge");
            }
        });
    }

    // -------------------------------------------------------------------------
    // ReelTreeParser tests
    // -------------------------------------------------------------------------

    private static NodeView node(
            String viewId,
            String className,
            String text,
            String desc,
            String parentDesc,
            boolean vis,
            int l, int t, int r, int b,
            List<NodeView> children) {
        return new NodeView(viewId, className, text, desc, parentDesc, vis, l, t, r, b, children);
    }

    private static void testParseReelHappyPath() {
        runTest("ReelTreeParser visible Reel parsing", new Runnable() {
            @Override
            public void run() {
                NodeView seeMore = node("", "android.view.ViewGroup", "", "See more", "", true, 0, 1800, 300, 1880, null);
                NodeView capText = node("", "android.view.ViewGroup", "", "Breaking news update tonight…", "", true, 0, 1750, 900, 1850, null);
                NodeView capContainer = node(
                        "com.instagram.android:id/clips_caption_component",
                        "android.widget.FrameLayout", "", "", "", true, 0, 1700, 950, 1900,
                        Arrays.asList(seeMore, capText));
                NodeView author = node(
                        "com.instagram.android:id/clips_author_username",
                        "android.widget.TextView", "aaronparnas", "", "", true, 40, 1600, 400, 1680, null);
                NodeView follow = node(
                        "com.instagram.android:id/inline_follow_button",
                        "android.widget.Button", "Follow", "Follow Aaron Parnas", "", true, 420, 1600, 620, 1680, null);
                NodeView root = node("", "android.widget.FrameLayout", "", "", "", true, 0, 0, 0, 0,
                        Arrays.asList(author, follow, capContainer));

                ReelSnapshot snap = ReelTreeParser.parseReel(root, 1080, 2400);
                assertNotNull(snap, "snapshot");
                assertEquals("aaronparnas", snap.handle, "handle");
                assertEquals("Aaron Parnas", snap.displayName, "displayName");
                assertFalse(snap.isAd, "isAd");
                assertEquals("Breaking news update tonight…", snap.captionLine1, "captionLine1");
                assertEquals("aaronparnas|Breaking news update tonight…|0", snap.reelKey, "reelKey");
            }
        });
    }

    private static void testParseReelIgnoresInvisibleAndOffscreen() {
        runTest("ReelTreeParser ignores invisible and off-screen nodes", new Runnable() {
            @Override
            public void run() {
                NodeView hiddenAuthor = node(
                        "com.instagram.android:id/clips_author_username",
                        "android.widget.TextView", "ghost", "", "", false, 40, 1600, 400, 1680, null);
                NodeView offscreenAuthor = node(
                        "com.instagram.android:id/clips_author_username",
                        "android.widget.TextView", "nextreel", "", "", true, 1080, 1600, 1500, 1680, null);
                NodeView root = node("", "android.widget.FrameLayout", "", "", "", true, 0, 0, 1080, 2400,
                        Arrays.asList(hiddenAuthor, offscreenAuthor));
                assertNull(ReelTreeParser.parseReel(root, 1080, 2400), "must ignore hidden and offscreen");
            }
        });
    }

    private static void testParseReelIgnoresThreadsAndSeries() {
        runTest("ReelTreeParser ignores Threads card and IG Series promo", new Runnable() {
            @Override
            public void run() {
                NodeView threadsRoot = node("", "android.widget.FrameLayout", "", "", "", true, 0, 0, 1080, 2400,
                        Collections.singletonList(node("", "android.widget.TextView", "For you on Threads", "", "", true, 40, 800, 800, 900, null)));
                assertNull(ReelTreeParser.parseReel(threadsRoot, 1080, 2400), "Threads card ignored");

                NodeView seriesRoot = node("", "android.widget.FrameLayout", "", "", "", true, 0, 0, 1080, 2400,
                        Arrays.asList(
                                node("com.instagram.android:id/clips_author_username", "android.widget.TextView", "some_series", "", "", true, 40, 1600, 400, 1680, null),
                                node("", "android.view.ViewGroup", "Watch this series", "Watch this series", "", true, 40, 1800, 500, 1900, null)));
                assertNull(ReelTreeParser.parseReel(seriesRoot, 1080, 2400), "IG Series promo rejected");
            }
        });
    }

    private static void testParseReelCollabHandles() {
        runTest("ReelTreeParser collab handle splitting", new Runnable() {
            @Override
            public void run() {
                NodeView r1 = node("clips_author_username", "android.widget.TextView",
                        "nightcapshow_\u00a0and 4 others", "", "", true, 40, 1600, 600, 1680, null);
                ReelSnapshot s1 = ReelTreeParser.parseReel(r1, 1080, 2400);
                assertNotNull(s1, "collab others snapshot");
                assertEquals("nightcapshow_", s1.handle, "primary handle");
                assertEquals(Collections.<String>emptyList(), s1.coHandles, "4 others excluded");

                NodeView r2 = node("clips_author_username", "android.widget.TextView",
                        "@fahaadk_ and humaidjiyan_92", "", "", true, 40, 1600, 600, 1680, null);
                ReelSnapshot s2 = ReelTreeParser.parseReel(r2, 1080, 2400);
                assertNotNull(s2, "collab named snapshot");
                assertEquals("fahaadk_", s2.handle, "primary handle stripped @");
                assertEquals(Collections.singletonList("humaidjiyan_92"), s2.coHandles, "coHandle extracted");
            }
        });
    }

    private static void testParseReelAdDetectionAndDisplayNameFallback() {
        runTest("ReelTreeParser Ad detection and display name fallback", new Runnable() {
            @Override
            public void run() {
                NodeView sponsoredMedia = node(
                        "com.instagram.android:id/clips_media_component",
                        "android.widget.FrameLayout", "", "Sponsored Reel by Dr. Drew Pinsky, Double tap to play", "",
                        true, 0, 0, 1080, 2400,
                        Collections.singletonList(node(
                                "com.instagram.android:id/clips_author_username",
                                "android.widget.TextView", "drdrewpinsky", "", "", true, 40, 1600, 400, 1680, null)));
                ReelSnapshot s1 = ReelTreeParser.parseReel(sponsoredMedia, 1080, 2400);
                assertNotNull(s1, "sponsored snapshot");
                assertTrue(s1.isAd, "Sponsored Reel by -> isAd");
                assertEquals("Dr. Drew Pinsky", s1.displayName, "media display name preserved Dr.");

                NodeView adPillRoot = node("", "android.widget.FrameLayout", "", "", "", true, 0, 0, 1080, 2400,
                        Arrays.asList(
                                node("com.instagram.android:id/clips_author_username", "android.widget.TextView", "brand_x", "", "", true, 40, 1600, 400, 1680, null),
                                node("", "android.widget.TextView", "Ad", "Ad", "", true, 40, 1700, 120, 1760, null)));
                ReelSnapshot s2 = ReelTreeParser.parseReel(adPillRoot, 1080, 2400);
                assertNotNull(s2, "Ad pill snapshot");
                assertTrue(s2.isAd, "Ad pill -> isAd");
            }
        });
    }

    private static void testParseReelAdWithoutUsernameAndSeriesFrom() {
        runTest("ReelTreeParser Ad without clips_author_username and Series From suppression", new Runnable() {
            @Override
            public void run() {
                // Single-brand Ad with inline_follow_button and no clips_author_username.
                NodeView singleAdInfo = node(
                        "com.instagram.android:id/clips_author_info_component",
                        "android.view.ViewGroup", "", "", "", true, 40, 1600, 700, 1700,
                        Arrays.asList(
                                node("com.instagram.android:id/clips_author_profile_pic", "android.widget.ImageView", "", "Profile picture", "", true, 40, 1610, 120, 1690, null),
                                node("", "android.view.ViewGroup", "googleplay", "googleplay", "", true, 140, 1610, 380, 1690, null),
                                node("com.instagram.android:id/inline_follow_button", "android.widget.Button", "Follow", "Follow googleplay", "", true, 400, 1610, 580, 1690, null)));
                NodeView singleAdRoot = node("", "android.widget.FrameLayout", "", "", "", true, 0, 0, 1080, 2400,
                        Arrays.asList(
                                singleAdInfo,
                                node("", "android.widget.TextView", "Ad", "Ad", "", true, 960, 2100, 1040, 2160, null)));
                ReelSnapshot s1 = ReelTreeParser.parseReel(singleAdRoot, 1080, 2400);
                assertNotNull(s1, "single-brand Ad parsed");
                assertTrue(s1.isAd, "single-brand Ad flag");
                assertEquals("googleplay", s1.handle, "single-brand Ad handle");

                // Collab Ad without inline_follow_button or clips_author_username.
                NodeView collabAdInfo = node(
                        "com.instagram.android:id/clips_author_info_component",
                        "android.view.ViewGroup", "", "", "", true, 40, 1600, 820, 1700,
                        Arrays.asList(
                                node("com.instagram.android:id/clips_author_profile_pic", "android.widget.ImageView", "", "Profile picture", "", true, 40, 1610, 120, 1690, null),
                                node("", "android.widget.TextView", "Verified", "Verified", "", true, 130, 1610, 170, 1690, null),
                                node("", "android.view.ViewGroup", "leannemorgancomedy and foundayo_us", "leannemorgancomedy and foundayo_us", "", true, 140, 1610, 800, 1690, null)));
                NodeView collabAdRoot = node("", "android.widget.FrameLayout", "", "", "", true, 0, 0, 1080, 2400,
                        Arrays.asList(
                                collabAdInfo,
                                node("", "android.widget.TextView", "Ad", "Ad", "", true, 960, 2100, 1040, 2160, null)));
                ReelSnapshot s2 = ReelTreeParser.parseReel(collabAdRoot, 1080, 2400);
                assertNotNull(s2, "collab Ad parsed");
                assertTrue(s2.isAd, "collab Ad flag");
                assertEquals("leannemorgancomedy", s2.handle, "collab Ad primary handle");
                assertEquals(Collections.singletonList("foundayo_us"), s2.coHandles, "collab Ad co-handle");

                // Non-Ad with multi-word Series title in clips_author_username must be rejected.
                NodeView seriesTitleRoot = node("com.instagram.android:id/clips_author_username",
                        "android.widget.TextView", "Blueberry Fudge", "", "", true, 40, 1600, 500, 1680, null);
                assertNull(ReelTreeParser.parseReel(seriesTitleRoot, 1080, 2400), "non-Ad multi-word title rejected");

                // Series promo with "From dramabox_official" inside clips_author_info_component rejected before pill mounts.
                NodeView seriesFromInfo = node(
                        "com.instagram.android:id/clips_author_info_component",
                        "android.view.ViewGroup", "", "", "", true, 40, 1600, 700, 1700,
                        Arrays.asList(
                                node("", "android.widget.TextView", "Rescued by the Rugged Mountain Man", "", "", true, 140, 1610, 680, 1650, null),
                                node("", "android.widget.TextView", "From dramabox_official", "", "", true, 140, 1650, 520, 1690, null)));
                NodeView seriesFromRoot = node("", "android.widget.FrameLayout", "", "", "", true, 0, 0, 1080, 2400,
                        Collections.singletonList(seriesFromInfo));
                assertNull(ReelTreeParser.parseReel(seriesFromRoot, 1080, 2400), "Series From line rejected");
            }
        });
    }

    private static void testExtractLiveCaptionFilters() {
        runTest("ReelTreeParser.extractLiveCaption filters", new Runnable() {
            @Override
            public void run() {
                int h = 2400;
                NodeView valid = node("", "android.view.ViewGroup",
                        "Here is what you need to know about Ozempic",
                        "Here is what you need to know about Ozempic",
                        "", true, 40, 1200, 1000, 1380, null);
                assertEquals("Here is what you need to know about Ozempic",
                        ReelTreeParser.extractLiveCaption(valid, h), "valid live CC");

                assertNull(ReelTreeParser.extractLiveCaption(
                        node("com.instagram.android:id/scrubber", "android.view.ViewGroup", "0:03", "0:03", "", true, 0, 2200, 1080, 2300, null), h),
                        "scrubber rejected");
                assertNull(ReelTreeParser.extractLiveCaption(
                        node("", "android.widget.SeekBar", "0:03", "0:03", "", true, 0, 2200, 1080, 2300, null), h),
                        "SeekBar rejected");
                assertNull(ReelTreeParser.extractLiveCaption(
                        node("com.instagram.android:id/some_id", "android.view.ViewGroup", "text", "text", "", true, 0, 1200, 500, 1300, null), h),
                        "non-empty viewId rejected");
                assertNull(ReelTreeParser.extractLiveCaption(
                        node("", "android.widget.TextView", "text", "text", "", true, 0, 1200, 500, 1300, null), h),
                        "non-ViewGroup rejected");
                assertNull(ReelTreeParser.extractLiveCaption(
                        node("", "android.view.ViewGroup", "foo", "bar", "", true, 0, 1200, 500, 1300, null), h),
                        "mismatched text/desc rejected");
                assertNull(ReelTreeParser.extractLiveCaption(
                        node("", "android.view.ViewGroup", "Nice clip!", "Nice clip!", "bob commented: Nice clip!", true, 0, 1200, 500, 1300, null), h),
                        "comment bubble rejected");
                assertNull(ReelTreeParser.extractLiveCaption(
                        node("", "android.view.ViewGroup", "Not interested", "Not interested", "", true, 0, 1200, 500, 1300, null), h),
                        "Not interested pill rejected");
                assertNull(ReelTreeParser.extractLiveCaption(
                        node("", "android.view.ViewGroup", "Interested", "Interested", "", true, 0, 1200, 500, 1300, null), h),
                        "Interested pill rejected");
                assertNull(ReelTreeParser.extractLiveCaption(
                        node("", "android.view.ViewGroup", "Watch this series", "Watch this series", "", true, 0, 1200, 500, 1300, null), h),
                        "Watch this series pill rejected");
                assertNull(ReelTreeParser.extractLiveCaption(
                        node("", "android.view.ViewGroup", "Reels", "Reels", "", true, 0, 100, 300, 500, null), h),
                        "top-bar bottom < 0.25*H rejected");
                assertNull(ReelTreeParser.extractLiveCaption(
                        node("", "android.view.ViewGroup", "Hidden", "Hidden", "", false, 0, 1200, 500, 1300, null), h),
                        "invisible rejected");
            }
        });
    }

    // -------------------------------------------------------------------------
    // Stage0Rules tests
    // -------------------------------------------------------------------------

    private static void testNormalizeHandle() {
        runTest("Stage0Rules.normalizeHandle", new Runnable() {
            @Override
            public void run() {
                assertEquals("nightcapshow_", Stage0Rules.normalizeHandle("@nightcapshow_\u00a0and 4 others"), "strip @ and nbsp collab");
                assertEquals("espn", Stage0Rules.normalizeHandle("  @@espn  "), "strip multiple @");
            }
        });
    }

    private static void testStage0AdsAndSponsors() {
        runTest("Instagram ads stay silent, sponsored posts go to the model", new Runnable() {
            @Override
            public void run() {
                // 0a: ig_ad stays silent (already disclosed by IG), manual tap still allowed.
                Stage1TriageOutput tAd = stubModel().classify(
                        new ReelSnapshot("drinkag1", null, "AG1", true, "Daily greens"),
                        Collections.<CCChunk>emptyList(), false, 5.0);
                assertFalse(tAd.shouldInvestigate, "ig_ad stays silent");
                assertEquals("ig_ad", tAd.triggerReason, "ig_ad reason");
                assertEquals("AG1", tAd.inPostBrand, "ig_ad brand");
                assertEquals("none", tAd.domain, "ig_ad domain none");
                assertEquals("", tAd.claimQuery, "ig_ad empty query");
                assertEquals(Collections.<String>emptyList(), tAd.mentionedEntities, "ig_ad empty entities");

                Stage1TriageOutput tAdManual = stubModel().classify(
                        new ReelSnapshot("drinkag1", null, "AG1", true, "Daily greens"),
                        Collections.<CCChunk>emptyList(), true, 5.0);
                assertTrue(tAdManual.shouldInvestigate, "ig_ad manual tap investigates");
                assertEquals("manual_tap", tAdManual.triggerReason, "ig_ad manual_tap reason");

                // A sponsor says nothing about what the video claims, so the model decides.
                String claim = "Congress passed a tax bill"; // The stand-in model says yes to this.
                for (String sponsor : new String[] {
                        " #ad", " Paid partnership with AG1", " Use code SAVE20 at checkout", " @raisingcanes"}) {
                    assertEquals("claim_detected", stubModel().classify(
                            new ReelSnapshot("creator1", null, "C1", false, claim + sponsor),
                            Collections.<CCChunk>emptyList(), false, 5.0).triggerReason, sponsor);
                    assertEquals("silent_banter", stubModel().classify(
                            new ReelSnapshot("creator1", null, "C1", false, "Good morning everyone" + sponsor),
                            Collections.<CCChunk>emptyList(), false, 5.0).triggerReason, "no claim," + sponsor);
                }
                assertEquals("claim_detected", stubModel().classify(
                        new ReelSnapshot("podcaster", null, "Pod", false, "New episode out"),
                        Collections.singletonList(new CCChunk(1.4, "Today's show is sponsored by BetterHelp. " + claim)),
                        false, 5.0).triggerReason, "spoken sponsor");
            }
        });
    }

    private static void testStage0dNoCcAndManualTap() {
        runTest("Stage 0d silent_no_cc and manual_tap", new Runnable() {
            @Override
            public void run() {
                ReelSnapshot noCc = new ReelSnapshot("vincentchanco", null, "Vincent Chanco", false, "See more");
                Stage1TriageOutput silent = stubModel().classify(noCc, Collections.<CCChunk>emptyList(), false, 5.0);
                assertFalse(silent.shouldInvestigate, "silent");
                assertEquals("silent_no_cc", silent.triggerReason, "silent_no_cc");

                ReelSnapshot bakery = new ReelSnapshot("small_bakery_mom", null, "Maya Patel", false, "Sourdough loaves ready at 9am!");
                Stage1TriageOutput manual = stubModel().classify(bakery, Collections.<CCChunk>emptyList(), true, 5.0);
                assertTrue(manual.shouldInvestigate, "manual tap overrides silence");
                assertEquals("manual_tap", manual.triggerReason, "manual_tap");

                Stage2Verdict l0Manual = Stage2Verdict.emptyLevel0(true);
                assertEquals(Stage0Rules.MANUAL_TAP_EMPTY_TAKEAWAY, l0Manual.takeaway, "exact disclaimer");
            }
        });
    }

    private static void testStage0eApprovedNews() {
        runTest("Stage 0e approved news outlets stay silent, exact account only", new Runnable() {
            @Override
            public void run() {
                String claim = "Congress passed a tax bill"; // The stand-in model says yes to this.
                for (String outlet : new String[] {"reuters", "npr", "cbsnews", "cnbc", "@Reuters"}) {
                    Stage1TriageOutput out = stubModel().classify(
                            new ReelSnapshot(outlet, null, "News", false, claim), null, false, 5.0);
                    assertFalse(out.shouldInvestigate, outlet + " stays silent");
                    assertEquals("news_outlet", out.triggerReason, outlet + " reason");
                }

                // Lookalikes, people naming the outlet, and posts shared with someone else are still checked.
                for (ReelSnapshot other : new ReelSnapshot[] {
                        new ReelSnapshot("reuters_fan", null, "Reuters", false, claim),
                        new ReelSnapshot("someone", null, "Reuters", false, claim + ", says @reuters"),
                        new ReelSnapshot("reuters", Collections.singletonList("abrand"), "Reuters", false, claim),
                        new ReelSnapshot("reuters and 2 others", null, "Reuters", false, claim)}) {
                    assertEquals("claim_detected",
                            stubModel().classify(other, null, false, 5.0).triggerReason, other.handle);
                }

                // A tap still works, and a labelled ad keeps its own reason.
                assertTrue(stubModel().classify(
                        new ReelSnapshot("reuters", null, "Reuters", false, claim), null, true, 5.0)
                        .shouldInvestigate, "tap works");
                assertEquals("ig_ad", stubModel().classify(
                        new ReelSnapshot("reuters", null, "Reuters", true, claim), null, false, 5.0)
                        .triggerReason, "ad reason");

                FakeScheduler fs = new FakeScheduler();
                RecordingListener l = new RecordingListener();
                ReelDwellController ctrl = new ReelDwellController(fs, fs, l, stubModel());
                ctrl.onTreeObserved(new ReelSnapshot("reuters", null, "Reuters", false, claim));
                fs.advanceBy(400);
                ctrl.onCaptionText(claim);
                fs.advanceBy(30000);
                assertEquals(Integer.valueOf(0), Integer.valueOf(l.stage2Requests.size()), "no lookup");
            }
        });
    }

    // -------------------------------------------------------------------------
    // ReelDwellController tests + fake clock/scheduler
    // -------------------------------------------------------------------------

    /** The real classifier around a stand-in model that says yes to the claims used in these tests. */
    private static ModelStage1Classifier stubModel() {
        return new ModelStage1Classifier(new LocalModel() {
            @Override public String name() { return "stub"; }
            @Override public boolean isReady() { return true; }
            @Override public String generate(String system, String user, String pattern) {
                return user.matches("(?s).*(GLP-1|JD Vance|Prime Hydration|Congress|Tariffs).*")
                        ? "{\"should_investigate\":true,\"domain\":\"politics_policy\","
                                + "\"claim_query\":\"test topic\",\"mentioned_entities\":[]}"
                        : "{\"should_investigate\":false}";
            }
        });
    }

    private static final class FakeScheduler implements ReelDwellController.Clock, ReelDwellController.Scheduler {
        long nowMs = 1000L;
        long nextSeq = 0L;
        final PriorityQueue<ScheduledTask> queue = new PriorityQueue<ScheduledTask>();

        @Override
        public long uptimeMillis() {
            return nowMs;
        }

        @Override
        public ReelDwellController.Cancellable postDelayed(long delayMs, Runnable task) {
            final ScheduledTask st = new ScheduledTask(nowMs + Math.max(0L, delayMs), nextSeq++, task);
            queue.add(st);
            return new ReelDwellController.Cancellable() {
                @Override
                public void cancel() {
                    st.cancelled = true;
                }
            };
        }

        void advanceBy(long deltaMs) {
            long target = nowMs + deltaMs;
            while (!queue.isEmpty() && queue.peek().fireAtMs <= target) {
                ScheduledTask st = queue.poll();
                if (st.cancelled) {
                    continue;
                }
                nowMs = st.fireAtMs;
                st.task.run();
            }
            nowMs = target;
        }

        int pendingActiveCount() {
            int count = 0;
            for (ScheduledTask st : queue) {
                if (!st.cancelled) {
                    count++;
                }
            }
            return count;
        }
    }

    private static final class ScheduledTask implements Comparable<ScheduledTask> {
        final long fireAtMs;
        final long seq;
        final Runnable task;
        boolean cancelled = false;

        ScheduledTask(long fireAtMs, long seq, Runnable task) {
            this.fireAtMs = fireAtMs;
            this.seq = seq;
            this.task = task;
        }

        @Override
        public int compareTo(ScheduledTask other) {
            int cmp = Long.compare(this.fireAtMs, other.fireAtMs);
            return cmp != 0 ? cmp : Long.compare(this.seq, other.seq);
        }
    }

    private static final class RecordingListener implements ReelDwellController.Listener {
        int clearedCount = 0;
        final List<String> settledKeys = new ArrayList<String>();
        final List<String> manualLoadingKeys = new ArrayList<String>();
        final List<Stage2Verdict> verdicts = new ArrayList<Stage2Verdict>();
        final List<String> verdictKeys = new ArrayList<String>();
        final List<Boolean> verdictManualFlags = new ArrayList<Boolean>();
        final List<Stage1TriageOutput> stage2Requests = new ArrayList<Stage1TriageOutput>();
        final List<String> stage2Keys = new ArrayList<String>();
        final List<Boolean> stage2ManualFlags = new ArrayList<Boolean>();

        @Override public void onReelCleared() { clearedCount++; }
        @Override public void onReelSettled(ReelSnapshot s) { settledKeys.add(s.reelKey); }
        @Override public void onManualTapLoading(String k, ReelSnapshot s) { manualLoadingKeys.add(k); }
        @Override public void onVerdictReady(String k, ReelSnapshot s, Stage2Verdict v, boolean m) {
            verdictKeys.add(k);
            verdicts.add(v);
            verdictManualFlags.add(Boolean.valueOf(m));
        }
        @Override public void onRequestStage2(String k, Stage1TriageOutput t, boolean m) {
            stage2Keys.add(k);
            stage2Requests.add(t);
            stage2ManualFlags.add(Boolean.valueOf(m));
        }
    }

    private static void testDwellDebounceCancelsOnQuickSwipe() {
        runTest("ReelDwellController 400ms settle debounce cancels on quick swipe", new Runnable() {
            @Override
            public void run() {
                FakeScheduler fs = new FakeScheduler();
                RecordingListener l = new RecordingListener();
                ReelDwellController ctrl = new ReelDwellController(fs, fs, l, stubModel());

                ReelSnapshot a = new ReelSnapshot("creator_a", null, "A", false, "clip A");
                ReelSnapshot b = new ReelSnapshot("creator_b", null, "B", false, "clip B");
                ctrl.onTreeObserved(a);
                fs.advanceBy(200);
                assertEquals(Integer.valueOf(0), Integer.valueOf(l.settledKeys.size()), "not settled at 200ms");

                ctrl.onTreeObserved(b);
                fs.advanceBy(399);
                assertEquals(Integer.valueOf(0), Integer.valueOf(l.settledKeys.size()), "still not settled at 399ms");
                fs.advanceBy(1);
                assertEquals(Collections.singletonList(b.reelKey), l.settledKeys, "only B settled");
            }
        });
    }

    private static void testDwellRepeatedSameReelNoReset() {
        runTest("ReelDwellController repeated same reel does not reset timers", new Runnable() {
            @Override
            public void run() {
                FakeScheduler fs = new FakeScheduler();
                RecordingListener l = new RecordingListener();
                ReelDwellController ctrl = new ReelDwellController(fs, fs, l, stubModel());

                ReelSnapshot a = new ReelSnapshot("creator_a", null, "A", false, "clip A");
                ctrl.onTreeObserved(a);
                fs.advanceBy(250);
                ctrl.onTreeObserved(new ReelSnapshot("creator_a", null, "A", false, "clip A"));
                fs.advanceBy(150);
                assertEquals(Collections.singletonList(a.reelKey), l.settledKeys, "settled at original 400ms");
                int clearsAfterSettle = l.clearedCount;
                ctrl.onTreeObserved(new ReelSnapshot("creator_a", null, "A", false, "clip A"));
                assertEquals(Integer.valueOf(clearsAfterSettle), Integer.valueOf(l.clearedCount), "no clear on duplicate");
            }
        });
    }

    private static void testDwellStage0InstantAndCaptionClaimWaits() {
        runTest("ReelDwellController Stage 0 stays silent; caption claim waits for 4.5s gate", new Runnable() {
            @Override
            public void run() {
                FakeScheduler fs = new FakeScheduler();
                RecordingListener l = new RecordingListener();
                ReelDwellController ctrl = new ReelDwellController(fs, fs, l, stubModel());

                ReelSnapshot ad = new ReelSnapshot("drinkag1", null, "AG1", true, "Daily scoop");
                ctrl.onTreeObserved(ad);
                fs.advanceBy(400);
                assertEquals(Integer.valueOf(0), Integer.valueOf(l.verdicts.size()), "ig_ad stays silent");
                assertEquals(Integer.valueOf(0), Integer.valueOf(l.stage2Requests.size()), "0 Stage 2 calls");

                // Non-Stage-0 caption claim must NOT emit L0 at settle; must call Stage 2 at 4.5s.
                ReelSnapshot claimCap = new ReelSnapshot("drdrewpinsky", null, "Dr. Drew", false,
                        "Why I talk to patients about GLP-1 weight loss drugs");
                ctrl.onTreeObserved(claimCap);
                fs.advanceBy(400);
                assertEquals(Integer.valueOf(0), Integer.valueOf(l.verdicts.size()), "no premature Stage 0 verdict");
                fs.advanceBy(4499);
                assertEquals(Integer.valueOf(0), Integer.valueOf(l.stage2Requests.size()), "held before 4.5s");
                fs.advanceBy(1);
                assertEquals(Integer.valueOf(1), Integer.valueOf(l.stage2Requests.size()), "fires at 4.5s gate");
                assertEquals("claim_detected", l.stage2Requests.get(0).triggerReason, "claim_detected");
            }
        });
    }

    private static void testDwellSpokenSponsorIsStillChecked() {
        runTest("ReelDwellController still checks a Reel after a spoken sponsor", new Runnable() {
            @Override
            public void run() {
                FakeScheduler fs = new FakeScheduler();
                RecordingListener l = new RecordingListener();
                ReelDwellController ctrl = new ReelDwellController(fs, fs, l, stubModel());

                ctrl.onTreeObserved(new ReelSnapshot("pod", null, "Pod", false, "Episode 42"));
                fs.advanceBy(400);
                fs.advanceBy(1100);
                ctrl.onCaptionText("This clip is sponsored by BetterHelp.");
                ctrl.onCaptionText("Congress passed a tax bill");
                fs.advanceBy(3400); // Past the 4.5 second check.
                assertEquals(Integer.valueOf(1), Integer.valueOf(l.stage2Requests.size()), "looked up");
            }
        });
    }

    private static void testDwellHoldUntil3sAndPrimaryGate() {
        runTest("ReelDwellController holds Stage 2 until >=3s and fires at 4.5s", new Runnable() {
            @Override
            public void run() {
                FakeScheduler fs = new FakeScheduler();
                RecordingListener l = new RecordingListener();
                ReelDwellController ctrl = new ReelDwellController(fs, fs, l, stubModel());

                ctrl.onTreeObserved(new ReelSnapshot("aaronparnas", null, "Aaron Parnas", false, "Tonight…"));
                fs.advanceBy(400);
                fs.advanceBy(800);
                ctrl.onCaptionText("JD Vance just spoke about federal policy");
                assertEquals(Integer.valueOf(0), Integer.valueOf(l.stage2Requests.size()), "held at 0.8s");

                fs.advanceBy(2199); // t = 2999ms
                assertEquals(Integer.valueOf(0), Integer.valueOf(l.stage2Requests.size()), "held at 2.999s");

                // Fires at 4.5s primary gate when no new chunk arrives after 3s
                fs.advanceBy(1501); // t = 4500ms
                assertEquals(Integer.valueOf(1), Integer.valueOf(l.stage2Requests.size()), "fired at 4.5s");

                // Chunk arriving at 3.2s triggers immediately without waiting for 4.5s
                FakeScheduler fs2 = new FakeScheduler();
                RecordingListener l2 = new RecordingListener();
                ReelDwellController ctrl2 = new ReelDwellController(fs2, fs2, l2, stubModel());
                ctrl2.onTreeObserved(new ReelSnapshot("loganpaul", null, "Logan Paul", false, "Taste test"));
                fs2.advanceBy(400);
                fs2.advanceBy(3200);
                ctrl2.onCaptionText("Prime Hydration has zero sugar electrolytes");
                assertEquals(Integer.valueOf(1), Integer.valueOf(l2.stage2Requests.size()), "fires immediately at 3.2s");
            }
        });
    }

    private static void testDwellKeepsCheckingForAsLongAsTheyWatch() {
        runTest("ReelDwellController keeps checking a long Reel, but not its loops", new Runnable() {
            @Override
            public void run() {
                final FakeScheduler fs = new FakeScheduler();
                final RecordingListener rl = new RecordingListener();
                final int[] checks = {0};
                Stage1Classifier findsLateClaim = new Stage1Classifier() {
                    @Override public String backendName() { return "stub"; }
                    @Override public boolean isAvailable() { return true; }
                    @Override public Stage1TriageOutput classify(
                            ReelSnapshot snapshot, List<CCChunk> chunks, boolean tap, double windowSec) {
                        checks[0]++;
                        boolean claim = false;
                        for (CCChunk c : chunks) {
                            claim |= c.tSec <= windowSec && c.text.contains("cures");
                        }
                        return claim
                                ? new Stage1TriageOutput(true, "claim_detected", 0, snapshot.handle, "", false, null,
                                        "health_pharma", "a claim", Collections.<String>emptyList(), 0)
                                : Stage0Rules.noClaim(snapshot, tap, "silent_banter", 0, System.nanoTime());
                    }
                };
                java.util.concurrent.Executor inline = new java.util.concurrent.Executor() {
                    @Override public void execute(Runnable task) { task.run(); }
                };
                ReelDwellController c = new ReelDwellController(fs, fs, rl, findsLateClaim, inline);
                c.onTreeObserved(new ReelSnapshot("talker", null, "", false, "cap"));
                fs.advanceBy(400);
                for (int second = 0; second < 40; second += 5) {
                    c.onCaptionText("line at " + second);
                    fs.advanceBy(5000);
                }
                int whileTalking = checks[0];
                assertTrue(whileTalking >= 6, "still checking after 15 seconds, checks: " + whileTalking);
                fs.advanceBy(6000);
                int settled = checks[0];

                for (int second = 0; second < 40; second += 5) { // The Reel loops: the same captions again.
                    c.onCaptionText("line at " + second);
                    fs.advanceBy(5000);
                }
                assertEquals(Integer.valueOf(settled), Integer.valueOf(checks[0]), "a loop is not checked again");
                assertEquals(Integer.valueOf(0), Integer.valueOf(rl.stage2Requests.size()), "no claim so far");

                c.onCaptionText("this cures everything");
                fs.advanceBy(6000);
                assertEquals(Integer.valueOf(1), Integer.valueOf(rl.stage2Requests.size()), "late claim looked up");
                assertEquals(Integer.valueOf(0), Integer.valueOf(fs.pendingActiveCount()), "checks stop once found");

                c.onManualTap(); // A tap late in the Reel reads the late words too.
                fs.advanceBy(0);
                assertEquals("claim_detected", rl.stage2Requests.get(1).triggerReason, "tap after 30 seconds");
            }
        });
    }

    private static void testDwellLateHookAndWorkerStage1Recheck() {
        runTest("ReelDwellController 9s late-hook recheck and worker Stage 1 bounding", new Runnable() {
            @Override
            public void run() {
                final int[] classifyCalls = new int[]{0};
                Stage1Classifier counting = new Stage1Classifier() {
                    @Override public String backendName() { return "counting-stub"; }
                    @Override public boolean isAvailable() { return true; }
                    @Override public Stage1TriageOutput classify(
                            ReelSnapshot s, List<CCChunk> cc, boolean manualTap, double windowSec) {
                        classifyCalls[0]++;
                        return stubModel().classify(s, cc, manualTap, windowSec);
                    }
                };
                java.util.concurrent.Executor inlineWorker = new java.util.concurrent.Executor() {
                    @Override public void execute(Runnable command) { command.run(); }
                };
                FakeScheduler fs = new FakeScheduler();
                RecordingListener l = new RecordingListener();
                ReelDwellController ctrl = new ReelDwellController(fs, fs, l, counting, inlineWorker);

                ReelSnapshot s = new ReelSnapshot("creator", null, "Creator", false, "Storytime");
                ctrl.onTreeObserved(s);
                fs.advanceBy(400);
                fs.advanceBy(1000);
                ctrl.onCaptionText("Just hanging out in the studio");
                fs.advanceBy(3500); // t = 4500ms primary gate
                assertEquals(Integer.valueOf(1), Integer.valueOf(classifyCalls[0]), "worker stage1 called at 4.5s");

                // No new chunk before 9s -> silent (no wasted call)
                fs.advanceBy(4500); // t = 9000ms
                assertEquals(Integer.valueOf(1), Integer.valueOf(classifyCalls[0]), "no duplicate call without new CC");

                // New chunk arrives at 10s while worker-backed mode active; waits for 15s recheck
                fs.advanceBy(1000); // t = 10000ms
                ctrl.onCaptionText("Actually Congress passed a huge tax bill affecting tariffs");
                assertEquals(Integer.valueOf(1), Integer.valueOf(classifyCalls[0]), "bounded until 15s recheck");
                fs.advanceBy(5000); // t = 15000ms
                assertEquals(Integer.valueOf(2), Integer.valueOf(classifyCalls[0]), "15s late recheck fired with new CC");
                assertEquals(Integer.valueOf(1), Integer.valueOf(l.stage2Requests.size()), "stage2 fired on late claim");

                // Late hook: early banter, no CC at 9s -> stays silent
                FakeScheduler fs2 = new FakeScheduler();
                RecordingListener l2 = new RecordingListener();
                ReelDwellController ctrl2 = new ReelDwellController(fs2, fs2, l2, stubModel());
                ctrl2.onTreeObserved(new ReelSnapshot("espn", null, "ESPN", false, "Mirror joke"));
                fs2.advanceBy(400);
                fs2.advanceBy(1000);
                ctrl2.onCaptionText("get your hair done");
                fs2.advanceBy(15000);
                assertEquals(Integer.valueOf(0), Integer.valueOf(l2.stage2Requests.size()), "banter stays silent through 15s");
            }
        });
    }

    private static void testClaimContextContract() {
        runTest("Claim context is parsed, kept in the report, and never shown as a failed lookup", () -> {
            String claim = "\"claim_context\":{\"badge\":\"No thyroid trials\",\"takeaway\":\"No trials show it.\","
                    + "\"context_category\":\"factual_error\",\"receipts\":[{\"title\":\"NIH\",\"source_type\":\"web\","
                    + "\"url\":\"https://nih.gov/a\",\"date\":\"2026\",\"detail\":\"d\"}]}";
            Stage2Verdict only = ContractJson.parseStage2Verdict(
                    "{\"level\":0," + claim + ",\"validation_errors\":[\"tie_error:QuotaError\"]}");
            assertTrue(only.hasClaimContext() && !only.hasTie() && only.hasAnyFinding(), "claim only");
            assertFalse(only.lookupFailed(), "a finding is not a failed lookup");
            assertEquals("No thyroid trials", only.claimContext.badge, "badge");
            assertEquals("factual_error", only.claimContext.contextCategory, "category");
            assertEquals("https://nih.gov/a", only.claimContext.receipts.get(0).url, "source");

            @SuppressWarnings("unchecked")
            Map<String, Object> reported = (Map<String, Object>) MiniJson.parseObject(
                    ContractJson.serializeDisputeReport("maker", only)).get("claim_context");
            assertEquals("No trials show it.", reported.get("takeaway"), "report takeaway");
            assertEquals(Integer.valueOf(1), Integer.valueOf(((List<?>) reported.get("receipts")).size()), "report sources");

            Stage2Verdict both = ContractJson.parseStage2Verdict("{\"level\":3,\"badge\":\"Founder\"," + claim + "}");
            assertTrue(both.hasTie() && both.hasClaimContext(), "both");
            assertFalse(both.tieLeads(), "a loose tie leaves the badge to the claim");
            Stage2Verdict strong = ContractJson.parseStage2Verdict(
                    "{\"level\":3,\"badge\":\"Founder\",\"gate2_relevant\":true," + claim + "}");
            assertTrue(strong.tieLeads(), "a strong tie is the badge");
            assertTrue(ContractJson.parseStage2Verdict("{\"level\":2,\"badge\":\"Founder\"}").tieLeads(), "a tie alone");
            assertFalse(only.tieLeads(), "no tie");
            String arguable = claim.replace("\"badge\":\"No", "\"finding\":\"arguable\",\"badge\":\"No");
            String defensible = arguable.replace("arguable", "defensible");
            String strongTie = "{\"level\":3,\"badge\":\"Founder\",\"gate2_relevant\":true,";
            String[][] severities = {
                    {"{\"level\":0," + claim + "}", "high"}, {"{\"level\":0," + arguable + "}", "medium"},
                    {"{\"level\":0," + defensible + "}", "low"},
                    {strongTie + claim + "}", "medium"}, {strongTie + defensible + "}", "medium"},
                    {"{\"level\":3,\"badge\":\"Founder\"," + defensible + "}", "low"},
                    {"{\"level\":1,\"badge\":\"Founder\"}", "medium"}, {"{\"level\":0}", "none"}};
            String strongUnder = "{\"level\":3,\"badge\":\"Founder\",\"tie_is_strong\":true,";
            String[][] halves = {{strongUnder + claim + "}", "true"}, {strongUnder + defensible + "}", "false"},
                    {"{\"level\":3,\"badge\":\"Founder\"," + claim + "}", "false"}, {strongTie + arguable + "}", "false"},
                    {"{\"level\":0,\"tie_is_strong\":true," + claim + "}", "false"}};
            for (String[] c : halves) {
                Stage2Verdict v = ContractJson.parseStage2Verdict(c[0]);
                assertEquals(Boolean.valueOf(c[1]), Boolean.valueOf(v.showsBoth()), c[0]);
                assertEquals(Boolean.valueOf(c[1]), MiniJson.parseObject(ContractJson.serializeDisputeReport("maker", v)).get("shows_both"), "report both");
            }
            for (String[] c : severities) {
                Stage2Verdict v = ContractJson.parseStage2Verdict(c[0]);
                assertEquals(c[1], v.severity(), c[0]);
                assertEquals(c[1], MiniJson.parseObject(ContractJson.serializeDisputeReport("maker", v)).get("severity"), "report severity");
            }
            for (Stage2Verdict v : new Stage2Verdict[]{both, strong}) {
                assertEquals(Boolean.valueOf(v.tieLeads()), MiniJson.parseObject(
                        ContractJson.serializeDisputeReport("maker", v)).get("tie_leads"), "report says which leads");
            }

            for (String none : new String[]{"{\"level\":0}", "{\"level\":0,\"claim_context\":null}",
                    "{\"level\":0,\"claim_context\":{\"badge\":\" \",\"takeaway\":\"x\"}}"}) {
                assertFalse(ContractJson.parseStage2Verdict(none).hasAnyFinding(), none);
            }
            for (String prefix : new String[]{"tie_error:", "claim_context_error:", "stage2_error:"}) {
                assertTrue(ContractJson.parseStage2Verdict(
                        "{\"level\":0,\"validation_errors\":[\"" + prefix + "TimeoutError\"]}").lookupFailed(), prefix);
                assertFalse(ContractJson.parseStage2Verdict(
                        "{\"level\":2,\"validation_errors\":[\"" + prefix + "TimeoutError\"]}").lookupFailed(),
                        prefix + " beside a tie");
            }
        });
    }

    private static void testFailedLookupIsNotAnEmptyResult() {
        runTest("A failed lookup says so instead of 'Nothing documented found'", new Runnable() {
            @Override
            public void run() {
                String empty = "{\"level\":0,\"badge\":null,\"takeaway\":\"\",\"receipts\":[],\"validation_errors\":[";
                Stage2Verdict broken = ContractJson.parseStage2Verdict(empty + "\"stage2_error:QuotaError\"]}");
                Stage2Verdict nothing = ContractJson.parseStage2Verdict(empty + "]}");
                // A finding our own checks dropped is a finished lookup.
                Stage2Verdict dropped = ContractJson.parseStage2Verdict(empty + "\"unsupported_quote\"]}");
                assertTrue(broken.lookupFailed(), "server error code");
                assertTrue(Stage2Verdict.failedLookup("HTTP 500").lookupFailed(), "no answer from the server");
                assertFalse(nothing.lookupFailed(), "nothing found");
                assertFalse(dropped.lookupFailed(), "dropped by a check");

                assertEquals("The lookup did not finish. Try again in a minute.", broken.emptyMessage(), "failed");
                assertEquals(Stage0Rules.MANUAL_TAP_EMPTY_TAKEAWAY, nothing.emptyMessage(), "nothing found");
                assertEquals(Stage0Rules.MANUAL_TAP_EMPTY_TAKEAWAY, dropped.emptyMessage(), "dropped");
            }
        });
    }

    private static void testDwellIgnoresStaleCallbacksAfterSwipe() {
        runTest("ReelDwellController drops stale Stage2 results after swipe", new Runnable() {
            @Override
            public void run() {
                FakeScheduler fs = new FakeScheduler();
                RecordingListener l = new RecordingListener();
                ReelDwellController ctrl = new ReelDwellController(fs, fs, l, stubModel());

                ReelSnapshot a = new ReelSnapshot("reel_a", null, "A", false, "A cap");
                ReelSnapshot b = new ReelSnapshot("reel_b", null, "B", false, "B cap");
                ctrl.onTreeObserved(a);
                fs.advanceBy(400);
                ctrl.onTreeObserved(b);
                fs.advanceBy(400);

                Stage2Verdict staleVerdict = new Stage2Verdict(
                        3, "Old", "Old tie in 2025.", Collections.<Receipt>emptyList(),
                        "in_post_ad", true, true, Collections.<String>emptyList());
                ctrl.onStage2Result(a.reelKey, staleVerdict, false);
                assertEquals(Integer.valueOf(0), Integer.valueOf(l.verdicts.size()), "stale Stage2 ignored");

                ctrl.onStage2Result(b.reelKey, staleVerdict, false);
                assertEquals(Integer.valueOf(1), Integer.valueOf(l.verdicts.size()), "current reel verdict delivered");
            }
        });
    }

    private static void testDwellLeaveAndNullTreeClearState() {
        runTest("ReelDwellController onLeaveInstagram and null tree clear state", new Runnable() {
            @Override
            public void run() {
                FakeScheduler fs = new FakeScheduler();
                RecordingListener l = new RecordingListener();
                ReelDwellController ctrl = new ReelDwellController(fs, fs, l, stubModel());

                ctrl.onTreeObserved(new ReelSnapshot("creator", null, "Creator", false, "Hi"));
                fs.advanceBy(400);
                ctrl.onCaptionText("some caption chunk");
                int beforeLeave = l.clearedCount;
                ctrl.onLeaveInstagram();
                assertEquals(Integer.valueOf(beforeLeave + 1), Integer.valueOf(l.clearedCount), "leave cleared");
                assertEquals(Integer.valueOf(0), Integer.valueOf(fs.pendingActiveCount()), "timers cancelled on leave");
                assertTrue(ctrl.getDebugSummary().contains("state=idle"), "idle after leave");

                ctrl.onTreeObserved(new ReelSnapshot("creator2", null, "Creator 2", false, "Hi 2"));
                fs.advanceBy(400);
                int beforeNull = l.clearedCount;
                ctrl.onTreeObserved(null);
                assertEquals(Integer.valueOf(beforeNull + 1), Integer.valueOf(l.clearedCount), "null tree cleared");
                assertEquals(Integer.valueOf(0), Integer.valueOf(fs.pendingActiveCount()), "timers cancelled on null tree");
            }
        });
    }

    private static void testDwellManualTapNoCcAndDebugSummaryPrivacy() {
        runTest("ReelDwellController manual tap on no-CC Reel and debug summary privacy", new Runnable() {
            @Override
            public void run() {
                FakeScheduler fs = new FakeScheduler();
                RecordingListener l = new RecordingListener();
                ReelDwellController ctrl = new ReelDwellController(fs, fs, l, stubModel());

                String secretCc = "SECRET_PRIVATE_CC_TEXT_12345";
                ReelSnapshot bakery = new ReelSnapshot("small_bakery_mom", null, "Maya Patel", false, "Sourdough!");
                ctrl.onTreeObserved(bakery);
                fs.advanceBy(400);
                ctrl.onCaptionText(secretCc);

                String summary = ctrl.getDebugSummary();
                assertTrue(summary.contains("@small_bakery_mom"), "summary contains handle");
                assertTrue(summary.contains("chunks=1"), "summary contains chunk count");
                assertFalse(summary.contains(secretCc), "summary NEVER contains raw CC");

                ctrl.onManualTap();
                assertEquals(Collections.singletonList(bakery.reelKey), l.manualLoadingKeys, "loading fired");
                assertEquals(Integer.valueOf(1), Integer.valueOf(l.stage2Requests.size()), "immediate Stage 2 on manual tap");
                assertTrue(l.stage2ManualFlags.get(0).booleanValue(), "manualTap flag true");
            }
        });
    }

    private static void testModelStage1Classifier() {
        runTest("ModelStage1Classifier follows the model, fails closed, and strips copied wording", () -> {
            final String[] answer = new String[]{""};
            final int[] calls = new int[]{0};
            final boolean[] ready = new boolean[]{true};
            ModelStage1Classifier c = new ModelStage1Classifier(new LocalModel() {
                @Override public String name() { return "fake"; }
                @Override public boolean isReady() { return ready[0]; }
                @Override public String generate(String system, String user, String pattern) {
                    calls[0]++;
                    if (!answer[0].isEmpty() && answer[0].startsWith("{\"should")) {
                        assertTrue(answer[0].matches(pattern), "test answer is one the model can give");
                    }
                    return answer[0];
                }
            });
            ReelSnapshot reel = new ReelSnapshot("@maker", null, "Maker", false, "Look at this");
            List<CCChunk> cc = Collections.singletonList(
                    new CCChunk(2.0, "this lamp repairs your cells in under ten minutes a day"));

            answer[0] = "{\"should_investigate\":true,\"domain\":\"health_pharma\","
                    + "\"claim_query\":\"light therapy benefits\",\"transcript_summary\":\"\","
                    + "\"mentioned_entities\":[\"Lumina\"]}";
            Stage1TriageOutput out = c.classify(reel, cc, false, 5.0);
            assertTrue(out.shouldInvestigate, "model claim wins");
            assertEquals("health_pharma", out.domain, "domain");
            assertEquals("light therapy benefits", out.claimQuery, "query");
            assertNull(out.transcriptSummary, "blank summary becomes null");
            assertEquals(Collections.singletonList("Lumina"), out.mentionedEntities, "entities");
            assertEquals("maker", out.handle, "normalized handle");

            // Legacy JSON without transcript_summary still parses cleanly.
            assertNull(ContractJson.parseStage1(
                    "{\"should_investigate\":true,\"trigger_reason\":\"claim_detected\",\"trigger_time_sec\":1.0,"
                    + "\"handle\":\"maker\",\"display_name\":\"Maker\",\"is_ad\":false,\"in_post_brand\":null,"
                    + "\"domain\":\"health_pharma\",\"claim_query\":\"light therapy\",\"mentioned_entities\":[],\"latency_ms\":1.0}"
            ).transcriptSummary, "legacy JSON parses with null summary");

            // Copied transcript wording never leaves the phone.
            answer[0] = "{\"should_investigate\":true,\"domain\":\"health_pharma\","
                    + "\"claim_query\":\"Lamp repairs your cells in under ten minutes\",\"transcript_summary\":\"\","
                    + "\"mentioned_entities\":[\"your cells in under ten minutes\",\"Lumina\"]}";
            out = c.classify(reel, cc, false, 5.0);
            assertTrue(out.shouldInvestigate, "still a claim");
            assertFalse(out.claimQuery.contains("repairs your cells"), "query rebuilt: " + out.claimQuery);
            assertEquals(Collections.singletonList("Lumina"), out.mentionedEntities, "long phrase dropped");

            // "No" and unreadable answers are silent, unless the user tapped.
            for (String quiet : new String[]{"{\"should_investigate\":false}", "not json", ""}) {
                answer[0] = quiet;
                Stage1TriageOutput silent = c.classify(reel, cc, false, 5.0);
                assertFalse(silent.shouldInvestigate, "silent for: " + quiet);
                assertEquals(quiet.startsWith("{") ? "silent_banter" : "silent_bad_answer",
                        silent.triggerReason, "reason for: " + quiet);
                assertEquals("manual_tap", c.classify(reel, cc, true, 5.0).triggerReason, "tap still works");
            }

            // Ads and empty Reels never reach the model. A sponsored post does.
            calls[0] = 0;
            c.classify(new ReelSnapshot("a", null, "A", true, "Buy now"), cc, false, 5.0);
            c.classify(new ReelSnapshot("a", null, "A", false, "#fyp"), null, false, 5.0);
            assertEquals(Integer.valueOf(0), Integer.valueOf(calls[0]), "no model calls");
            c.classify(new ReelSnapshot("a", null, "A", false, "#ad so good"), cc, false, 5.0);
            assertEquals(Integer.valueOf(1), Integer.valueOf(calls[0]), "a sponsored post is checked");
            calls[0] = 0;

            // No model loaded: silent, even for wording the old keyword rules matched. Taps still work.
            ready[0] = false;
            assertEquals("no_model", c.backendName(), "backend name");
            List<CCChunk> political = Collections.singletonList(
                    new CCChunk(2.0, "Congress passed a tax bill and Trump signed the tariffs"));
            assertEquals("silent_no_model", c.classify(reel, political, false, 5.0).triggerReason, "silent");
            assertEquals("manual_tap", c.classify(reel, political, true, 5.0).triggerReason, "tap works");
            assertEquals(Integer.valueOf(0), Integer.valueOf(calls[0]), "model not called when unloaded");

            // Dual summary (PRA-68): parsed, capped at 60 words, dropped if copying 5+ transcript words,
            // serialized only when present, and entity prompt forbids generic titles like physician.
            ready[0] = true;
            String[] capturedPrompt = new String[]{""};
            ModelStage1Classifier promptSpy = new ModelStage1Classifier(new LocalModel() {
                @Override public String name() { return "spy"; }
                @Override public boolean isReady() { return true; }
                @Override public String generate(String system, String user, String pattern) {
                    capturedPrompt[0] = system;
                    assertFalse(pattern.contains(": "), "no spaces after colons for LiteRT-LM");
                    assertFalse(pattern.contains(", "), "no spaces after commas for LiteRT-LM");
                    return answer[0];
                }
            });
            answer[0] = "{\"should_investigate\":true,\"domain\":\"health_pharma\","
                    + "\"claim_query\":\"light therapy benefits\","
                    + "\"transcript_summary\":\"Speaker promotes a daily home lamp for cellular wellness.\","
                    + "\"mentioned_entities\":[\"Lumina\"]}";
            Stage1TriageOutput withSum = promptSpy.classify(reel, cc, false, 5.0);
            assertEquals("Speaker promotes a daily home lamp for cellular wellness.", withSum.transcriptSummary, "summary preserved");
            assertTrue(capturedPrompt[0].toLowerCase().contains("physician"), "prompt warns against generic titles like physician");
            // PRA-78: a false fact told as a joke or in passing must reach the lookup too.
            assertTrue(capturedPrompt[0].contains("takes a stance"), "prompt still asks for claims and stances");
            assertTrue(capturedPrompt[0].contains("would mislead viewers if it were untrue"), "prompt asks for checkable facts");
            String jsonWithSum = ContractJson.serializeStage1(withSum);
            Map<String, Object> mapWithSum = MiniJson.parseObject(jsonWithSum);
            assertEquals(Integer.valueOf(12), Integer.valueOf(mapWithSum.size()), "12 keys when summary present");
            assertEquals("Speaker promotes a daily home lamp for cellular wellness.",
                    ContractJson.parseStage1(jsonWithSum).transcriptSummary, "round-trip summary");

            // Verbatim 5-word copy in summary is dropped while preserving the claim.
            answer[0] = "{\"should_investigate\":true,\"domain\":\"health_pharma\","
                    + "\"claim_query\":\"light therapy benefits\","
                    + "\"transcript_summary\":\"Claims this lamp repairs your cells in under ten minutes daily.\","
                    + "\"mentioned_entities\":[\"Lumina\"]}";
            Stage1TriageOutput copiedSum = promptSpy.classify(reel, cc, false, 5.0);
            assertTrue(copiedSum.shouldInvestigate, "claim kept when summary filtered");
            assertNull(copiedSum.transcriptSummary, "copied summary dropped");
            assertEquals(Integer.valueOf(11), Integer.valueOf(MiniJson.parseObject(ContractJson.serializeStage1(copiedSum)).size()),
                    "11 keys when summary null");

            // Summary is capped at 60 words.
            StringBuilder eighty = new StringBuilder();
            for (int w = 1; w <= 80; w++) {
                eighty.append(w > 1 ? " " : "").append("word").append(w);
            }
            answer[0] = "{\"should_investigate\":true,\"domain\":\"health_pharma\","
                    + "\"claim_query\":\"light therapy benefits\","
                    + "\"transcript_summary\":\"" + eighty + "\","
                    + "\"mentioned_entities\":[\"Lumina\"]}";
            Stage1TriageOutput cappedSum = promptSpy.classify(reel, cc, false, 5.0);
            assertEquals(Integer.valueOf(60), Integer.valueOf(cappedSum.transcriptSummary.split("\\s+").length), "capped at 60 words");
        });
    }

    private static void testNativeTextDropsEmoji() {
        runTest("NativeText drops emoji and keeps styled names readable", () -> {
            assertEquals("hair  day", NativeText.clean("hair \uD83D\uDE02 day"), "emoji");
            assertEquals("Dr Bo", NativeText.clean("Dr \uD835\uDC01\uD835\uDC28"), "bold letters");
            assertEquals("cut", NativeText.clean("cut\uD83D"), "half an emoji");
            assertEquals("caf\u00e9 \u00f1", NativeText.clean("caf\u00e9 \u00f1"), "accents kept");
        });
    }

    private static void testDwellBackgroundStage1() {
        runTest("ReelDwellController runs Stage 1 on a worker, bounded, stale-safe, crash-safe", new Runnable() {
            @Override
            public void run() {
                final int[] calls = new int[]{0};
                final boolean[] crash = new boolean[]{false};
                Stage1Classifier model = new Stage1Classifier() {
                    @Override public String backendName() { return "fake_slm"; }
                    @Override public boolean isAvailable() { return true; }
                    @Override public Stage1TriageOutput classify(
                            ReelSnapshot s, List<CCChunk> cc, boolean manualTap, double windowSec) {
                        calls[0]++;
                        if (crash[0]) {
                            throw new IllegalStateException("model failed");
                        }
                        boolean claim = "claims".equals(s.handle);
                        return new Stage1TriageOutput(
                                claim, claim ? "claim_detected" : "silent_banter", 1.0,
                                s.handle, s.displayName, false, null, "politics_policy", "zoning policy",
                                Collections.<String>emptyList(), 900.0);
                    }
                };
                final List<Runnable> worker = new ArrayList<Runnable>();
                java.util.concurrent.Executor queue = new java.util.concurrent.Executor() {
                    @Override public void execute(Runnable r) { worker.add(r); }
                };
                FakeScheduler fs = new FakeScheduler();
                RecordingListener l = new RecordingListener();
                ReelDwellController ctrl = new ReelDwellController(fs, fs, l, model, queue);
                ReelSnapshot claims = new ReelSnapshot("claims", null, "Claims", false, "Duplex ban");
                ReelSnapshot banter = new ReelSnapshot("banter", null, "Banter", false, "Hello there");

                // Work is queued rather than run inline, and only once while in flight.
                ctrl.onTreeObserved(claims);
                fs.advanceBy(400);
                fs.advanceBy(3200);
                ctrl.onCaptionText("the city tabled the duplex plan");
                ctrl.onCaptionText("and rents keep climbing");
                fs.advanceBy(1500);
                assertEquals(Integer.valueOf(0), Integer.valueOf(calls[0]), "not run on caller thread");
                assertEquals(Integer.valueOf(1), Integer.valueOf(worker.size()), "one job in flight");

                // Swiping away before the job starts skips the inference.
                ctrl.onTreeObserved(banter);
                worker.remove(0).run();
                assertEquals(Integer.valueOf(0), Integer.valueOf(calls[0]), "stale job skipped");

                // Swiping away after inference but before delivery drops the result.
                ctrl.onTreeObserved(claims);
                fs.advanceBy(3600);
                ctrl.onCaptionText("the city tabled the duplex plan");
                worker.remove(0).run();
                ctrl.onTreeObserved(banter);
                fs.advanceBy(400);
                assertEquals(Integer.valueOf(0), Integer.valueOf(l.stage2Requests.size()), "stale result dropped");

                // Many captions on one Reel cost at most four inferences (3s, 4.5s, 9s, 15s).
                calls[0] = 0;
                for (int i = 0; i < 40; i++) {
                    fs.advanceBy(500);
                    ctrl.onCaptionText("line number " + i);
                    while (!worker.isEmpty()) {
                        worker.remove(0).run();
                    }
                }
                assertTrue(calls[0] >= 2 && calls[0] <= 4, "bounded inferences, got " + calls[0]);

                // A positive result reaches Stage 2.
                ctrl.onTreeObserved(claims);
                fs.advanceBy(3600);
                ctrl.onCaptionText("the city tabled the duplex plan");
                worker.remove(0).run();
                fs.advanceBy(0);
                assertEquals(Integer.valueOf(1), Integer.valueOf(l.stage2Requests.size()), "claim sent to Stage 2");

                // A crashing model falls back instead of killing the overlay; manual tap still works.
                crash[0] = true;
                ctrl.onTreeObserved(banter);
                fs.advanceBy(400);
                ctrl.onManualTap();
                worker.remove(0).run();
                fs.advanceBy(0);
                assertEquals(Integer.valueOf(2), Integer.valueOf(l.stage2Requests.size()), "manual tap survives crash");
                assertEquals("manual_tap", l.stage2Requests.get(1).triggerReason, "fallback reason");
            }
        });
    }

    private static void testDwellCustomStage1Classifier() {
        runTest("ReelDwellController invokes plugged-in Stage1Classifier at 4.5s gate", new Runnable() {
            @Override
            public void run() {
                final int[] calls = new int[]{0};
                Stage1Classifier custom = new Stage1Classifier() {
                    @Override
                    public String backendName() {
                        return "fake_slm";
                    }

                    @Override
                    public boolean isAvailable() {
                        return true;
                    }

                    @Override
                    public Stage1TriageOutput classify(
                            ReelSnapshot snapshot,
                            List<CCChunk> ccChunks,
                            boolean manualTap,
                            double ccWindowSec) {
                        calls[0]++;
                        boolean hasChunks = ccChunks != null && !ccChunks.isEmpty();
                        if (hasChunks) {
                            return new Stage1TriageOutput(
                                    true, "claim_detected", ccChunks.get(0).tSec,
                                    snapshot.handle, snapshot.displayName, false,
                                    null, "politics_policy", "zoning ordinance housing policy",
                                    Collections.<String>emptyList(), 42.0);
                        }
                        return new Stage1TriageOutput(
                                false, "silent_no_cc", 0.0,
                                snapshot.handle, snapshot.displayName, false,
                                null, "none", "", Collections.<String>emptyList(), 1.0);
                    }
                };

                FakeScheduler fs = new FakeScheduler();
                RecordingListener l = new RecordingListener();
                ReelDwellController ctrl = new ReelDwellController(fs, fs, l, custom);

                ReelSnapshot zoning = new ReelSnapshot("urbanism_daily", null, "Urbanism Daily", false, "Duplex ban");
                ctrl.onTreeObserved(zoning);
                fs.advanceBy(400); // settle -> deterministic Stage 0 only
                assertEquals(Integer.valueOf(0), Integer.valueOf(l.stage2Requests.size()), "no Stage 2 at settle");

                fs.advanceBy(1000);
                ctrl.onCaptionText("City council tabled the upzoning ordinance again");
                assertEquals(Integer.valueOf(0), Integer.valueOf(l.stage2Requests.size()), "held before 3s");

                fs.advanceBy(3500); // t=4500ms -> primary gate invokes custom classifier with CC chunk
                assertEquals(Integer.valueOf(1), Integer.valueOf(calls[0]), "Stage 0 is deterministic; classifier runs only at the gate");
                assertEquals(Integer.valueOf(1), Integer.valueOf(l.stage2Requests.size()), "Stage 2 fired from custom classifier");
                assertEquals("zoning ordinance housing policy", l.stage2Requests.get(0).claimQuery, "custom query forwarded");
                assertEquals("politics_policy", l.stage2Requests.get(0).domain, "custom domain forwarded");
            }
        });
    }

    // -------------------------------------------------------------------------
    // Optional Wave 2 live HTTP wire smoke test (--wire-test <baseUrl>)
    // -------------------------------------------------------------------------

    private static void runWireSmokeTest(String rawBaseUrl) throws Exception {
        final String baseUrl = rawBaseUrl.endsWith("/")
                ? rawBaseUrl.substring(0, rawBaseUrl.length() - 1)
                : rawBaseUrl;
        runTest("wire GET /health", new Runnable() {
            @Override
            public void run() {
                String body = httpRequest("GET", baseUrl + "/health", null);
                Map<String, Object> obj = MiniJson.parseObject(body);
                assertEquals(Boolean.TRUE, obj.get("ok"), "/health ok=true");
            }
        });
        runTest("wire POST /v1/investigate (labelled ad @drinkag1 stays silent)", new Runnable() {
            @Override
            public void run() {
                Stage1TriageOutput t = stubModel().classify(
                        new ReelSnapshot("drinkag1", null, "AG1", true, "Greens"),
                        Collections.<CCChunk>emptyList(), false, 5.0);
                String body = httpRequest("POST", baseUrl + "/v1/investigate", ContractJson.serializeStage1(t));
                Stage2Verdict v = ContractJson.parseStage2Verdict(body);
                assertEquals(Integer.valueOf(0), Integer.valueOf(v.level), "L0 returned");
            }
        });
        runTest("wire POST /v1/investigate (@officialbenshapiro -> L3)", new Runnable() {
            @Override
            public void run() {
                Stage1TriageOutput t = stubModel().classify(
                        new ReelSnapshot("officialbenshapiro", null, "Ben Shapiro", false, "Senate tax bill misses the point"),
                        Collections.singletonList(new CCChunk(1.2, "Congress needs to fix the Senate tax bill right now.")),
                        false, 5.0);
                String body = httpRequest("POST", baseUrl + "/v1/investigate", ContractJson.serializeStage1(t));
                Stage2Verdict v = ContractJson.parseStage2Verdict(body);
                assertEquals(Integer.valueOf(3), Integer.valueOf(v.level), "L3 returned");
                assertNotNull(v.badge, "badge present");
                assertTrue(!v.receipts.isEmpty(), "receipts present");
            }
        });
        runTest("wire POST /v1/investigate (@phrma -> L2)", new Runnable() {
            @Override
            public void run() {
                Stage1TriageOutput t = stubModel().classify(
                        new ReelSnapshot("phrma", null, "PhRMA", false, "Medicare drug prices"),
                        Collections.singletonList(new CCChunk(1.0, "Congress legislation slows clinical trials and prescription cures.")),
                        false, 5.0);
                String body = httpRequest("POST", baseUrl + "/v1/investigate", ContractJson.serializeStage1(t));
                Stage2Verdict v = ContractJson.parseStage2Verdict(body);
                assertEquals(Integer.valueOf(2), Integer.valueOf(v.level), "L2 returned");
                assertNotNull(v.badge, "badge present");
                assertTrue(!v.receipts.isEmpty(), "receipts present");
            }
        });
        runTest("wire POST /v1/investigate (@rudolph2mason -> L1)", new Runnable() {
            @Override
            public void run() {
                Stage1TriageOutput t = stubModel().classify(
                        new ReelSnapshot("rudolph2mason", null, "Mason Rudolph", false, "Talking American manufacturing"),
                        Collections.singletonList(new CCChunk(1.0, "Tariffs and trade policy matter for Pennsylvania steel workers.")),
                        false, 5.0);
                String body = httpRequest("POST", baseUrl + "/v1/investigate", ContractJson.serializeStage1(t));
                Stage2Verdict v = ContractJson.parseStage2Verdict(body);
                assertEquals(Integer.valueOf(1), Integer.valueOf(v.level), "L1 returned");
                assertNotNull(v.badge, "badge present");
                assertTrue(!v.receipts.isEmpty(), "receipts present");
            }
        });
        runTest("wire POST /v1/investigate (manual tap empty @small_bakery_mom -> L0)", new Runnable() {
            @Override
            public void run() {
                Stage1TriageOutput t = stubModel().classify(
                        new ReelSnapshot("small_bakery_mom", null, "Maya Patel", false, "Sourdough!"),
                        Collections.<CCChunk>emptyList(), true, 5.0);
                String body = httpRequest("POST", baseUrl + "/v1/investigate", ContractJson.serializeStage1(t));
                Stage2Verdict v = ContractJson.parseStage2Verdict(body);
                assertEquals(Integer.valueOf(0), Integer.valueOf(v.level), "L0 returned");
                assertEquals(Stage0Rules.MANUAL_TAP_EMPTY_TAKEAWAY, v.takeaway, "exact disclaimer");
            }
        });
    }

    private static String httpRequest(String method, String urlStr, String jsonBody) {
        HttpURLConnection conn = null;
        try {
            URL url = URI.create(urlStr).toURL();
            conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod(method);
            conn.setConnectTimeout(3000);
            conn.setReadTimeout(10000);
            conn.setRequestProperty("Accept", "application/json");
            if (jsonBody != null) {
                byte[] bytes = jsonBody.getBytes(StandardCharsets.UTF_8);
                conn.setDoOutput(true);
                conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                conn.setFixedLengthStreamingMode(bytes.length);
                OutputStream os = conn.getOutputStream();
                try {
                    os.write(bytes);
                } finally {
                    os.close();
                }
            }
            int code = conn.getResponseCode();
            InputStream is = (code >= 200 && code < 400) ? conn.getInputStream() : conn.getErrorStream();
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            if (is != null) {
                try {
                    byte[] buf = new byte[4096];
                    int n;
                    while ((n = is.read(buf)) >= 0) {
                        out.write(buf, 0, n);
                    }
                } finally {
                    is.close();
                }
            }
            String text = new String(out.toByteArray(), StandardCharsets.UTF_8);
            if (code < 200 || code >= 300) {
                throw new RuntimeException("HTTP " + code + " from " + urlStr + ": " + text);
            }
            return text;
        } catch (RuntimeException e) {
            throw e;
        } catch (Exception e) {
            throw new RuntimeException("Request failed: " + urlStr, e);
        } finally {
            if (conn != null) {
                conn.disconnect();
            }
        }
    }
}

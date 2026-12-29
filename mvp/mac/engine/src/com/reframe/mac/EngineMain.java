package com.reframe.mac;

import com.reframe.app.PipelineClient;
import com.reframe.app.core.CCChunk;
import com.reframe.app.core.ClaimModel;
import com.reframe.app.core.ContractJson;
import com.reframe.app.core.MiniJson;
import com.reframe.app.core.ModelStage1Classifier;
import com.reframe.app.core.ReelDwellController;
import com.reframe.app.core.ReelSnapshot;
import com.reframe.app.core.Stage0Rules;
import com.reframe.app.core.Stage1Classifier;
import com.reframe.app.core.Stage1TriageOutput;
import com.reframe.app.core.Stage2Verdict;

import java.io.BufferedReader;
import java.io.FileDescriptor;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

/**
 * The Android app's engine, run by the Mac app as a separate process.
 *
 * It takes the place of ReframeAccessibilityService: same dwell timer, same rules,
 * same server client. The claim check runs on our server instead of on this computer. The Mac app writes one JSON message per line to standard input (what is on
 * screen, what was said) and reads one per line from standard output (what to show).
 *
 * Only the requests to our server hold what was said in a Reel. No message or log line does.
 */
public final class EngineMain {
    private final PrintStream out;
    /** The one thread that touches the controller, like Android's main thread. */
    private final ScheduledExecutorService main = Executors.newSingleThreadScheduledExecutor();
    /** Runs the claim checks, one at a time. */
    private final ExecutorService modelWorker = Executors.newSingleThreadExecutor();
    private final PipelineClient client = new PipelineClient();
    private final ServerModel model = new ServerModel();
    private final String serverUrl;
    private final ReelDwellController controller;
    private ReelDwellController.Cancellable lookup;
    /** The transcript of this Reel is still on its way. A lookup waits for all of it, however long it is. */
    private boolean hearing;
    private long lastWordNanos;
    private Runnable waitingLookup;

    /** How long to go without a new word before a lookup stops waiting. A Reel without readable audio never ends. */
    private static final long QUIET_LIMIT_MS = 8_000L;

    private EngineMain(PrintStream out, String serverUrl) {
        this.out = out;
        this.serverUrl = serverUrl;
        this.controller = new ReelDwellController(
                () -> System.nanoTime() / 1_000_000L,
                (delayMs, task) -> {
                    Future<?> pending = main.schedule(guarded(task), delayMs, TimeUnit.MILLISECONDS);
                    return () -> pending.cancel(false);
                },
                new Screen(),
                new ReportingClassifier(new ModelStage1Classifier(model)),
                modelWorker);
    }

    public static void main(String[] args) throws IOException {
        PrintStream out = new PrintStream(new FileOutputStream(FileDescriptor.out), true, "UTF-8");
        System.setOut(System.err); // Anything a library prints must not mix with our messages.
        EngineMain engine = new EngineMain(out, args.length > 0 ? args[0] : null);
        engine.send(message("ready"));
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        for (String line = in.readLine(); line != null; line = in.readLine()) {
            final String request = line;
            engine.main.execute(guarded(() -> engine.handle(MiniJson.parseObject(request))));
        }
        // The Mac app has quit. Leave at once, even if a check is running.
        Runtime.getRuntime().halt(0);
    }

    private void handle(Map<String, Object> request) {
        switch (text(request, "type")) {
            case "reel":
                // Always a new video, even if the creator and caption are the same as the last one's.
                controller.onTreeObserved(null);
                hearing = Boolean.TRUE.equals(request.get("hearing"));
                lastWordNanos = System.nanoTime();
                controller.onTreeObserved(new ReelSnapshot(
                        text(request, "handle"), texts(request, "coHandles"), text(request, "displayName"),
                        Boolean.TRUE.equals(request.get("isAd")), text(request, "caption"),
                        text(request, "sponsorLabel")));
                break;
            case "no_reel":
                controller.onTreeObserved(null);
                break;
            case "speech":
                lastWordNanos = System.nanoTime();
                controller.onCaptionText(text(request, "text"));
                break;
            case "speech_end":
                hearing = false;
                startWaitingLookup();
                break;
            case "tap":
                controller.onManualTap();
                break;
            default:
                send(message("error", "reason", "unknown message"));
        }
    }

    /** Asks our server, and keeps its reason so the strip can show it. Used by one worker thread only. */
    private final class ServerModel implements ClaimModel {
        /** Why it said yes or no, in the server's fixed words, such as "a joke". */
        private String why = "";
        /** What went wrong, such as "QuotaError". */
        private String error = "";

        @Override
        public String name() {
            return "server";
        }

        @Override
        public boolean isReady() {
            return true;
        }

        @Override
        public String judge(String handle, String displayName, String caption, String speech) {
            try {
                String answer = client.checkClaim(serverUrl, handle, displayName, caption, speech);
                why = text(MiniJson.parseObject(answer), "why");
                return answer;
            } catch (IOException e) {
                error = String.valueOf(e.getMessage());
                throw new UncheckedIOException(e);
            }
        }
    }

    /** Turns the controller's decisions into messages for the Mac app, and runs lookups. */
    private final class Screen implements ReelDwellController.Listener {
        @Override
        public void onReelCleared() {
            cancelLookup();
            send(message("cleared"));
        }

        @Override
        public void onReelSettled(ReelSnapshot snapshot) {
            send(message("settled", "handle", snapshot.handle, "news", Stage0Rules.isApprovedNews(snapshot)));
        }

        @Override
        public void onManualTapLoading(String reelKey, ReelSnapshot snapshot) {
            send(message("loading", "handle", snapshot.handle));
        }

        @Override
        public void onVerdictReady(
                String reelKey, ReelSnapshot snapshot, Stage2Verdict verdict, boolean isManualTap) {
            Map<String, Object> message = message(
                    "verdict", "handle", snapshot.handle, "manual", isManualTap,
                    "failed", verdict.lookupFailed());
            if (!verdict.hasAnyFinding()) {
                // As on Android: with no finding, the app's own words, never the server's.
                verdict = new Stage2Verdict(0, null, verdict.emptyMessage(), verdict.receipts,
                        verdict.tieCategory, false, verdict.identityResolved, verdict.validationErrors);
            }
            // The dispute report already lists everything the panel shows.
            message.put("report", MiniJson.parseObject(
                    ContractJson.serializeDisputeReport(snapshot.handle, verdict)));
            send(message);
        }

        @Override
        public void onRequestStage2(String reelKey, Stage1TriageOutput triage, boolean isManualTap) {
            cancelLookup();
            // Shown to the user on their own screen, so they can see what leaves the computer.
            send(message("lookup", "manual", triage.triggerReason.equals("manual_tap"),
                    "claim", triage.claimQuery, "names", triage.mentionedEntities));
            waitingLookup = () -> lookUp(reelKey, triage, isManualTap);
            waitForTranscript();
        }

        /** By now the whole transcript is in, or as much of it as we could wait for. */
        private void lookUp(String reelKey, Stage1TriageOutput triage, boolean isManualTap) {
            long t0 = System.nanoTime();
            lookup = client.investigate(serverUrl, controller.withWords(triage), new PipelineClient.VerdictCallback() {
                @Override
                public void onSuccess(Stage2Verdict verdict) {
                    finish(verdict, verdict.lookupFailed()
                            ? message("lookup_failed", "reason", verdict.validationErrors.get(0), "ms", msSince(t0))
                            : message("lookup_done", "level", verdict.level,
                                    "claim", verdict.hasClaimContext(), "ms", msSince(t0)));
                }

                @Override
                public void onError(String error) {
                    finish(Stage2Verdict.failedLookup("no_answer"),
                            message("lookup_failed", "reason", error, "ms", msSince(t0)));
                }

                private void finish(Stage2Verdict verdict, Map<String, Object> report) {
                    main.execute(guarded(() -> {
                        send(report);
                        controller.onStage2Result(reelKey, verdict, isManualTap);
                    }));
                }
            });
        }
    }

    /** Reports why each check ended as it did. Only the reason and time, never what was said. */
    private final class ReportingClassifier implements Stage1Classifier {
        private final Stage1Classifier inner;

        ReportingClassifier(Stage1Classifier inner) {
            this.inner = inner;
        }

        @Override
        public String backendName() {
            return inner.backendName();
        }

        @Override
        public boolean isAvailable() {
            return inner.isAvailable();
        }

        @Override
        public Stage1TriageOutput classify(
                ReelSnapshot snapshot, List<CCChunk> ccChunks, boolean manualTap, double ccWindowSec) {
            long t0 = System.nanoTime();
            send(message("checking", "handle", snapshot.handle));
            String reason = "silent_model_error";
            model.why = "";
            model.error = "";
            try {
                Stage1TriageOutput result = inner.classify(snapshot, ccChunks, manualTap, ccWindowSec);
                reason = result.triggerReason;
                return result;
            } finally {
                send(message("checked", "handle", snapshot.handle, "reason", reason,
                        "why", model.why, "error", model.error, "ms", msSince(t0)));
            }
        }
    }

    private void waitForTranscript() {
        long left = lastWordNanos + TimeUnit.MILLISECONDS.toNanos(QUIET_LIMIT_MS) - System.nanoTime();
        if (!hearing || left <= 0) {
            startWaitingLookup();
            return;
        }
        Future<?> check = main.schedule(guarded(this::waitForTranscript), left, TimeUnit.NANOSECONDS);
        lookup = () -> check.cancel(false);
    }

    private void startWaitingLookup() {
        Runnable next = waitingLookup;
        if (next != null) {
            cancelLookup(); // The time limit, if there is one.
            next.run();
        }
    }

    private void cancelLookup() {
        waitingLookup = null;
        if (lookup != null) {
            lookup.cancel();
            lookup = null;
        }
    }

    private synchronized void send(Map<String, Object> message) {
        out.println(MiniJson.stringify(message));
    }

    private static Map<String, Object> message(String type, Object... fields) {
        Map<String, Object> message = new LinkedHashMap<>();
        message.put("type", type);
        for (int i = 0; i < fields.length; i += 2) {
            message.put((String) fields[i], fields[i + 1]);
        }
        return message;
    }

    /** One bad message must not stop the engine. Only the kind of error is printed. */
    private static Runnable guarded(Runnable task) {
        return () -> {
            try {
                task.run();
            } catch (RuntimeException e) {
                System.err.println("engine error: " + e.getClass().getSimpleName());
            }
        };
    }

    private static long msSince(long startNanos) {
        return (System.nanoTime() - startNanos) / 1_000_000L;
    }

    private static String text(Map<String, Object> request, String key) {
        Object value = request.get(key);
        return value instanceof String ? (String) value : "";
    }

    private static List<String> texts(Map<String, Object> request, String key) {
        List<String> out = new ArrayList<>();
        if (request.get(key) instanceof List) {
            for (Object item : (List<?>) request.get(key)) {
                out.add(String.valueOf(item));
            }
        }
        return out;
    }
}

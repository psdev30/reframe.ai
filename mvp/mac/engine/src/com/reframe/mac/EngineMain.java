package com.reframe.mac;

import com.reframe.app.LiteRtModel;
import com.reframe.app.PipelineClient;
import com.reframe.app.core.CCChunk;
import com.reframe.app.core.ContractJson;
import com.reframe.app.core.MiniJson;
import com.reframe.app.core.ModelStage1Classifier;
import com.reframe.app.core.ReelDwellController;
import com.reframe.app.core.ReelSnapshot;
import com.reframe.app.core.Stage1Classifier;
import com.reframe.app.core.Stage1TriageOutput;
import com.reframe.app.core.Stage2Verdict;

import java.io.BufferedReader;
import java.io.FileDescriptor;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.PrintStream;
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
 * It takes the place of ReframeAccessibilityService: same dwell timer, same rules, same model code,
 * same server client. The Mac app writes one JSON message per line to standard input (what is on
 * screen, what was said) and reads one per line from standard output (what to show).
 *
 * No message to the outside, and no log line, ever holds what was said in a Reel.
 */
public final class EngineMain {
    private final PrintStream out;
    /** The one thread that touches the controller, like Android's main thread. */
    private final ScheduledExecutorService main = Executors.newSingleThreadScheduledExecutor();
    /** Loads and runs the model, one job at a time. */
    private final ExecutorService modelWorker = Executors.newSingleThreadExecutor();
    private final LiteRtModel model = new LiteRtModel();
    private final PipelineClient client = new PipelineClient();
    private final String serverUrl;
    private final ReelDwellController controller;
    private ReelDwellController.Cancellable lookup;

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
        // The Mac app has quit. Leave at once, even if the model is busy.
        Runtime.getRuntime().halt(0);
    }

    private void handle(Map<String, Object> request) {
        switch (text(request, "type")) {
            case "reel":
                // Always a new video, even if the creator and caption are the same as the last one's.
                controller.onTreeObserved(null);
                controller.onTreeObserved(new ReelSnapshot(
                        text(request, "handle"), texts(request, "coHandles"), text(request, "displayName"),
                        Boolean.TRUE.equals(request.get("isAd")), text(request, "caption")));
                break;
            case "no_reel":
                controller.onTreeObserved(null);
                break;
            case "speech":
                controller.onCaptionText(text(request, "text"));
                break;
            case "tap":
                controller.onManualTap();
                break;
            case "load_model":
                modelWorker.execute(() -> loadModel(
                        text(request, "path"), text(request, "cacheDir"),
                        Boolean.TRUE.equals(request.get("useGpu"))));
                break;
            default:
                send(message("error", "reason", "unknown message"));
        }
    }

    /**
     * Asks one question after loading, because a graphics chip can load the model and then fail on
     * every question. If it fails, the processor is used instead.
     */
    private void loadModel(String path, String cacheDir, boolean useGpu) {
        long t0 = System.nanoTime();
        try {
            model.load(path, cacheDir, useGpu);
            model.generate("Answer yes or no.", "Is the sky blue?", "(yes|no)");
            send(message("model", "state", "ready", "chip", useGpu ? "gpu" : "cpu", "ms", msSince(t0)));
        } catch (RuntimeException | LinkageError e) {
            model.close();
            System.err.println("model failed on " + (useGpu ? "gpu: " : "cpu: ") + e.getClass().getSimpleName());
            if (useGpu) {
                loadModel(path, cacheDir, false);
            } else {
                send(message("model", "state", "failed"));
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
            send(message("settled", "handle", snapshot.handle));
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
            if (verdict.level <= 0) {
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
            long t0 = System.nanoTime();
            // Shown to the user on their own screen, so they can see what leaves the computer.
            send(message("lookup", "manual", triage.triggerReason.equals("manual_tap"),
                    "claim", triage.claimQuery, "names", triage.mentionedEntities));
            lookup = client.investigate(serverUrl, triage, new PipelineClient.VerdictCallback() {
                @Override
                public void onSuccess(Stage2Verdict verdict) {
                    finish(verdict, verdict.lookupFailed()
                            ? message("lookup_failed", "reason", verdict.validationErrors.get(0), "ms", msSince(t0))
                            : message("lookup_done", "level", verdict.level, "ms", msSince(t0)));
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

        @Override
        public void onRequestDevStage1(
                String reelKey, ReelSnapshot snapshot, List<CCChunk> ccChunks, boolean manualTap) {
            throw new IllegalStateException("The Mac app never sends captions to the server");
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
            try {
                Stage1TriageOutput result = inner.classify(snapshot, ccChunks, manualTap, ccWindowSec);
                reason = result.triggerReason;
                return result;
            } finally {
                send(message("checked", "handle", snapshot.handle, "reason", reason, "ms", msSince(t0)));
            }
        }
    }

    private void cancelLookup() {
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

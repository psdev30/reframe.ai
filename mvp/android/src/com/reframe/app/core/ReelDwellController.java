package com.reframe.app.core;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.Executor;

/**
 * Dwell-time state machine enforcing docs/reel-dwell-time-research.md timing budgets.
 * Pure Java with injectable Clock and Scheduler for deterministic JVM testing.
 */
public final class ReelDwellController {
    public static final long SETTLE_DEBOUNCE_MS = 400L;
    public static final long HOLD_STAGE2_MS = 3000L;
    public static final long PRIMARY_GATE_MS = 4500L;
    /** Then every RECHECK_EVERY_MS until a claim is found or they swipe, if something new was said. */
    public static final long FIRST_RECHECK_MS = 9000L;
    public static final long RECHECK_EVERY_MS = 6000L;

    private static final int MAX_BUFFER_CHUNKS = 500;
    private static final double EVERYTHING_SO_FAR = Double.MAX_VALUE;

    public interface Clock {
        long uptimeMillis();
    }

    public interface Cancellable {
        void cancel();
    }

    public interface Scheduler {
        Cancellable postDelayed(long delayMs, Runnable task);
    }

    public interface Listener {
        void onReelCleared();

        void onReelSettled(ReelSnapshot snapshot);

        void onManualTapLoading(String reelKey, ReelSnapshot snapshot);

        void onVerdictReady(
                String reelKey,
                ReelSnapshot snapshot,
                Stage2Verdict verdict,
                boolean isManualTap);

        void onRequestStage2(
                String reelKey,
                Stage1TriageOutput triage,
                boolean isManualTap);
    }

    private final Clock clock;
    private final Scheduler scheduler;
    private final Listener listener;
    private final Stage1Classifier stage1Classifier;
    /** Runs the classifier off the calling thread; null runs it inline (instant classifiers only). */
    private final Executor stage1Worker;

    /** Bumped whenever in-flight Stage 1 work becomes stale, so its result is dropped. */
    private volatile int stage1Generation = 0;
    private boolean stage1InFlight = false;
    private ReelSnapshot pendingSnapshot = null;
    private ReelSnapshot activeSnapshot = null;
    private long settledAtMs = 0L;
    private boolean investigated = false;
    private int lastCheckedLineCount = 0;
    /** Every different line heard. A Reel that loops repeats its lines, and those need no new check. */
    private final Set<String> lines = new HashSet<String>();
    private final List<CCChunk> ccChunks = new ArrayList<CCChunk>();

    private Cancellable settleTimer = null;
    private Cancellable primaryGateTimer = null;
    private Cancellable recheckTimer = null;

    public ReelDwellController(
            Clock clock,
            Scheduler scheduler,
            Listener listener,
            Stage1Classifier stage1Classifier) {
        this(clock, scheduler, listener, stage1Classifier, null);
    }

    /**
     * @param stage1Worker single-threaded executor for model-backed classifiers. Results come back
     *     through {@code scheduler}, which must therefore accept posts from the worker thread.
     */
    public ReelDwellController(
            Clock clock,
            Scheduler scheduler,
            Listener listener,
            Stage1Classifier stage1Classifier,
            Executor stage1Worker) {
        if (clock == null || scheduler == null || listener == null || stage1Classifier == null) {
            throw new IllegalArgumentException(
                    "Clock, Scheduler, Listener, and Stage1Classifier must be non-null");
        }
        this.clock = clock;
        this.scheduler = scheduler;
        this.listener = listener;
        this.stage1Classifier = stage1Classifier;
        this.stage1Worker = stage1Worker;
    }

    public void onTreeObserved(ReelSnapshot snapshot) {
        if (snapshot == null) {
            if (activeSnapshot != null || pendingSnapshot != null) {
                clearState(true);
            }
            return;
        }
        if (pendingSnapshot != null && pendingSnapshot.reelKey.equals(snapshot.reelKey)) {
            return;
        }
        if (activeSnapshot != null && activeSnapshot.reelKey.equals(snapshot.reelKey)) {
            return;
        }

        clearState(false);
        listener.onReelCleared();

        pendingSnapshot = snapshot;
        final ReelSnapshot target = snapshot;
        settleTimer = scheduler.postDelayed(SETTLE_DEBOUNCE_MS, new Runnable() {
            @Override
            public void run() {
                if (pendingSnapshot != target) {
                    return;
                }
                settleTimer = null;
                handleReelSettled(target);
            }
        });
    }

    public void onCaptionText(String captionText) {
        if (activeSnapshot == null || captionText == null) {
            return;
        }
        String trimmed = captionText.trim();
        if (trimmed.isEmpty()) {
            return;
        }
        if (!ccChunks.isEmpty() && ccChunks.get(ccChunks.size() - 1).text.equals(trimmed)) {
            return;
        }
        if (ccChunks.size() >= MAX_BUFFER_CHUNKS) {
            return;
        }

        long elapsedMs = Math.max(0L, clock.uptimeMillis() - settledAtMs);
        double tSec = elapsedMs / 1000.0;
        CCChunk chunk = new CCChunk(tSec, trimmed);
        ccChunks.add(chunk);
        lines.add(trimmed);

        if (investigated) {
            return;
        }

        if (elapsedMs < HOLD_STAGE2_MS) {
            return;
        }

        // Model-backed classifiers are costly: check once here, then at the timed gates.
        if (stage1Worker != null) {
            if (lastCheckedLineCount == 0) {
                evaluateGate(Math.max(10.0, tSec + 1.0), false);
            }
        } else if (lines.size() > lastCheckedLineCount) {
            evaluateGate(Math.max(10.0, tSec + 1.0), false);
        }
    }

    public void onManualTap() {
        if (activeSnapshot == null) {
            return;
        }
        cancelGateTimers();
        invalidateStage1();
        investigated = true;

        final ReelSnapshot snap = activeSnapshot;
        listener.onManualTapLoading(snap.reelKey, snap);

        List<CCChunk> snapshotChunks = snapshotCcChunks();
        runStage1(snap, snapshotChunks, true, EVERYTHING_SO_FAR);
    }

    public void onStage2Result(String reelKey, Stage2Verdict verdict, boolean isManualTap) {
        if (activeSnapshot == null || reelKey == null || !activeSnapshot.reelKey.equals(reelKey)) {
            return;
        }
        Stage2Verdict safe = verdict != null ? verdict : Stage2Verdict.emptyLevel0(isManualTap);
        listener.onVerdictReady(reelKey, activeSnapshot, safe, isManualTap);
    }

    /** Adds the caption and everything heard so far. For the lookup request only. */
    public Stage1TriageOutput withWords(Stage1TriageOutput triage) {
        return activeSnapshot == null ? triage
                : triage.withWords(
                        activeSnapshot.captionLine1, Stage0Rules.joinText(ccChunks),
                        activeSnapshot.visitId, activeSnapshot.secondsIn());
    }

    public void onLeaveInstagram() {
        clearState(true);
    }

    /**
     * Safe debug summary for adb log dumps. NEVER contains raw CC text.
     */
    public String getDebugSummary() {
        if (activeSnapshot != null) {
            long dwellMs = Math.max(0L, clock.uptimeMillis() - settledAtMs);
            return "state=settled handle=@" + activeSnapshot.handle
                    + " dwellMs=" + dwellMs
                    + " chunks=" + ccChunks.size()
                    + " investigated=" + investigated;
        }
        if (pendingSnapshot != null) {
            return "state=pending handle=@" + pendingSnapshot.handle
                    + " dwellMs=0 chunks=0 investigated=false";
        }
        return "state=idle handle= dwellMs=0 chunks=0 investigated=false";
    }

    private void handleReelSettled(ReelSnapshot snapshot) {
        pendingSnapshot = null;
        activeSnapshot = snapshot;
        settledAtMs = clock.uptimeMillis();
        investigated = false;
        lastCheckedLineCount = 0;
        ccChunks.clear();
        lines.clear();

        listener.onReelSettled(snapshot);

        // Ads and approved news stay silent, with no lookup.
        Stage1TriageOutput stage0 = Stage0Rules.check(snapshot, false);
        if (stage0 != null) {
            investigated = true;
            return;
        }

        final String expectedKey = snapshot.reelKey;
        primaryGateTimer = scheduler.postDelayed(PRIMARY_GATE_MS, new Runnable() {
            @Override
            public void run() {
                if (activeSnapshot == null || !activeSnapshot.reelKey.equals(expectedKey)) {
                    return;
                }
                primaryGateTimer = null;
                double elapsedSec = Math.max(0L, clock.uptimeMillis() - settledAtMs) / 1000.0;
                double windowSec = Math.max(5.0, elapsedSec + 0.5);
                boolean skipUnchanged = stage1Worker != null && lastCheckedLineCount > 0;
                evaluateGate(windowSec, skipUnchanged);
            }
        });

        scheduleRecheck(expectedKey, FIRST_RECHECK_MS);
    }

    private void scheduleRecheck(final String expectedKey, long delayMs) {
        recheckTimer = scheduler.postDelayed(delayMs, new Runnable() {
            @Override
            public void run() {
                if (activeSnapshot == null || !activeSnapshot.reelKey.equals(expectedKey)) {
                    return;
                }
                scheduleRecheck(expectedKey, RECHECK_EVERY_MS); // First, so that finding a claim cancels it.
                evaluateGate(EVERYTHING_SO_FAR, true);
            }
        });
    }

    private void evaluateGate(double ccWindowSec, boolean requireNewChunks) {
        if (activeSnapshot == null || investigated || stage1InFlight) {
            return;
        }
        if (requireNewChunks && lines.size() <= lastCheckedLineCount) {
            return;
        }
        lastCheckedLineCount = lines.size();
        List<CCChunk> snapshotChunks = snapshotCcChunks();
        runStage1(activeSnapshot, snapshotChunks, false, ccWindowSec);
    }

    private void runStage1(
            final ReelSnapshot snapshot,
            final List<CCChunk> chunks,
            final boolean manualTap,
            final double ccWindowSec) {
        if (stage1Worker == null) {
            onStage1Result(snapshot, classifySafely(snapshot, chunks, manualTap, ccWindowSec), manualTap);
            return;
        }
        final int generation = stage1Generation;
        stage1InFlight = true;
        stage1Worker.execute(new Runnable() {
            @Override
            public void run() {
                if (generation != stage1Generation) {
                    return; // Swiped away while queued: skip the inference entirely.
                }
                final Stage1TriageOutput triage =
                        classifySafely(snapshot, chunks, manualTap, ccWindowSec);
                scheduler.postDelayed(0L, new Runnable() {
                    @Override
                    public void run() {
                        if (generation == stage1Generation) {
                            stage1InFlight = false;
                            onStage1Result(snapshot, triage, manualTap);
                        }
                    }
                });
            }
        });
    }

    private void onStage1Result(ReelSnapshot snapshot, Stage1TriageOutput triage, boolean manualTap) {
        if (manualTap || triage.shouldInvestigate) {
            investigated = true;
            cancelGateTimers();
            listener.onRequestStage2(snapshot.reelKey, triage, manualTap);
        }
    }

    /** A failing model must not crash the overlay: stay silent, but still honour a tap. */
    private Stage1TriageOutput classifySafely(
            ReelSnapshot snapshot, List<CCChunk> chunks, boolean manualTap, double ccWindowSec) {
        try {
            Stage1TriageOutput triage =
                    stage1Classifier.classify(snapshot, chunks, manualTap, ccWindowSec);
            if (triage != null) {
                return triage;
            }
        } catch (RuntimeException ignored) {
            // Never log: the exception could carry transcript text.
        }
        return Stage0Rules.noClaim(snapshot, manualTap, "silent_model_error", 0.0, System.nanoTime());
    }

    private void invalidateStage1() {
        stage1Generation++;
        stage1InFlight = false;
    }

    private List<CCChunk> snapshotCcChunks() {
        if (ccChunks.isEmpty()) {
            return Collections.emptyList();
        }
        return Collections.unmodifiableList(new ArrayList<CCChunk>(ccChunks));
    }

    private void clearState(boolean notifyIfHadReel) {
        boolean hadReel = activeSnapshot != null || pendingSnapshot != null;
        cancelAllTimers();
        invalidateStage1();
        ccChunks.clear();
        lines.clear();
        pendingSnapshot = null;
        activeSnapshot = null;
        settledAtMs = 0L;
        investigated = false;
        lastCheckedLineCount = 0;
        if (notifyIfHadReel && hadReel) {
            listener.onReelCleared();
        }
    }

    private void cancelAllTimers() {
        if (settleTimer != null) {
            settleTimer.cancel();
            settleTimer = null;
        }
        cancelGateTimers();
    }

    private void cancelGateTimers() {
        if (primaryGateTimer != null) {
            primaryGateTimer.cancel();
            primaryGateTimer = null;
        }
        if (recheckTimer != null) {
            recheckTimer.cancel();
            recheckTimer = null;
        }
    }
}

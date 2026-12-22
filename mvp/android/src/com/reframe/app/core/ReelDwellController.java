package com.reframe.app.core;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.Executor;

/**
 * Dwell-time state machine enforcing docs/reel-dwell-time-research.md timing budgets.
 * Pure Java with injectable Clock and Scheduler for deterministic JVM testing.
 */
public final class ReelDwellController {
    public static final long SETTLE_DEBOUNCE_MS = 400L;
    public static final long HOLD_STAGE2_MS = 3000L;
    public static final long PRIMARY_GATE_MS = 4500L;
    public static final long LATE_RECHECK_1_MS = 9000L;
    public static final long LATE_RECHECK_2_MS = 15000L;

    private static final int MAX_BUFFER_CHUNKS = 500;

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

        void onRequestDevStage1(
                String reelKey,
                ReelSnapshot snapshot,
                List<CCChunk> ccChunks,
                boolean manualTap);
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
    private boolean devRemoteStage1Enabled = false;
    private ReelSnapshot pendingSnapshot = null;
    private ReelSnapshot activeSnapshot = null;
    private long settledAtMs = 0L;
    private boolean investigated = false;
    private boolean devStage1InFlight = false;
    private int lastCheckedChunkCount = 0;
    private final List<CCChunk> ccChunks = new ArrayList<CCChunk>();

    private Cancellable settleTimer = null;
    private Cancellable primaryGateTimer = null;
    private Cancellable lateRecheck1Timer = null;
    private Cancellable lateRecheck2Timer = null;

    public ReelDwellController(Clock clock, Scheduler scheduler, Listener listener) {
        this(clock, scheduler, listener, new HeuristicStage1Classifier());
    }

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

    public void setDevRemoteStage1Enabled(boolean enabled) {
        this.devRemoteStage1Enabled = enabled;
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

        if (investigated) {
            return;
        }

        // Stage 0c: spoken disclosure is already disclosed — stay silent, 0 badge, 0 Stage 2 calls.
        ReelSnapshot ccOnlySnap = new ReelSnapshot(
                activeSnapshot.handle,
                activeSnapshot.coHandles,
                activeSnapshot.displayName,
                false,
                "");
        Stage1TriageOutput stage0c = LocalStage1Triage.runStage1(
                ccOnlySnap,
                Collections.singletonList(chunk),
                false,
                tSec + 1.0);
        if ("in_post_disclosure".equals(stage0c.triggerReason)) {
            investigated = true;
            devStage1InFlight = false;
            invalidateStage1();
            cancelGateTimers();
            return;
        }

        if (elapsedMs < HOLD_STAGE2_MS || devStage1InFlight) {
            return;
        }

        // Remote and model-backed classifiers are costly: check once here, then at the timed gates.
        if (devRemoteStage1Enabled || stage1Worker != null) {
            if (lastCheckedChunkCount == 0) {
                evaluateGate(Math.max(10.0, tSec + 1.0), false);
            }
        } else if (ccChunks.size() > lastCheckedChunkCount) {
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
        devStage1InFlight = false;

        final ReelSnapshot snap = activeSnapshot;
        listener.onManualTapLoading(snap.reelKey, snap);

        List<CCChunk> snapshotChunks = snapshotCcChunks();
        if (devRemoteStage1Enabled && !snapshotChunks.isEmpty()) {
            devStage1InFlight = true;
            lastCheckedChunkCount = snapshotChunks.size();
            listener.onRequestDevStage1(snap.reelKey, snap, snapshotChunks, true);
            return;
        }

        runStage1(snap, snapshotChunks, true, 30.0);
    }

    public void onDevStage1Result(String reelKey, Stage1TriageOutput triage, boolean isManualTap) {
        if (activeSnapshot == null || reelKey == null || !activeSnapshot.reelKey.equals(reelKey)) {
            return;
        }
        devStage1InFlight = false;
        if (triage != null && triage.shouldInvestigate) {
            investigated = true;
            cancelGateTimers();
            listener.onRequestStage2(reelKey, triage, isManualTap);
        } else if (isManualTap) {
            listener.onVerdictReady(reelKey, activeSnapshot, Stage2Verdict.emptyLevel0(true), true);
        }
    }

    public void onStage2Result(String reelKey, Stage2Verdict verdict, boolean isManualTap) {
        if (activeSnapshot == null || reelKey == null || !activeSnapshot.reelKey.equals(reelKey)) {
            return;
        }
        Stage2Verdict safe = verdict != null ? verdict : Stage2Verdict.emptyLevel0(isManualTap);
        listener.onVerdictReady(reelKey, activeSnapshot, safe, isManualTap);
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
                    + " investigated=" + investigated
                    + " devStage1=" + devRemoteStage1Enabled
                    + " devInFlight=" + devStage1InFlight;
        }
        if (pendingSnapshot != null) {
            return "state=pending handle=@" + pendingSnapshot.handle
                    + " dwellMs=0 chunks=0 investigated=false"
                    + " devStage1=" + devRemoteStage1Enabled
                    + " devInFlight=false";
        }
        return "state=idle handle= dwellMs=0 chunks=0 investigated=false"
                + " devStage1=" + devRemoteStage1Enabled
                + " devInFlight=false";
    }

    private void handleReelSettled(ReelSnapshot snapshot) {
        pendingSnapshot = null;
        activeSnapshot = snapshot;
        settledAtMs = clock.uptimeMillis();
        investigated = false;
        devStage1InFlight = false;
        lastCheckedChunkCount = 0;
        ccChunks.clear();

        listener.onReelSettled(snapshot);

        // Stage 0a (ig_ad) & Stage 0b (caption line-1 disclosure): already disclosed — stay silent, 0 Stage 2 calls.
        Stage1TriageOutput stage0 = LocalStage1Triage.runStage1(
                snapshot, Collections.<CCChunk>emptyList(), false, 0.0);
        if ("ig_ad".equals(stage0.triggerReason)
                || "in_post_disclosure".equals(stage0.triggerReason)) {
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
                boolean skipUnchangedDev =
                        (devRemoteStage1Enabled || stage1Worker != null) && lastCheckedChunkCount > 0;
                evaluateGate(windowSec, skipUnchangedDev);
            }
        });

        lateRecheck1Timer = scheduler.postDelayed(LATE_RECHECK_1_MS, new Runnable() {
            @Override
            public void run() {
                if (activeSnapshot == null || !activeSnapshot.reelKey.equals(expectedKey)) {
                    return;
                }
                lateRecheck1Timer = null;
                evaluateGate(20.0, true);
            }
        });

        lateRecheck2Timer = scheduler.postDelayed(LATE_RECHECK_2_MS, new Runnable() {
            @Override
            public void run() {
                if (activeSnapshot == null || !activeSnapshot.reelKey.equals(expectedKey)) {
                    return;
                }
                lateRecheck2Timer = null;
                evaluateGate(20.0, true);
            }
        });
    }

    private void evaluateGate(double ccWindowSec, boolean requireNewChunks) {
        if (activeSnapshot == null || investigated || devStage1InFlight || stage1InFlight) {
            return;
        }
        if (requireNewChunks && ccChunks.size() <= lastCheckedChunkCount) {
            return;
        }
        lastCheckedChunkCount = ccChunks.size();
        List<CCChunk> snapshotChunks = snapshotCcChunks();
        if (devRemoteStage1Enabled && !snapshotChunks.isEmpty()) {
            devStage1InFlight = true;
            listener.onRequestDevStage1(activeSnapshot.reelKey, activeSnapshot, snapshotChunks, false);
            return;
        }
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

    /** A failing model must not crash the overlay: fall back to the deterministic triage. */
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
        return LocalStage1Triage.runStage1(snapshot, chunks, manualTap, ccWindowSec);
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
        pendingSnapshot = null;
        activeSnapshot = null;
        settledAtMs = 0L;
        investigated = false;
        devStage1InFlight = false;
        lastCheckedChunkCount = 0;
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
        if (lateRecheck1Timer != null) {
            lateRecheck1Timer.cancel();
            lateRecheck1Timer = null;
        }
        if (lateRecheck2Timer != null) {
            lateRecheck2Timer.cancel();
            lateRecheck2Timer = null;
        }
    }
}

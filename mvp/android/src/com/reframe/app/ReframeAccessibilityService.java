package com.reframe.app;

import android.accessibilityservice.AccessibilityService;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.graphics.Rect;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.DisplayMetrics;
import android.util.Log;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;

import com.reframe.app.core.CCChunk;
import com.reframe.app.core.NodeView;
import com.reframe.app.core.Receipt;
import com.reframe.app.core.ModelStage1Classifier;
import com.reframe.app.core.ReelDwellController;
import com.reframe.app.core.ReelSnapshot;
import com.reframe.app.core.ReelTreeParser;
import com.reframe.app.core.Stage0Rules;
import com.reframe.app.core.Stage1Classifier;
import com.reframe.app.core.Stage1TriageOutput;
import com.reframe.app.core.Stage2Verdict;
import com.reframe.app.ui.OverlayController;

import java.io.File;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Passive AccessibilityService reading visible Instagram Reels metadata and live native CC,
 * driving ReelDwellController and OverlayController without screenshots, audio, or automation.
 */
public class ReframeAccessibilityService extends AccessibilityService {
    public static final String TAG = "ReframeMVP";

    public static final String ACTION_INJECT_VERDICT = "com.reframe.app.INJECT_VERDICT";
    public static final String ACTION_DUMP_STATE = "com.reframe.app.DUMP_STATE";
    public static final String ACTION_SYNC_PREFS = "com.reframe.app.SYNC_PREFS";

    private static final String IG_PACKAGE = "com.instagram.android";
    private static final String SELF_PACKAGE = "com.reframe.app";
    private static final String SYSTEMUI_PACKAGE = "com.android.systemui";

    private static final int MAX_TREE_DEPTH = 32;
    private static final int MAX_TREE_NODES = 1500;
    private static final int MAX_DIAG_VIEW_IDS = 25;
    private static final long IDLE_TREE_SCAN_THROTTLE_MS = 250L;
    /** Frees the model's memory this long after Instagram is closed. */
    private static final long MODEL_UNLOAD_DELAY_MS = 120_000L;

    private Handler mainHandler;
    private AppPrefs prefs;
    private PipelineClient pipelineClient;
    private OverlayController overlay;
    private ReelDwellController dwellController;
    private ReelDwellController.Cancellable inFlightRequest;

    private ModelStore modelStore;
    private final LiteRtModel claimModel = new LiteRtModel();
    private final Stage1Classifier stage1Classifier = new LoggingClassifier(new ModelStage1Classifier(claimModel));
    /** Loads, runs and unloads the model, always one at a time. */
    private ExecutorService modelWorker;
    private boolean modelWanted = false;
    private final Runnable unloadModel = () -> {
        modelWanted = false;
        modelWorker.execute(claimModel::close);
    };

    private long lastTreeScanMs = 0L;
    private boolean hasActiveOrPendingReel = false;
    private boolean receiverRegistered = false;
    private int lastScanNodes = 0;
    private boolean lastScanTruncated = false;
    private List<String> lastVisibleViewIds = Collections.emptyList();

    private final BroadcastReceiver debugReceiver = new BroadcastReceiver() {
        @Override
        public void onReceive(Context context, Intent intent) {
            if (intent == null || intent.getAction() == null) {
                return;
            }
            String action = intent.getAction();
            if (ACTION_SYNC_PREFS.equals(action)) {
                syncDevPref();
                if (modelWanted) {
                    modelWorker.execute(ReframeAccessibilityService.this::loadModel);
                }
            } else if (ACTION_DUMP_STATE.equals(action)) {
                if (dwellController != null) {
                    String extra = " stage1=" + stage1Classifier.backendName() + " scanNodes=" + lastScanNodes + " truncated=" + lastScanTruncated;
                    if (!hasActiveOrPendingReel) {
                        extra += " visibleIds=" + lastVisibleViewIds;
                    }
                    Log.i(TAG, dwellController.getDebugSummary() + extra);
                } else {
                    Log.i(TAG, "state=uninitialized");
                }
            } else if (ACTION_INJECT_VERDICT.equals(action)) {
                handleInjectVerdict(intent);
            }
        }
    };

    private final ReelDwellController.Listener dwellListener = new ReelDwellController.Listener() {
        @Override
        public void onReelCleared() {
            cancelInFlight();
            if (overlay != null) {
                overlay.hideAll();
            }
        }

        @Override
        public void onReelSettled(ReelSnapshot snapshot) {
            syncDevPref();
            if (overlay != null && snapshot != null) {
                overlay.showPassiveEdgeMark(snapshot.handle, () -> {
                    if (dwellController != null) {
                        dwellController.onManualTap();
                    }
                });
            }
        }

        @Override
        public void onManualTapLoading(String reelKey, ReelSnapshot snapshot) {
            if (overlay != null && snapshot != null) {
                overlay.showManualLoading(snapshot.handle);
            }
        }

        @Override
        public void onVerdictReady(
                String reelKey,
                ReelSnapshot snapshot,
                Stage2Verdict verdict,
                boolean isManualTap
        ) {
            if (overlay != null && snapshot != null) {
                overlay.showVerdict(
                        snapshot.handle,
                        verdict,
                        isManualTap,
                        () -> {
                            if (dwellController != null) {
                                dwellController.onManualTap();
                            }
                        },
                        () -> {}
                );
            }
        }

        @Override
        public void onRequestStage2(String reelKey, Stage1TriageOutput triage, boolean isManualTap) {
            cancelInFlight();
            if (!isManualTap && overlay != null && triage != null) {
                overlay.showChecking(triage.handle);
            }
            String baseUrl = prefs.getServerUrl();
            final ReelDwellController.Cancellable[] handleRef = new ReelDwellController.Cancellable[1];
            ReelDwellController.Cancellable handle = pipelineClient.investigate(
                    baseUrl,
                    triage,
                    new PipelineClient.VerdictCallback() {
                        @Override
                        public void onSuccess(Stage2Verdict verdict) {
                            mainHandler.post(() -> {
                                clearIfCurrent(handleRef[0]);
                                if (dwellController != null) {
                                    dwellController.onStage2Result(reelKey, verdict, isManualTap);
                                }
                            });
                        }

                        @Override
                        public void onError(String error) {
                            Log.w(TAG, "Stage 2 request failed: " + error);
                            mainHandler.post(() -> {
                                clearIfCurrent(handleRef[0]);
                                if (dwellController != null) {
                                    dwellController.onStage2Result(
                                            reelKey,
                                            Stage2Verdict.failedLookup("no_answer"),
                                            isManualTap
                                    );
                                }
                            });
                        }
                    }
            );
            handleRef[0] = handle;
            inFlightRequest = handle;
        }

        @Override
        public void onRequestDevStage1(
                String reelKey,
                ReelSnapshot snapshot,
                List<CCChunk> ccChunks,
                boolean manualTap
        ) {
            cancelInFlight();
            String baseUrl = prefs.getServerUrl();
            final ReelDwellController.Cancellable[] handleRef = new ReelDwellController.Cancellable[1];
            ReelDwellController.Cancellable handle = pipelineClient.devTriage(
                    baseUrl,
                    snapshot,
                    ccChunks,
                    manualTap,
                    new PipelineClient.TriageCallback() {
                        @Override
                        public void onSuccess(Stage1TriageOutput triage) {
                            mainHandler.post(() -> {
                                clearIfCurrent(handleRef[0]);
                                if (dwellController != null) {
                                    dwellController.onDevStage1Result(reelKey, triage, manualTap);
                                }
                            });
                        }

                        @Override
                        public void onError(String error) {
                            Log.w(TAG, "Dev Stage 1 failed, staying silent: " + error);
                            mainHandler.post(() -> {
                                clearIfCurrent(handleRef[0]);
                                if (dwellController != null) {
                                    Stage1TriageOutput fallback = Stage0Rules.noClaim(
                                            snapshot, manualTap, "silent_model_error", 0.0, System.nanoTime());
                                    dwellController.onDevStage1Result(reelKey, fallback, manualTap);
                                }
                            });
                        }
                    }
            );
            handleRef[0] = handle;
            inFlightRequest = handle;
        }
    };

    @Override
    public void onCreate() {
        super.onCreate();
        ensureInitialized();
    }

    @Override
    protected void onServiceConnected() {
        super.onServiceConnected();
        ensureInitialized();
        syncDevPref();
        registerDebugReceiver();
        Log.i(TAG, "SERVICE_CONNECTED t=" + SystemClock.uptimeMillis());
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent event) {
        if (event == null) {
            return;
        }
        ensureInitialized();

        CharSequence pkgCs = event.getPackageName();
        String pkg = pkgCs != null ? pkgCs.toString() : null;
        int type = event.getEventType();

        if (type == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) {
            if (pkg != null
                    && !IG_PACKAGE.equals(pkg)
                    && !SELF_PACKAGE.equals(pkg)
                    && !SYSTEMUI_PACKAGE.equals(pkg)) {
                hasActiveOrPendingReel = false;
                dwellController.onLeaveInstagram();
                cancelInFlight();
                mainHandler.removeCallbacks(unloadModel);
                mainHandler.postDelayed(unloadModel, MODEL_UNLOAD_DELAY_MS);
                return;
            }
            if (!IG_PACKAGE.equals(pkg)) {
                return;
            }
            wantModel();
            scanActiveTree(SystemClock.uptimeMillis());
            return;
        }

        if (!IG_PACKAGE.equals(pkg)) {
            return;
        }
        wantModel();

        if (type == AccessibilityEvent.TYPE_VIEW_SCROLLED) {
            scanActiveTree(SystemClock.uptimeMillis());
        } else if (type == AccessibilityEvent.TYPE_WINDOW_CONTENT_CHANGED) {
            handleContentChanged(event);
        }
    }

    @Override
    public void onInterrupt() {
        cancelInFlight();
        if (dwellController != null) {
            dwellController.onLeaveInstagram();
        }
        hasActiveOrPendingReel = false;
        if (overlay != null) {
            overlay.hideAll();
        }
    }

    @Override
    public void onDestroy() {
        if (receiverRegistered) {
            try {
                unregisterReceiver(debugReceiver);
            } catch (Exception ignored) {}
            receiverRegistered = false;
        }
        cancelInFlight();
        if (dwellController != null) {
            dwellController.onLeaveInstagram();
        }
        if (overlay != null) {
            overlay.hideAll();
        }
        if (pipelineClient != null) {
            pipelineClient.shutdown();
        }
        if (modelWorker != null) {
            mainHandler.removeCallbacks(unloadModel);
            modelWorker.execute(claimModel::close);
            modelWorker.shutdown();
        }
        super.onDestroy();
    }

    private void ensureInitialized() {
        if (dwellController != null) {
            return;
        }
        mainHandler = new Handler(Looper.getMainLooper());
        prefs = new AppPrefs(this);
        pipelineClient = new PipelineClient();
        overlay = new OverlayController(this);
        ReelDwellController.Clock clock = SystemClock::uptimeMillis;
        ReelDwellController.Scheduler scheduler = (delayMs, task) -> {
            mainHandler.postDelayed(task, delayMs);
            return () -> mainHandler.removeCallbacks(task);
        };
        modelStore = new ModelStore(this);
        modelWorker = Executors.newSingleThreadExecutor();
        dwellController = new ReelDwellController(
                clock, scheduler, dwellListener, stage1Classifier, modelWorker);
    }

    /** Keeps the model in memory only while Instagram is in use. */
    private void wantModel() {
        mainHandler.removeCallbacks(unloadModel);
        if (!modelWanted) {
            modelWanted = true;
            modelWorker.execute(this::loadModel);
        }
    }

    /** Worker thread only. Until this succeeds, only taps trigger a lookup. */
    private void loadModel() {
        File file = modelStore.finishDownload();
        if (file == null) {
            claimModel.close(); // The user deleted the model.
            return;
        }
        int badStarts = modelStore.badStarts();
        if (claimModel.isReady() || badStarts >= 2) {
            return;
        }
        modelStore.setBadStarts(badStarts + 1);
        try {
            long t0 = SystemClock.uptimeMillis();
            // Phones use the GPU or nothing: on the CPU, badges would come too late to be useful.
            claimModel.load(file.getPath(), getCacheDir().getPath(), !isEmulator());
            modelStore.setBadStarts(0);
            Log.i(TAG, "MODEL_LOADED " + claimModel.name() + " ms=" + (SystemClock.uptimeMillis() - t0));
        } catch (RuntimeException | LinkageError e) {
            Log.w(TAG, "MODEL_LOAD_FAILED " + e.getClass().getSimpleName());
        }
    }

    /** The Android emulator's simulated GPU loads the model but fails on every question. */
    private static boolean isEmulator() {
        return Build.HARDWARE.equals("ranchu") || Build.HARDWARE.equals("goldfish");
    }

    /** Logs why each check ended as it did. Only the reason and time: never captions or messages. */
    private static final class LoggingClassifier implements Stage1Classifier {
        private final Stage1Classifier inner;

        LoggingClassifier(Stage1Classifier inner) {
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
            long t0 = SystemClock.uptimeMillis();
            try {
                Stage1TriageOutput out = inner.classify(snapshot, ccChunks, manualTap, ccWindowSec);
                log(out.triggerReason, t0);
                return out;
            } catch (RuntimeException e) {
                log("silent_model_error " + e.getClass().getSimpleName(), t0);
                throw e; // The controller stays silent, or still honours a tap.
            }
        }

        private static void log(String reason, long t0) {
            Log.i(TAG, "STAGE1 reason=" + reason + " ms=" + (SystemClock.uptimeMillis() - t0));
        }
    }

    private void syncDevPref() {
        if (prefs != null && dwellController != null) {
            dwellController.setDevRemoteStage1Enabled(prefs.isDevRemoteStage1Enabled());
        }
    }

    private void registerDebugReceiver() {
        if (receiverRegistered) {
            return;
        }
        IntentFilter filter = new IntentFilter();
        filter.addAction(ACTION_INJECT_VERDICT);
        filter.addAction(ACTION_DUMP_STATE);
        filter.addAction(ACTION_SYNC_PREFS);
        if (Build.VERSION.SDK_INT >= 33) {
            registerReceiver(debugReceiver, filter, Context.RECEIVER_EXPORTED);
        } else {
            registerReceiver(debugReceiver, filter);
        }
        receiverRegistered = true;
    }

    private void handleContentChanged(AccessibilityEvent event) {
        AccessibilityNodeInfo src = event.getSource();
        if (src != null) {
            String viewId = src.getViewIdResourceName();
            CharSequence cls = src.getClassName();
            boolean isScrubber = (viewId != null && viewId.contains("scrubber"))
                    || (cls != null && cls.toString().contains("SeekBar"));
            if (isScrubber) {
                return;
            }

            CharSequence srcText = src.getText();
            CharSequence srcDesc = src.getContentDescription();
            if ((srcText != null && srcText.toString().toLowerCase(java.util.Locale.ROOT).contains("watch this series"))
                    || (srcDesc != null && srcDesc.toString().toLowerCase(java.util.Locale.ROOT).contains("watch this series"))) {
                hasActiveOrPendingReel = false;
                dwellController.onTreeObserved(null);
                return;
            }

            String parentDesc = null;
            AccessibilityNodeInfo parent = null;
            try {
                parent = src.getParent();
                if (parent != null && parent.getContentDescription() != null) {
                    parentDesc = parent.getContentDescription().toString();
                }
            } catch (Exception ignored) {
                // Ignore transient accessibility node errors.
            } finally {
                safeRecycle(parent);
            }

            DisplayMetrics dm = getResources().getDisplayMetrics();
            NodeView srcView = toSingleNodeView(src, parentDesc);
            String caption = ReelTreeParser.extractLiveCaption(srcView, dm.heightPixels);
            if (caption != null) {
                dwellController.onCaptionText(caption);
            }
        }

        long now = SystemClock.uptimeMillis();
        if (!hasActiveOrPendingReel && (now - lastTreeScanMs >= IDLE_TREE_SCAN_THROTTLE_MS)) {
            scanActiveTree(now);
        }
    }

    private void scanActiveTree(long now) {
        lastTreeScanMs = now;
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null) {
            return;
        }
        try {
            CharSequence rootPkg = root.getPackageName();
            if (rootPkg != null && !IG_PACKAGE.equals(rootPkg.toString())) {
                return;
            }
            DisplayMetrics dm = getResources().getDisplayMetrics();
            int[] nodeBudget = new int[]{MAX_TREE_NODES};
            Set<String> viewIds = new LinkedHashSet<>();
            NodeView rootView = toNodeView(
                    root, null, 0, nodeBudget, dm.widthPixels, dm.heightPixels, viewIds);
            lastScanNodes = MAX_TREE_NODES - nodeBudget[0];
            lastScanTruncated = (nodeBudget[0] <= 0);
            lastVisibleViewIds = new ArrayList<>(viewIds);
            ReelSnapshot snap = ReelTreeParser.parseReel(rootView, dm.widthPixels, dm.heightPixels);
            hasActiveOrPendingReel = (snap != null);
            dwellController.onTreeObserved(snap);
        } finally {
            safeRecycle(root);
        }
    }

    private NodeView toSingleNodeView(AccessibilityNodeInfo node, String parentDesc) {
        Rect r = new Rect();
        node.getBoundsInScreen(r);
        return new NodeView(
                node.getViewIdResourceName(),
                node.getClassName() != null ? node.getClassName().toString() : null,
                node.getText() != null ? node.getText().toString() : null,
                node.getContentDescription() != null ? node.getContentDescription().toString() : null,
                parentDesc,
                node.isVisibleToUser(),
                r.left,
                r.top,
                r.right,
                r.bottom,
                Collections.emptyList()
        );
    }

    private NodeView toNodeView(
            AccessibilityNodeInfo node,
            String parentDesc,
            int depth,
            int[] remaining,
            int screenWidth,
            int screenHeight,
            Set<String> diagViewIds) {
        if (node == null || depth > MAX_TREE_DEPTH || remaining[0] <= 0) {
            return null;
        }
        if (!node.isVisibleToUser()) {
            return null;
        }
        Rect r = new Rect();
        node.getBoundsInScreen(r);
        boolean hasBounds = r.left != 0 || r.top != 0 || r.right != 0 || r.bottom != 0;
        if (screenWidth > 0 && screenHeight > 0 && hasBounds) {
            boolean intersects = r.left < screenWidth
                    && r.right > 0
                    && r.top < screenHeight
                    && r.bottom > 0;
            if (!intersects) {
                return null;
            }
        }
        remaining[0]--;
        String fullViewId = node.getViewIdResourceName();
        if (fullViewId != null && !fullViewId.isEmpty() && diagViewIds.size() < MAX_DIAG_VIEW_IDS) {
            int marker = fullViewId.indexOf(":id/");
            String shortId = marker >= 0 ? fullViewId.substring(marker + 4) : fullViewId;
            if (!shortId.isEmpty()) {
                diagViewIds.add(shortId);
            }
        }
        String desc = node.getContentDescription() != null ? node.getContentDescription().toString() : null;

        int childCount = depth < MAX_TREE_DEPTH ? node.getChildCount() : 0;
        List<NodeView> children;
        if (childCount > 0 && remaining[0] > 0) {
            children = new ArrayList<>(Math.min(childCount, 16));
            for (int i = 0; i < childCount && remaining[0] > 0; i++) {
                AccessibilityNodeInfo child = null;
                try {
                    child = node.getChild(i);
                    if (child != null) {
                        NodeView childView = toNodeView(
                                child, desc, depth + 1, remaining, screenWidth, screenHeight, diagViewIds);
                        if (childView != null) {
                            children.add(childView);
                        }
                    }
                } catch (Exception ignored) {
                    // Tree mutated mid-traversal.
                } finally {
                    safeRecycle(child);
                }
            }
        } else {
            children = Collections.emptyList();
        }

        return new NodeView(
                fullViewId,
                node.getClassName() != null ? node.getClassName().toString() : null,
                node.getText() != null ? node.getText().toString() : null,
                desc,
                parentDesc,
                true,
                r.left,
                r.top,
                r.right,
                r.bottom,
                children
        );
    }

    private void handleInjectVerdict(Intent intent) {
        ensureInitialized();
        String preset = intent.getStringExtra("preset");
        if (preset != null) {
            String key = preset.trim().toLowerCase();
            if ("clear".equals(key)) {
                overlay.hideAll();
                return;
            }
            if ("l3".equals(key)) {
                List<Receipt> receipts = Collections.singletonList(new Receipt(
                        "The Daily Wire — Co-founder profile",
                        "wikipedia",
                        "https://en.wikipedia.org/wiki/Ben_Shapiro",
                        "2015–present",
                        "Lists co-founder role and host credit at The Daily Wire."
                ));
                Stage2Verdict v = new Stage2Verdict(
                        3,
                        "Daily Wire founder",
                        "Co-founded The Daily Wire (2015–present) and hosts its flagship commentary show.",
                        receipts,
                        "political_media",
                        true,
                        true,
                        Collections.emptyList()
                );
                overlay.showVerdict("officialbenshapiro", v, false, null, () -> {});
                return;
            }
            if ("l2".equals(key)) {
                List<Receipt> receipts = Collections.singletonList(new Receipt(
                        "PhRMA federal lobbying filing",
                        "senate_lda",
                        "https://lda.gov/filings/public/filing/7b3aeb18-d5fc-4d57-8b7f-3fd1543aefaa/print/",
                        "2025",
                        "Quarterly report listing $8,410,000 in lobbying expenses (Oct-Dec 2025)."
                ));
                Stage2Verdict v = new Stage2Verdict(
                        2,
                        "Lobbies Congress",
                        "PhRMA reported $8.4M in lobbying expenses for Q4 2025 (Senate LDA).",
                        receipts,
                        "institutional_lobbying",
                        true,
                        true,
                        Collections.emptyList()
                );
                overlay.showVerdict("phrma", v, false, null, () -> {});
                return;
            }
            if ("l1".equals(key)) {
                List<Receipt> receipts = Collections.singletonList(new Receipt(
                        "Stage appearance coverage",
                        "reputable_news",
                        "https://apnews.com/",
                        "Oct 2024",
                        "Verified video and wire-service report of on-stage appearance."
                ));
                Stage2Verdict v = new Stage2Verdict(
                        1,
                        "Rally appearance",
                        "Appeared on stage at a Trump rally (Oct 2024).",
                        receipts,
                        "political_media",
                        true,
                        true,
                        Collections.emptyList()
                );
                overlay.showVerdict("rudolph2mason", v, false, null, () -> {});
                return;
            }
            if ("l0".equals(key)) {
                Stage2Verdict v = Stage2Verdict.emptyLevel0(true);
                overlay.showVerdict("small_bakery_mom", v, true, () -> overlay.showManualLoading("small_bakery_mom"), () -> {});
                return;
            }
        }

        // Custom extra injection path.
        int level = intent.getIntExtra("level", 0);
        String rawHandle = intent.getStringExtra("handle");
        final String handle = (rawHandle == null || rawHandle.trim().isEmpty()) ? "creator" : rawHandle;
        String badge = intent.getStringExtra("badge");
        String takeaway = intent.getStringExtra("takeaway");
        if (takeaway == null || takeaway.trim().isEmpty()) {
            takeaway = level <= 0 ? Stage0Rules.MANUAL_TAP_EMPTY_TAKEAWAY : "";
        }
        String url = intent.getStringExtra("url");
        List<Receipt> receipts = new ArrayList<>();
        if (url != null && (url.startsWith("https://") || url.startsWith("in-post://"))) {
            receipts.add(new Receipt(
                    "Provided source",
                    url.startsWith("in-post://") ? "in_post" : "primary_source",
                    url,
                    "2025",
                    ""
            ));
        }
        Stage2Verdict custom = new Stage2Verdict(
                level,
                badge,
                takeaway,
                receipts,
                level > 0 ? "custom" : "none",
                level > 0,
                level > 0,
                Collections.emptyList()
        );
        boolean manualTap = level <= 0;
        overlay.showVerdict(handle, custom, manualTap, () -> overlay.showManualLoading(handle), () -> {});
    }

    private void cancelInFlight() {
        ReelDwellController.Cancellable req = inFlightRequest;
        inFlightRequest = null;
        if (req != null) {
            req.cancel();
        }
    }

    private void clearIfCurrent(ReelDwellController.Cancellable req) {
        if (inFlightRequest == req) {
            inFlightRequest = null;
        }
    }

    private static void safeRecycle(AccessibilityNodeInfo node) {
        if (node == null) {
            return;
        }
        try {
            node.recycle();
        } catch (IllegalStateException ignored) {
            // API 33+ treats recycle() as a no-op; ignore already-recycled nodes on older builds.
        }
    }
}

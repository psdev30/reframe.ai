package com.reframe.app;

import android.app.Activity;
import android.content.ComponentName;
import android.content.Intent;
import android.graphics.Insets;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.text.InputType;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;

import com.reframe.app.ui.ReframeTokens;

/**
 * Single-screen dark setup and diagnostics activity for the Reframe Thin Android MVP.
 */
public class MainActivity extends Activity {
    private AppPrefs prefs;
    private PipelineClient pipelineClient;

    private TextView serviceStatusText;
    private EditText serverUrlInput;
    private TextView serverStatusText;
    private TextView previewHintText;
    private Switch devStage1Switch;
    private ModelStore modelStore;
    private TextView modelStatusText;
    private TextView modelButton;
    private boolean checkingModel = false;
    private final Runnable modelTick = this::updateModelCard;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = new AppPrefs(this);
        pipelineClient = new PipelineClient();

        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(ReframeTokens.COLOR_APP_BG);
        scroll.setFillViewport(true);

        final LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        final int baseHPad = ReframeTokens.dp(this, 18);
        final int baseVPad = ReframeTokens.dp(this, 20);
        root.setPadding(baseHPad, baseVPad, baseHPad, baseVPad);

        // Apply status/navigation bar insets cleanly on API 26–35.
        root.setOnApplyWindowInsetsListener((v, insets) -> {
            int top;
            int bottom;
            if (Build.VERSION.SDK_INT >= 30) {
                Insets bars = insets.getInsets(WindowInsets.Type.systemBars());
                top = bars.top;
                bottom = bars.bottom;
            } else {
                top = insets.getSystemWindowInsetTop();
                bottom = insets.getSystemWindowInsetBottom();
            }
            v.setPadding(baseHPad, baseVPad + top, baseHPad, baseVPad + bottom);
            return insets;
        });

        // Header.
        TextView title = new TextView(this);
        title.setText("Reframe MVP");
        title.setTextColor(ReframeTokens.COLOR_TEXT_PRIMARY);
        title.setTextSize(ReframeTokens.TEXT_TITLE_SP);
        title.setTypeface(Typeface.create("sans-serif-medium", Typeface.BOLD));
        root.addView(title);

        TextView subtitle = new TextView(this);
        subtitle.setText("Subthread #7 — Thin Vertical Slice");
        subtitle.setTextColor(ReframeTokens.COLOR_TEXT_MUTED);
        subtitle.setTextSize(ReframeTokens.TEXT_BODY_SP);
        subtitle.setPadding(0, ReframeTokens.dp(this, 3), 0, ReframeTokens.dp(this, 16));
        root.addView(subtitle);

        // Card 1: Accessibility Service.
        LinearLayout serviceCard = createCard();
        LinearLayout serviceHeader = new LinearLayout(this);
        serviceHeader.setOrientation(LinearLayout.HORIZONTAL);
        serviceHeader.setGravity(Gravity.CENTER_VERTICAL);

        TextView serviceTitle = createSectionTitle("Accessibility Service");
        LinearLayout.LayoutParams stLp = new LinearLayout.LayoutParams(
                0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f
        );
        serviceHeader.addView(serviceTitle, stLp);

        serviceStatusText = new TextView(this);
        serviceStatusText.setTextSize(ReframeTokens.TEXT_META_SP);
        serviceStatusText.setTypeface(Typeface.create("sans-serif-medium", Typeface.BOLD));
        serviceStatusText.setPadding(
                ReframeTokens.dp(this, 10),
                ReframeTokens.dp(this, 4),
                ReframeTokens.dp(this, 10),
                ReframeTokens.dp(this, 4)
        );
        serviceHeader.addView(serviceStatusText);
        serviceCard.addView(serviceHeader);

        TextView openSettingsBtn = createButton(
                "Open Accessibility Settings",
                ReframeTokens.COLOR_L2_BG,
                ReframeTokens.COLOR_L2_BG,
                ReframeTokens.COLOR_L2_TEXT
        );
        openSettingsBtn.setOnClickListener(v -> {
            Intent intent = new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS);
            startActivity(intent);
        });
        LinearLayout.LayoutParams osLp = fullWidthMarginTop(12);
        serviceCard.addView(openSettingsBtn, osLp);

        TextView sideloadTip = createBodyText(
                "Android 13–16 Restricted Settings: installing with adb install skips the block. "
                        + "If sideloaded from a browser, open App Info → ⋮ → Allow restricted settings before enabling."
        );
        sideloadTip.setTextColor(ReframeTokens.COLOR_TEXT_MUTED);
        sideloadTip.setTextSize(ReframeTokens.TEXT_META_SP);
        sideloadTip.setPadding(0, ReframeTokens.dp(this, 10), 0, 0);
        serviceCard.addView(sideloadTip);
        root.addView(serviceCard, cardLayoutParams());

        // Card 2: Instagram Closed Captions checklist.
        LinearLayout ccCard = createCard();
        ccCard.addView(createSectionTitle("Instagram Closed Captions"));
        TextView ccSteps = createBodyText(
                "Instagram → Settings → Accessibility → Captions → Turn on closed captions"
        );
        ccSteps.setTextColor(ReframeTokens.COLOR_TEXT_PRIMARY);
        ccSteps.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        ccSteps.setPadding(0, ReframeTokens.dp(this, 8), 0, ReframeTokens.dp(this, 6));
        ccCard.addView(ccSteps);

        TextView ccNote = createBodyText(
                "Native IG captions cover ~65%–74% of spoken English Reels at zero audio cost. "
                        + "Reels without native captions stay silent unless you tap the right-edge mark."
        );
        ccNote.setTextColor(ReframeTokens.COLOR_TEXT_MUTED);
        ccNote.setTextSize(ReframeTokens.TEXT_META_SP);
        ccCard.addView(ccNote);
        root.addView(ccCard, cardLayoutParams());

        // Card: on-device claim detection model.
        modelStore = new ModelStore(this);
        LinearLayout modelCard = createCard();
        modelCard.addView(createSectionTitle("Claim Detection Model"));
        modelStatusText = createBodyText("");
        modelStatusText.setPadding(0, ReframeTokens.dp(this, 8), 0, 0);
        modelCard.addView(modelStatusText);
        modelButton = createButton(
                "",
                ReframeTokens.COLOR_L2_BG,
                ReframeTokens.COLOR_L2_BG,
                ReframeTokens.COLOR_L2_TEXT
        );
        modelButton.setOnClickListener(v -> onModelButton());
        modelCard.addView(modelButton, fullWidthMarginTop(12));
        root.addView(modelCard, cardLayoutParams());

        // Card 3: Stage 2 Server URL.
        LinearLayout serverCard = createCard();
        serverCard.addView(createSectionTitle("Stage 2 Lookup Server"));

        serverUrlInput = new EditText(this);
        serverUrlInput.setText(prefs.getServerUrl());
        serverUrlInput.setHint(AppPrefs.DEFAULT_SERVER_URL);
        serverUrlInput.setHintTextColor(ReframeTokens.COLOR_TEXT_MUTED);
        serverUrlInput.setTextColor(ReframeTokens.COLOR_TEXT_PRIMARY);
        serverUrlInput.setTextSize(ReframeTokens.TEXT_BODY_SP);
        serverUrlInput.setSingleLine(true);
        serverUrlInput.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        serverUrlInput.setPadding(
                ReframeTokens.dp(this, 12),
                ReframeTokens.dp(this, 10),
                ReframeTokens.dp(this, 12),
                ReframeTokens.dp(this, 10)
        );
        serverUrlInput.setBackground(createRoundedRect(
                ReframeTokens.COLOR_APP_BG,
                ReframeTokens.dp(this, ReframeTokens.BUTTON_RADIUS_DP),
                Math.max(1, ReframeTokens.dp(this, ReframeTokens.BORDER_WIDTH_DP)),
                ReframeTokens.COLOR_BORDER
        ));
        serverCard.addView(serverUrlInput, fullWidthMarginTop(10));

        LinearLayout presetRow = new LinearLayout(this);
        presetRow.setOrientation(LinearLayout.HORIZONTAL);
        TextView usbBtn = createButton(
                "USB 127.0.0.1",
                ReframeTokens.COLOR_SURFACE_ELEVATED,
                ReframeTokens.COLOR_BORDER,
                ReframeTokens.COLOR_TEXT_SECONDARY
        );
        usbBtn.setOnClickListener(v -> serverUrlInput.setText(AppPrefs.DEFAULT_SERVER_URL));
        presetRow.addView(usbBtn, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

        TextView emuBtn = createButton(
                "Emulator 10.0.2.2",
                ReframeTokens.COLOR_SURFACE_ELEVATED,
                ReframeTokens.COLOR_BORDER,
                ReframeTokens.COLOR_TEXT_SECONDARY
        );
        emuBtn.setOnClickListener(v -> serverUrlInput.setText(AppPrefs.EMULATOR_SERVER_URL));
        LinearLayout.LayoutParams emuLp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f);
        emuLp.setMarginStart(ReframeTokens.dp(this, 8));
        presetRow.addView(emuBtn, emuLp);
        serverCard.addView(presetRow, fullWidthMarginTop(8));

        TextView pingBtn = createButton(
                "Save & Ping Server",
                ReframeTokens.COLOR_L3_BG,
                ReframeTokens.COLOR_L3_BG,
                ReframeTokens.COLOR_L3_TEXT
        );
        pingBtn.setOnClickListener(v -> saveAndPingServer());
        serverCard.addView(pingBtn, fullWidthMarginTop(10));

        serverStatusText = createBodyText("Not checked yet.");
        serverStatusText.setTextColor(ReframeTokens.COLOR_TEXT_MUTED);
        serverStatusText.setTextSize(ReframeTokens.TEXT_META_SP);
        serverStatusText.setPadding(0, ReframeTokens.dp(this, 8), 0, 0);
        serverCard.addView(serverStatusText);
        root.addView(serverCard, cardLayoutParams());

        // Card 4: Dev remote Stage 1 toggle (OFF by default).
        LinearLayout devCard = createCard();
        devStage1Switch = new Switch(this);
        devStage1Switch.setText("Dev: Use local server Groq Stage 1 (sends 5s CC to local server)");
        devStage1Switch.setTextColor(ReframeTokens.COLOR_TEXT_PRIMARY);
        devStage1Switch.setTextSize(ReframeTokens.TEXT_BODY_SP);
        devStage1Switch.setChecked(prefs.isDevRemoteStage1Enabled());
        devStage1Switch.setOnCheckedChangeListener((buttonView, isChecked) -> {
            prefs.setDevRemoteStage1Enabled(isChecked);
            notifyService();
        });
        devCard.addView(devStage1Switch, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));

        TextView privacyNote = createBodyText(
                "Privacy default (OFF): raw closed captions stay strictly on-device. "
                        + "Only @handle and a short claim topic leave the phone when Stage 1 fires."
        );
        privacyNote.setTextColor(ReframeTokens.COLOR_TEXT_MUTED);
        privacyNote.setTextSize(ReframeTokens.TEXT_META_SP);
        privacyNote.setPadding(0, ReframeTokens.dp(this, 8), 0, 0);
        devCard.addView(privacyNote);
        root.addView(devCard, cardLayoutParams());

        // Card 5: Overlay preview buttons.
        LinearLayout previewCard = createCard();
        previewCard.addView(createSectionTitle("Overlay Preview"));

        LinearLayout row1 = new LinearLayout(this);
        row1.setOrientation(LinearLayout.HORIZONTAL);
        TextView btnL3 = createButton("Preview L3", ReframeTokens.COLOR_L3_BG, ReframeTokens.COLOR_L3_BG, ReframeTokens.COLOR_L3_TEXT);
        btnL3.setOnClickListener(v -> broadcastPreset("l3"));
        row1.addView(btnL3, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

        TextView btnL2 = createButton("Preview L2", ReframeTokens.COLOR_L2_BG, ReframeTokens.COLOR_L2_BG, ReframeTokens.COLOR_L2_TEXT);
        btnL2.setOnClickListener(v -> broadcastPreset("l2"));
        LinearLayout.LayoutParams r1bLp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f);
        r1bLp.setMarginStart(ReframeTokens.dp(this, 8));
        row1.addView(btnL2, r1bLp);
        previewCard.addView(row1, fullWidthMarginTop(10));

        LinearLayout row2 = new LinearLayout(this);
        row2.setOrientation(LinearLayout.HORIZONTAL);
        TextView btnL1 = createButton("Preview L1", ReframeTokens.COLOR_L1_BG, ReframeTokens.COLOR_L1_STROKE, ReframeTokens.COLOR_L1_TEXT);
        btnL1.setOnClickListener(v -> broadcastPreset("l1"));
        row2.addView(btnL1, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

        TextView btnL0 = createButton("Preview L0", ReframeTokens.COLOR_SURFACE_ELEVATED, ReframeTokens.COLOR_BORDER, ReframeTokens.COLOR_TEXT_SECONDARY);
        btnL0.setOnClickListener(v -> broadcastPreset("l0"));
        LinearLayout.LayoutParams r2bLp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f);
        r2bLp.setMarginStart(ReframeTokens.dp(this, 8));
        row2.addView(btnL0, r2bLp);
        previewCard.addView(row2, fullWidthMarginTop(8));

        TextView hideBtn = createButton(
                "Hide Preview",
                ReframeTokens.COLOR_APP_BG,
                ReframeTokens.COLOR_BORDER,
                ReframeTokens.COLOR_TEXT_MUTED
        );
        hideBtn.setOnClickListener(v -> broadcastPreset("clear"));
        previewCard.addView(hideBtn, fullWidthMarginTop(8));

        previewHintText = createBodyText("");
        previewHintText.setTextSize(ReframeTokens.TEXT_META_SP);
        previewHintText.setPadding(0, ReframeTokens.dp(this, 8), 0, 0);
        previewCard.addView(previewHintText);
        root.addView(previewCard, cardLayoutParams());

        scroll.addView(root, new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));
        setContentView(scroll);
    }

    @Override
    protected void onResume() {
        super.onResume();
        updateServiceStatus();
        updateModelCard();
        devStage1Switch.setChecked(prefs.isDevRemoteStage1Enabled());
    }

    @Override
    protected void onPause() {
        modelStatusText.removeCallbacks(modelTick);
        super.onPause();
    }

    private void updateModelCard() {
        modelStatusText.removeCallbacks(modelTick);
        ModelStore.State state = modelStore.state();
        String unsupported = modelStore.unsupportedReason();
        String button = "Download model (2.4 GB)";
        switch (state) {
            case READY:
                modelStatusText.setText("Installed. Runs on this phone only; captions are not uploaded.");
                button = "Delete model";
                break;
            case DOWNLOADING:
                modelStatusText.setText("Downloading: " + modelStore.percent() + "%");
                button = "Cancel download";
                break;
            case WAITING:
                modelStatusText.setText("Waiting for Wi-Fi…");
                button = "Cancel download";
                break;
            case UNCHECKED:
                modelStatusText.setText("Checking the download…");
                button = null;
                checkModel();
                break;
            case FAILED:
                modelStatusText.setText("The download failed. Try again.");
                break;
            default:
                modelStatusText.setText(unsupported != null
                        ? unsupported + " You can still tap the edge mark to look up a creator."
                        : "Not installed. Reframe can't spot claims until you download it. Tapping the edge mark still works.");
                button = unsupported != null ? null : button;
        }
        modelButton.setText(button);
        modelButton.setVisibility(button == null ? View.GONE : View.VISIBLE);
        if (state == ModelStore.State.DOWNLOADING || state == ModelStore.State.WAITING) {
            modelStatusText.postDelayed(modelTick, 1000L);
        }
    }

    private void onModelButton() {
        ModelStore.State state = modelStore.state();
        String error = null;
        if (state == ModelStore.State.ABSENT || state == ModelStore.State.FAILED) {
            error = modelStore.startDownload();
        } else {
            modelStore.remove();
            notifyService();
        }
        updateModelCard();
        if (error != null) {
            modelStatusText.setText(error);
        }
    }

    private void checkModel() {
        if (checkingModel) {
            return;
        }
        checkingModel = true;
        new Thread(() -> {
            boolean ok = modelStore.finishDownload() != null;
            runOnUiThread(() -> {
                checkingModel = false;
                updateModelCard();
                if (ok) {
                    notifyService();
                } else {
                    modelStatusText.setText("The download was damaged and has been deleted. Try again.");
                }
            });
        }).start();
    }

    private void notifyService() {
        Intent sync = new Intent(ReframeAccessibilityService.ACTION_SYNC_PREFS);
        sync.setPackage(getPackageName());
        sendBroadcast(sync);
    }

    @Override
    protected void onDestroy() {
        if (pipelineClient != null) {
            pipelineClient.shutdown();
        }
        super.onDestroy();
    }

    private void saveAndPingServer() {
        String saved = prefs.setServerUrl(serverUrlInput.getText().toString());
        serverUrlInput.setText(saved);
        serverStatusText.setText("Pinging " + saved + "/health …");
        serverStatusText.setTextColor(ReframeTokens.COLOR_TEXT_MUTED);
        pipelineClient.checkHealth(saved, (ok, httpCode, bodyOrError) -> runOnUiThread(() -> {
            if (isDestroyed() || isFinishing()) {
                return;
            }
            if (ok) {
                serverStatusText.setText("Connected (HTTP " + httpCode + ") · " + bodyOrError);
                serverStatusText.setTextColor(ReframeTokens.COLOR_SUCCESS);
            } else if (httpCode > 0) {
                serverStatusText.setText("Server returned HTTP " + httpCode + ": " + bodyOrError);
                serverStatusText.setTextColor(ReframeTokens.COLOR_ERROR);
            } else {
                serverStatusText.setText("Unreachable: " + bodyOrError);
                serverStatusText.setTextColor(ReframeTokens.COLOR_ERROR);
            }
        }));
    }

    private void broadcastPreset(String preset) {
        Intent intent = new Intent(ReframeAccessibilityService.ACTION_INJECT_VERDICT);
        intent.setPackage(getPackageName());
        intent.putExtra("preset", preset);
        sendBroadcast(intent);

        if (!isReframeServiceEnabled()) {
            previewHintText.setText("Enable the Reframe Accessibility Service first to preview overlays.");
            previewHintText.setTextColor(ReframeTokens.COLOR_WARNING);
        } else if ("clear".equals(preset)) {
            previewHintText.setText("Sent clear command.");
            previewHintText.setTextColor(ReframeTokens.COLOR_TEXT_MUTED);
        } else {
            previewHintText.setText("Showing " + preset.toUpperCase() + " overlay preview.");
            previewHintText.setTextColor(ReframeTokens.COLOR_SUCCESS);
        }
    }

    private void updateServiceStatus() {
        boolean enabled = isReframeServiceEnabled();
        if (enabled) {
            serviceStatusText.setText("Enabled");
            serviceStatusText.setTextColor(ReframeTokens.COLOR_APP_BG);
            serviceStatusText.setBackground(createRoundedRect(
                    ReframeTokens.COLOR_SUCCESS,
                    ReframeTokens.dp(this, ReframeTokens.PILL_RADIUS_DP),
                    0,
                    0
            ));
            previewHintText.setText("Tap a preset to preview the live overlay.");
            previewHintText.setTextColor(ReframeTokens.COLOR_TEXT_MUTED);
        } else {
            serviceStatusText.setText("Not enabled");
            serviceStatusText.setTextColor(ReframeTokens.COLOR_L3_TEXT);
            serviceStatusText.setBackground(createRoundedRect(
                    ReframeTokens.COLOR_WARNING,
                    ReframeTokens.dp(this, ReframeTokens.PILL_RADIUS_DP),
                    0,
                    0
            ));
            previewHintText.setText("Enable the Reframe Accessibility Service first to preview overlays.");
            previewHintText.setTextColor(ReframeTokens.COLOR_WARNING);
        }
    }

    private boolean isReframeServiceEnabled() {
        int accessibilityEnabled = 0;
        try {
            accessibilityEnabled = Settings.Secure.getInt(
                    getContentResolver(), Settings.Secure.ACCESSIBILITY_ENABLED
            );
        } catch (Settings.SettingNotFoundException ignored) {}
        if (accessibilityEnabled != 1) {
            return false;
        }
        String enabledServices = Settings.Secure.getString(
                getContentResolver(), Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES
        );
        if (enabledServices == null || enabledServices.isEmpty()) {
            return false;
        }
        ComponentName target = new ComponentName(this, ReframeAccessibilityService.class);
        TextUtils.SimpleStringSplitter splitter = new TextUtils.SimpleStringSplitter(':');
        splitter.setString(enabledServices);
        while (splitter.hasNext()) {
            ComponentName cn = ComponentName.unflattenFromString(splitter.next());
            if (target.equals(cn)) {
                return true;
            }
        }
        return false;
    }

    private LinearLayout createCard() {
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        int pad = ReframeTokens.dp(this, 16);
        card.setPadding(pad, pad, pad, pad);
        card.setBackground(createRoundedRect(
                ReframeTokens.COLOR_SURFACE,
                ReframeTokens.dp(this, ReframeTokens.SECTION_RADIUS_DP),
                Math.max(1, ReframeTokens.dp(this, ReframeTokens.BORDER_WIDTH_DP)),
                ReframeTokens.COLOR_BORDER
        ));
        return card;
    }

    private LinearLayout.LayoutParams cardLayoutParams() {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        );
        lp.bottomMargin = ReframeTokens.dp(this, 12);
        return lp;
    }

    private LinearLayout.LayoutParams fullWidthMarginTop(int topDp) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        );
        lp.topMargin = ReframeTokens.dp(this, topDp);
        return lp;
    }

    private TextView createSectionTitle(String text) {
        TextView tv = new TextView(this);
        tv.setText(text);
        tv.setTextColor(ReframeTokens.COLOR_TEXT_PRIMARY);
        tv.setTextSize(ReframeTokens.TEXT_SECTION_SP);
        tv.setTypeface(Typeface.create("sans-serif-medium", Typeface.BOLD));
        return tv;
    }

    private TextView createBodyText(String text) {
        TextView tv = new TextView(this);
        tv.setText(text);
        tv.setTextColor(ReframeTokens.COLOR_TEXT_SECONDARY);
        tv.setTextSize(ReframeTokens.TEXT_BODY_SP);
        tv.setLineSpacing(ReframeTokens.dp(this, 2), 1.0f);
        return tv;
    }

    private TextView createButton(String text, int bgColor, int strokeColor, int textColor) {
        TextView btn = new TextView(this);
        btn.setText(text);
        btn.setTextColor(textColor);
        btn.setTextSize(ReframeTokens.TEXT_BADGE_SP);
        btn.setTypeface(Typeface.create("sans-serif-medium", Typeface.BOLD));
        btn.setGravity(Gravity.CENTER);
        btn.setClickable(true);
        btn.setPadding(
                ReframeTokens.dp(this, 12),
                ReframeTokens.dp(this, 11),
                ReframeTokens.dp(this, 12),
                ReframeTokens.dp(this, 11)
        );
        btn.setBackground(createRoundedRect(
                bgColor,
                ReframeTokens.dp(this, ReframeTokens.BUTTON_RADIUS_DP),
                Math.max(1, ReframeTokens.dp(this, ReframeTokens.BORDER_WIDTH_DP)),
                strokeColor
        ));
        return btn;
    }

    private static GradientDrawable createRoundedRect(int fillColor, int radiusPx, int strokeWidthPx, int strokeColor) {
        GradientDrawable d = new GradientDrawable();
        d.setShape(GradientDrawable.RECTANGLE);
        d.setColor(fillColor);
        d.setCornerRadius(radiusPx);
        if (strokeWidthPx > 0) {
            d.setStroke(strokeWidthPx, strokeColor);
        }
        return d;
    }
}

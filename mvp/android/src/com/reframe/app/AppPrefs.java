package com.reframe.app;

import android.content.Context;
import android.content.SharedPreferences;

/**
 * Local SharedPreferences wrapper for server endpoint and opt-in dev Stage 1 toggle.
 */
public final class AppPrefs {
    public static final String PREFS_NAME = "reframe_mvp_prefs";
    public static final String KEY_SERVER_URL = "server_url";
    public static final String KEY_DEV_REMOTE_STAGE1 = "dev_remote_stage1";

    public static final String DEFAULT_SERVER_URL = "http://127.0.0.1:8765";
    public static final String EMULATOR_SERVER_URL = "http://10.0.2.2:8765";
    public static final boolean DEFAULT_DEV_REMOTE_STAGE1 = false;

    private final SharedPreferences prefs;

    public AppPrefs(Context context) {
        this.prefs = context.getApplicationContext().getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
    }

    public String getServerUrl() {
        String raw = prefs.getString(KEY_SERVER_URL, DEFAULT_SERVER_URL);
        return normalizeUrl(raw);
    }

    public String setServerUrl(String rawUrl) {
        String normalized = normalizeUrl(rawUrl);
        prefs.edit().putString(KEY_SERVER_URL, normalized).apply();
        return normalized;
    }

    public boolean isDevRemoteStage1Enabled() {
        return prefs.getBoolean(KEY_DEV_REMOTE_STAGE1, DEFAULT_DEV_REMOTE_STAGE1);
    }

    public void setDevRemoteStage1Enabled(boolean enabled) {
        prefs.edit().putBoolean(KEY_DEV_REMOTE_STAGE1, enabled).apply();
    }

    public static String normalizeUrl(String rawUrl) {
        if (rawUrl == null) {
            return DEFAULT_SERVER_URL;
        }
        String trimmed = rawUrl.trim();
        if (trimmed.isEmpty()) {
            return DEFAULT_SERVER_URL;
        }
        while (trimmed.endsWith("/")) {
            trimmed = trimmed.substring(0, trimmed.length() - 1);
        }
        return trimmed.isEmpty() ? DEFAULT_SERVER_URL : trimmed;
    }
}

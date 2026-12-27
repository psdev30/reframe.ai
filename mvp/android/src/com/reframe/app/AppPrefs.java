package com.reframe.app;

import android.content.Context;
import android.content.SharedPreferences;

/**
 * Local SharedPreferences wrapper for the Stage 2 server endpoint.
 */
public final class AppPrefs {
    public static final String PREFS_NAME = "reframe_mvp_prefs";
    public static final String KEY_SERVER_URL = "server_url";

    public static final String DEFAULT_SERVER_URL = PipelineClient.DEFAULT_SERVER_URL;
    public static final String EMULATOR_SERVER_URL = "http://10.0.2.2:8765";

    private final SharedPreferences prefs;

    public AppPrefs(Context context) {
        this.prefs = context.getApplicationContext().getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
    }

    public String getServerUrl() {
        String raw = prefs.getString(KEY_SERVER_URL, DEFAULT_SERVER_URL);
        return PipelineClient.normalizeUrl(raw);
    }

    public String setServerUrl(String rawUrl) {
        String normalized = PipelineClient.normalizeUrl(rawUrl);
        prefs.edit().putString(KEY_SERVER_URL, normalized).apply();
        return normalized;
    }
}

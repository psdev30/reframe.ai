package com.reframe.app;

import android.app.ActivityManager;
import android.app.DownloadManager;
import android.content.Context;
import android.content.SharedPreferences;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;

import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;

/** Downloads the claim-detection model once, checks it, and says where it is. */
final class ModelStore {
    // Gemma 4 E2B, Apache-2.0. Compared in spikes/claim-first-pipeline/results-stage1-ondevice.md.
    // The revision and checksum are pinned, so a changed upload is refused.
    private static final String FILE_NAME = "gemma-4-E2B-it.litertlm";
    private static final String URL =
            "https://huggingface.co/litert-community/gemma-4-E2B-it-litert-lm/resolve/"
            + "c6a1202a829ddd234650c1adaebfa7215c935c8b/" + FILE_NAME;
    private static final long SIZE_BYTES = 2_481_831_936L;
    private static final String SHA_256 =
            "3bbd6af6e175fec302cf1a0ebbbf13a0dd15a446215e20abec980042d9f27415";

    private static final long MIN_RAM_BYTES = 5_500_000_000L;
    private static final long SPARE_BYTES = 1_000_000_000L;
    private static final String KEY_DOWNLOAD_ID = "model_download_id";
    private static final String KEY_BAD_STARTS = "model_bad_starts";

    enum State { ABSENT, WAITING, DOWNLOADING, UNCHECKED, READY, FAILED }

    private final Context context;
    private final DownloadManager downloads;
    private final SharedPreferences prefs;

    ModelStore(Context context) {
        this.context = context.getApplicationContext();
        this.downloads = (DownloadManager) context.getSystemService(Context.DOWNLOAD_SERVICE);
        this.prefs = this.context.getSharedPreferences(AppPrefs.PREFS_NAME, Context.MODE_PRIVATE);
    }

    /** Null if this phone can run the model, otherwise the reason it cannot. */
    String unsupportedReason() {
        if (Build.SUPPORTED_64_BIT_ABIS.length == 0) {
            return "This phone's processor is too old for the model.";
        }
        ActivityManager.MemoryInfo memory = new ActivityManager.MemoryInfo();
        ((ActivityManager) context.getSystemService(Context.ACTIVITY_SERVICE)).getMemoryInfo(memory);
        return memory.totalMem < MIN_RAM_BYTES ? "The model needs a phone with 6 GB of memory or more." : null;
    }

    /** The checked model file, or null. The final name exists only after the checksum passed. */
    File modelFile() {
        File file = file(FILE_NAME);
        return file != null && file.length() == SIZE_BYTES ? file : null;
    }

    State state() {
        if (modelFile() != null) {
            return State.READY;
        }
        long[] row = queryDownload();
        if (row == null) {
            return State.ABSENT;
        }
        switch ((int) row[0]) {
            case DownloadManager.STATUS_SUCCESSFUL:
                return State.UNCHECKED;
            case DownloadManager.STATUS_FAILED:
                return State.FAILED;
            case DownloadManager.STATUS_RUNNING:
                return State.DOWNLOADING;
            default:
                return State.WAITING;
        }
    }

    int percent() {
        long[] row = queryDownload();
        return row == null ? 0 : (int) (100 * Math.max(0, row[1]) / SIZE_BYTES);
    }

    /** Starts the Wi-Fi-only download. Returns null, or the reason it could not start. */
    String startDownload() {
        File part = file(FILE_NAME + ".part");
        if (part == null) {
            return "Phone storage is not available right now.";
        }
        remove();
        if (part.getParentFile().getUsableSpace() < SIZE_BYTES + SPARE_BYTES) {
            return "Not enough free space. The model needs about 3.5 GB free.";
        }
        long id = downloads.enqueue(new DownloadManager.Request(Uri.parse(URL))
                .setTitle("Reframe claim detection model")
                .setAllowedOverMetered(false)
                .setDestinationInExternalFilesDir(context, null, part.getName()));
        prefs.edit().putLong(KEY_DOWNLOAD_ID, id).apply();
        return null;
    }

    /** Cancels any download and deletes the model. */
    void remove() {
        long id = prefs.getLong(KEY_DOWNLOAD_ID, -1L);
        if (id != -1L) {
            downloads.remove(id);
        }
        deleteQuietly(file(FILE_NAME + ".part"));
        deleteQuietly(file(FILE_NAME));
        prefs.edit().remove(KEY_DOWNLOAD_ID).remove(KEY_BAD_STARTS).apply();
    }

    /**
     * Checks a finished download and puts it in place. Reads 2.4 GB, so never call it on the main
     * thread. A file that fails the check is deleted.
     */
    File finishDownload() {
        synchronized (ModelStore.class) { // The app screen and the service may both get here.
            if (state() != State.UNCHECKED) {
                return modelFile();
            }
            File part = file(FILE_NAME + ".part");
            try {
                if (part != null && part.length() == SIZE_BYTES && SHA_256.equals(sha256(part))
                        && part.renameTo(file(FILE_NAME))) {
                    return modelFile();
                }
            } catch (IOException unreadable) {
                // Handled below like any other bad file.
            }
            remove();
            return null;
        }
    }

    /**
     * How many starts in a row never finished. A graphics driver can kill the whole app, so the
     * count is written to disk before each start: after one, use the CPU; after two, give up.
     */
    int badStarts() {
        return prefs.getInt(KEY_BAD_STARTS, 0);
    }

    void setBadStarts(int count) {
        prefs.edit().putInt(KEY_BAD_STARTS, count).commit();
    }

    private File file(String name) {
        File dir = context.getExternalFilesDir(null);
        return dir == null ? null : new File(dir, name);
    }

    /** {status, bytes so far}, or null when there is no download. */
    private long[] queryDownload() {
        long id = prefs.getLong(KEY_DOWNLOAD_ID, -1L);
        if (id == -1L) {
            return null;
        }
        try (Cursor c = downloads.query(new DownloadManager.Query().setFilterById(id))) {
            if (c == null || !c.moveToFirst()) {
                return null;
            }
            return new long[]{
                    c.getLong(c.getColumnIndexOrThrow(DownloadManager.COLUMN_STATUS)),
                    c.getLong(c.getColumnIndexOrThrow(DownloadManager.COLUMN_BYTES_DOWNLOADED_SO_FAR))};
        }
    }

    private static void deleteQuietly(File file) {
        if (file != null && file.exists()) {
            file.delete();
        }
    }

    private static String sha256(File file) throws IOException {
        MessageDigest digest;
        try {
            digest = MessageDigest.getInstance("SHA-256");
        } catch (NoSuchAlgorithmException e) {
            throw new IOException(e);
        }
        byte[] buffer = new byte[1 << 20];
        try (InputStream in = new FileInputStream(file)) {
            for (int n = in.read(buffer); n >= 0; n = in.read(buffer)) {
                digest.update(buffer, 0, n);
            }
        }
        StringBuilder hex = new StringBuilder();
        for (byte b : digest.digest()) {
            hex.append(String.format("%02x", b));
        }
        return hex.toString();
    }
}

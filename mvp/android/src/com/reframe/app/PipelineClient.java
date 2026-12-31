package com.reframe.app;

import com.reframe.app.core.ContractJson;
import com.reframe.app.core.MiniJson;
import com.reframe.app.core.ReelDwellController;
import com.reframe.app.core.Stage1TriageOutput;
import com.reframe.app.core.Stage2Verdict;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.ThreadFactory;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;

/**
 * Lightweight HttpURLConnection client for the local Stage 2 bridge server. No android.* imports:
 * the Mac app runs this same class.
 */
public final class PipelineClient {
    public static final String DEFAULT_SERVER_URL = "http://127.0.0.1:8765";
    public static final int CONNECT_TIMEOUT_MS = 3000;
    // The server checks registries, then researches on the web. Swiping away cancels sooner.
    public static final int READ_TIMEOUT_MS = 20000;
    public static final int CLAIM_TIMEOUT_MS = 8000;

    private static final int MAX_RESPONSE_BYTES = 256 * 1024;

    public interface HealthCallback {
        void onResult(boolean ok, int httpCode, String bodyOrError);
    }

    public interface VerdictCallback {
        /** A finding that is ready while the lookup goes on. onSuccess or onError still follows. */
        void onFirst(Stage2Verdict verdict);
        void onSuccess(Stage2Verdict verdict);
        void onError(String error);
    }

    private final ExecutorService executor;
    private final ExecutorService cancelExecutor;

    public PipelineClient() {
        this.executor = Executors.newFixedThreadPool(2, new DaemonThreadFactory("reframe-http"));
        this.cancelExecutor = Executors.newSingleThreadExecutor(new DaemonThreadFactory("reframe-cancel"));
    }

    public void checkHealth(String baseUrl, HealthCallback cb) {
        final String endpoint = normalizeUrl(baseUrl) + "/health";
        executor.execute(() -> {
            HttpURLConnection conn = null;
            try {
                conn = openConnection(endpoint, "GET");
                int code = conn.getResponseCode();
                String body = readBody(conn, code);
                boolean ok = code >= 200 && code < 300;
                cb.onResult(ok, code, body);
            } catch (Exception e) {
                cb.onResult(false, -1, describeError(e));
            } finally {
                closeQuietly(conn);
            }
        });
    }

    /**
     * Asks the server whether a Reel says something worth looking up. Blocks. This is the only
     * request that carries a caption or speech.
     *
     * @throws IOException with only the kind of problem as its message, never what was said
     */
    public String checkClaim(
            String baseUrl, String handle, String displayName, String caption, String speech, String visitId,
            int secondsIn)
            throws IOException {
        Map<String, Object> reel = new LinkedHashMap<>();
        reel.put("handle", handle);
        reel.put("name", displayName);
        reel.put("caption", caption);
        reel.put("speech", speech);
        reel.put("visit", visitId);
        reel.put("seconds_in", secondsIn);
        HttpURLConnection conn = openConnection(normalizeUrl(baseUrl) + "/v1/claim", "POST");
        try {
            conn.setReadTimeout(CLAIM_TIMEOUT_MS); // The check for the next Reel waits behind this one.
            writeJsonBody(conn, MiniJson.stringify(reel));
            int code = conn.getResponseCode();
            String body = readBody(conn, code);
            if (code != 200) {
                throw new IOException(errorKind(body));
            }
            return body;
        } catch (java.net.SocketTimeoutException e) {
            throw new IOException("TimeoutError");
        } finally {
            closeQuietly(conn);
        }
    }

    private static String errorKind(String body) {
        try {
            return String.valueOf(MiniJson.parseObject(body).get("error"));
        } catch (RuntimeException e) {
            return "unknown";
        }
    }

    public ReelDwellController.Cancellable investigate(
            String baseUrl,
            Stage1TriageOutput triage,
            VerdictCallback cb
    ) {
        final String endpoint = normalizeUrl(baseUrl) + "/v1/investigate";
        final String payload = ContractJson.serializeStage1(triage);
        final RequestHandle handle = new RequestHandle(cancelExecutor);

        executor.execute(() -> {
            if (handle.isCancelled()) {
                return;
            }
            HttpURLConnection conn = null;
            Stage2Verdict[] first = new Stage2Verdict[1];
            try {
                conn = openConnection(endpoint, "POST");
                conn.setRequestProperty("Accept", "application/x-ndjson, application/json");
                handle.attach(conn);
                if (handle.isCancelled()) {
                    return;
                }
                writeJsonBody(conn, payload);
                int code = conn.getResponseCode();
                String body = readBody(conn, code, line -> {
                    Stage2Verdict early = ContractJson.parseStage2Verdict(line);
                    if (!handle.isCancelled()) {
                        first[0] = early;
                        cb.onFirst(early);
                    }
                });
                if (handle.isCancelled()) {
                    return;
                }
                if (code < 200 || code >= 300) {
                    cb.onError("HTTP " + code + (body.isEmpty() ? "" : ": " + truncate(body, 200)));
                    return;
                }
                // Cut off after the first finding: that one still stands.
                Stage2Verdict verdict = first[0] != null && body.trim().isEmpty()
                        ? first[0] : ContractJson.parseStage2Verdict(body);
                if (!handle.isCancelled()) {
                    cb.onSuccess(verdict);
                }
            } catch (Exception e) {
                if (handle.isCancelled()) {
                    return;
                }
                if (first[0] != null) {
                    cb.onSuccess(first[0]);
                } else {
                    cb.onError(describeError(e));
                }
            } finally {
                handle.detach();
                closeQuietly(conn);
            }
        });
        return handle;
    }

    public static String normalizeUrl(String rawUrl) {
        String trimmed = rawUrl == null ? "" : rawUrl.trim();
        while (trimmed.endsWith("/")) {
            trimmed = trimmed.substring(0, trimmed.length() - 1);
        }
        return trimmed.isEmpty() ? DEFAULT_SERVER_URL : trimmed;
    }

    public void shutdown() {
        executor.shutdownNow();
        cancelExecutor.shutdownNow();
    }

    private static HttpURLConnection openConnection(String endpoint, String method) throws IOException {
        URL url = java.net.URI.create(endpoint).toURL();
        HttpURLConnection conn = (HttpURLConnection) url.openConnection();
        conn.setRequestMethod(method);
        conn.setConnectTimeout(CONNECT_TIMEOUT_MS);
        conn.setReadTimeout(READ_TIMEOUT_MS);
        conn.setUseCaches(false);
        conn.setRequestProperty("Accept", "application/json");
        conn.setRequestProperty("Connection", "close");
        if ("POST".equals(method)) {
            conn.setDoOutput(true);
            conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
        }
        return conn;
    }

    private static void writeJsonBody(HttpURLConnection conn, String payload) throws IOException {
        byte[] bytes = payload.getBytes(StandardCharsets.UTF_8);
        conn.setFixedLengthStreamingMode(bytes.length);
        try (OutputStream out = conn.getOutputStream()) {
            out.write(bytes);
            out.flush();
        }
    }

    private static String readBody(HttpURLConnection conn, int code) throws IOException {
        return readBody(conn, code, null);
    }

    /** Returns the body. With onLine, each line that ends in a line break goes there at once instead. */
    private static String readBody(HttpURLConnection conn, int code, java.util.function.Consumer<String> onLine)
            throws IOException {
        InputStream stream = (code >= 200 && code < 400) ? conn.getInputStream() : conn.getErrorStream();
        if (stream == null) {
            return "";
        }
        try (InputStream in = stream; ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buf = new byte[4096];
            int total = 0;
            int read;
            while ((read = in.read(buf)) != -1) {
                total += read;
                if (total > MAX_RESPONSE_BYTES) {
                    throw new IOException("Response exceeded " + MAX_RESPONSE_BYTES + " bytes");
                }
                for (int i = 0; i < read; i++) {
                    if (buf[i] != '\n' || onLine == null) {
                        out.write(buf[i]);
                    } else if (out.size() > 0) {
                        onLine.accept(new String(out.toByteArray(), StandardCharsets.UTF_8));
                        out.reset();
                    }
                }
            }
            return new String(out.toByteArray(), StandardCharsets.UTF_8);
        }
    }

    private static void closeQuietly(HttpURLConnection conn) {
        if (conn != null) {
            try {
                conn.disconnect();
            } catch (Exception ignored) {}
        }
    }

    private static String describeError(Exception e) {
        String msg = e.getMessage();
        if (msg == null || msg.trim().isEmpty()) {
            return e.getClass().getSimpleName();
        }
        return e.getClass().getSimpleName() + ": " + msg;
    }

    private static String truncate(String s, int maxLen) {
        if (s.length() <= maxLen) {
            return s;
        }
        return s.substring(0, maxLen) + "…";
    }

    private static final class RequestHandle implements ReelDwellController.Cancellable {
        private final ExecutorService disconnectExecutor;
        private final AtomicBoolean cancelled = new AtomicBoolean(false);
        private final AtomicReference<HttpURLConnection> connRef = new AtomicReference<>();

        RequestHandle(ExecutorService disconnectExecutor) {
            this.disconnectExecutor = disconnectExecutor;
        }

        void attach(HttpURLConnection conn) {
            connRef.set(conn);
            if (cancelled.get()) {
                disconnectAsync(conn);
            }
        }

        void detach() {
            connRef.set(null);
        }

        boolean isCancelled() {
            return cancelled.get();
        }

        @Override
        public void cancel() {
            if (cancelled.compareAndSet(false, true)) {
                HttpURLConnection conn = connRef.getAndSet(null);
                if (conn != null) {
                    disconnectAsync(conn);
                }
            }
        }

        private void disconnectAsync(HttpURLConnection conn) {
            try {
                disconnectExecutor.execute(() -> closeQuietly(conn));
            } catch (Exception ignored) {
                // Executor already shut down during service teardown.
            }
        }
    }

    private static final class DaemonThreadFactory implements ThreadFactory {
        private final String prefix;
        private int next = 1;

        DaemonThreadFactory(String prefix) {
            this.prefix = prefix;
        }

        @Override
        public synchronized Thread newThread(Runnable r) {
            Thread t = new Thread(r, prefix + "-" + (next++));
            t.setDaemon(true);
            return t;
        }
    }
}

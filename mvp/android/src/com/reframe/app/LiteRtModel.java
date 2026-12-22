package com.reframe.app;

import com.google.ai.edge.litertlm.Backend;
import com.google.ai.edge.litertlm.Content;
import com.google.ai.edge.litertlm.Contents;
import com.google.ai.edge.litertlm.Conversation;
import com.google.ai.edge.litertlm.ConversationConfig;
import com.google.ai.edge.litertlm.Engine;
import com.google.ai.edge.litertlm.EngineConfig;
import com.google.ai.edge.litertlm.LogSeverity;
import com.google.ai.edge.litertlm.Message;
import com.google.ai.edge.litertlm.ResponseFormat;
import com.google.ai.edge.litertlm.SamplerConfig;
import com.google.ai.edge.litertlm.ThinkingConfig;
import com.reframe.app.core.LocalModel;
import com.reframe.app.core.NativeText;

import java.util.Collections;

/**
 * Runs a downloaded .litertlm model with Google's LiteRT-LM. No android.* imports, so the same
 * class runs on a desktop JVM (see bench_phone_model.sh).
 *
 * Call {@link #load}, {@link #generate} and {@link #close} from one worker thread.
 */
public final class LiteRtModel implements LocalModel, AutoCloseable {
    private static final int MAX_TOKENS = 1024;
    private static final int MAX_ANSWER_TOKENS = 128;

    private volatile Engine engine;
    private volatile String backendName = "none";

    /** Falls back from GPU to CPU. Throws if neither can run the model. */
    public void load(String modelPath, String cacheDir, boolean tryGpu) {
        if (engine != null) {
            return;
        }
        // The runtime must not write prompts, which hold captions, to the system log.
        Engine.Companion.setNativeMinLogSeverity(LogSeverity.ERROR);
        if (tryGpu) {
            try {
                engine = start(modelPath, new Backend.GPU(), cacheDir);
                backendName = "gpu";
                return;
            } catch (RuntimeException gpuUnavailable) {
                // The CPU is slower but runs on every supported phone.
            }
        }
        engine = start(modelPath, new Backend.CPU(), cacheDir);
        backendName = "cpu";
    }

    private static Engine start(String modelPath, Backend backend, String cacheDir) {
        Engine e = new Engine(new EngineConfig(
                modelPath, backend, null, null, MAX_TOKENS, null, cacheDir));
        try {
            e.initialize();
            return e;
        } catch (RuntimeException failed) {
            try {
                e.close();
            } catch (RuntimeException ignored) {
                // Closing an engine that never started may fail; the first error matters.
            }
            throw failed;
        }
    }

    @Override
    public String name() {
        return "litert_" + backendName;
    }

    @Override
    public boolean isReady() {
        return engine != null;
    }

    @Override
    public String generate(String systemPrompt, String userPrompt, String pattern) {
        ConversationConfig config = new ConversationConfig(
                Contents.Companion.of(NativeText.clean(systemPrompt)),
                Collections.<Message>emptyList(),
                Collections.emptyList(),
                new SamplerConfig(1, 1.0, 0.0, 0),
                false, null, Collections.<String, Object>emptyMap(), null, false,
                MAX_ANSWER_TOKENS, new ThinkingConfig(false), true);
        try (Conversation conversation = engine.createConversation(config)) {
            Message reply = conversation.sendMessage(
                    NativeText.clean(userPrompt), Collections.<String, Object>emptyMap(), null, null, null,
                    MAX_ANSWER_TOKENS, new ThinkingConfig(false),
                    ResponseFormat.Companion.regex(pattern));
            StringBuilder sb = new StringBuilder();
            for (Content part : reply.getContents().getContents()) {
                if (part instanceof Content.Text) {
                    sb.append(((Content.Text) part).getText());
                }
            }
            return sb.toString();
        }
    }

    @Override
    public void close() {
        Engine e = engine;
        engine = null;
        if (e != null) {
            e.close();
        }
    }
}

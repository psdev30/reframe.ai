package com.reframe.app.core;

/** A text model running on this phone. Calls block, so use them from a worker thread. */
public interface LocalModel {
    /** Short identifier for diagnostics. */
    String name();

    /** True once the model is loaded and can answer. */
    boolean isReady();

    /**
     * @param pattern regular expression the whole answer is constrained to
     * @return the model's answer
     */
    String generate(String systemPrompt, String userPrompt, String pattern);
}

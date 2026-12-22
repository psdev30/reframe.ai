package com.reframe.app.core;

import java.text.Normalizer;

/** Makes text safe to hand to native code. */
public final class NativeText {
    private NativeText() {
    }

    /**
     * Drops emoji and other characters outside Unicode's basic plane. Java hands them to native
     * code as broken UTF-8, which made LiteRT-LM abort the whole process. Styled letters become
     * plain ones first, so names written in them survive.
     */
    public static String clean(String text) {
        String plain = Normalizer.normalize(text, Normalizer.Form.NFKC);
        StringBuilder sb = new StringBuilder(plain.length());
        for (int i = 0; i < plain.length(); i++) {
            char c = plain.charAt(i);
            if (!Character.isSurrogate(c) && c != '\0') {
                sb.append(c);
            }
        }
        return sb.toString();
    }
}

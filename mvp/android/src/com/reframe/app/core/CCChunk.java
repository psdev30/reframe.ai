package com.reframe.app.core;

/**
 * A single live native Instagram Closed Caption event observed on-device.
 */
public final class CCChunk {
    public final double tSec;
    public final String text;

    public CCChunk(double tSec, String text) {
        if (Double.isNaN(tSec) || Double.isInfinite(tSec) || tSec < 0.0) {
            this.tSec = 0.0;
        } else {
            this.tSec = tSec;
        }
        this.text = text == null ? "" : text;
    }
}

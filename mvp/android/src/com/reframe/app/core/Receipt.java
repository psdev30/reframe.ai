package com.reframe.app.core;

/**
 * A single verifiable, dated primary receipt backing a Stage 2 finding.
 */
public final class Receipt {
    public final String title;
    public final String sourceType;
    public final String url;
    public final String date;
    public final String detail;

    public Receipt(String title, String sourceType, String url, String date, String detail) {
        this.title = title == null ? "" : title;
        this.sourceType = sourceType == null ? "" : sourceType;
        this.url = url == null ? "" : url;
        this.date = date == null ? "" : date;
        this.detail = detail == null ? "" : detail;
    }
}

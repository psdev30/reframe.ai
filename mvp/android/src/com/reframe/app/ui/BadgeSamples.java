package com.reframe.app.ui;

import com.reframe.app.core.ClaimContext;
import com.reframe.app.core.Receipt;
import com.reframe.app.core.Stage2Verdict;

import java.util.Arrays;
import java.util.Collections;
import java.util.List;

/** Made-up findings, to see how the badge looks and moves. The same ones as the Mac's run.sh --demo. */
public final class BadgeSamples {
    private BadgeSamples() {}

    private static final List<Receipt> TEAM = Collections.singletonList(source(
            "Company team page", "company_page", "Lists them as co-founder since 2022."));

    /** Null if there is no sample with this name. */
    public static Stage2Verdict named(String name) {
        switch (name) {
            case "claim":
                return claim("No thyroid trials", "corrected",
                        "No trial in people has tested celery juice for thyroid problems. Standard treatment is well studied.",
                        source("Review of celery studies", "study", "Looked at 14 small studies. None measured thyroid function."));
            case "gray":
                return claim("Short walks help too", "defensible",
                        "Walking 7,000 steps a day is linked to most of the benefit. The 10,000 figure began as an advert.",
                        source("Daily steps and health", "study", "Benefits level off at about 7,000 steps."));
            case "tie":
                return new Stage2Verdict(3, "Sleep gummy co-founder",
                        "Co-founded Made-Up Gummies, which sells the product in this Reel (2022 to now).",
                        TEAM, "ownership", true, true, null);
            case "both":
                return new Stage2Verdict(3, "Sells lectin blocker", "Founded a company that sells a lectin blocker.",
                        TEAM, "ownership", false, true, null,
                        new ClaimContext("Peas are low in lectins",
                                "Cooking removes nearly all the lectins in peas, and eating them is linked to better heart health.",
                                "health", "corrected", Collections.singletonList(source("Lectins in cooked legumes", "study",
                                "Boiling for 10 minutes removed almost all of it."))), true);
            case "several":
                return claim("Several claims need context", "corrected",
                        "• Health agencies do not recommend routine mold testing, and no standard says how much is acceptable.\n"
                                + "• Houseplants clean too little air to matter in a normal room.\n"
                                + "• Most new paint stops giving off strong fumes within days, not years.",
                        source("Mold at home: questions and answers", "government", "Says testing is rarely needed."),
                        source("Houseplants and indoor air", "study", "A room would need hundreds of plants."),
                        source("Paint fumes over time", "study", "Measured rooms for 60 days after painting."));
            default:
                return null;
        }
    }

    private static Stage2Verdict claim(String badge, String finding, String takeaway, Receipt... sources) {
        return new Stage2Verdict(0, null, "", null, "none", false, false, null,
                new ClaimContext(badge, takeaway, "health", finding, Arrays.asList(sources)), false);
    }

    private static Receipt source(String title, String kind, String detail) {
        return new Receipt(title, kind, "https://example.com/source", "2026", detail);
    }
}

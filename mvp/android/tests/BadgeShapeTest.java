import com.reframe.app.ui.BadgeShape;

import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** The badge's shape and colors, which need no phone. Run with the path to the Mac app's badge.css. */
public final class BadgeShapeTest {
    private static int checks = 0;

    public static void main(String[] args) throws Exception {
        String css = new String(Files.readAllBytes(Paths.get(args[0])), "UTF-8");
        sameColorsAsTheMac(css);
        sameRoundedShapeAsTheMac(css);
        wordsCanBeRead();
        growsFromTheBadge();
        neverShrinksWhileOpening();
        titleFitsBesideTheCloseButton();
        cardStaysOnTheScreen();
        System.out.println("BadgeShapeTest: " + checks + " checks passed");
    }

    private static void sameColorsAsTheMac(String css) {
        Object[][] pairs = {
                {"card", BadgeShape.CARD}, {"row", BadgeShape.ROW}, {"text", BadgeShape.TEXT}, {"text-2", BadgeShape.TEXT_2},
                {"muted", BadgeShape.MUTED}, {"link", BadgeShape.LINK}, {"good", BadgeShape.GOOD},
                {"high", BadgeShape.fill("high")}, {"on-high", BadgeShape.on("high")},
                {"medium", BadgeShape.fill("medium")}, {"on-medium", BadgeShape.on("medium")},
                {"low", BadgeShape.fill("low")}, {"on-low", BadgeShape.on("low")},
        };
        for (Object[] pair : pairs) {
            Matcher found = Pattern.compile("--" + pair[0] + ": #([0-9a-f]{6});").matcher(css);
            check(found.find(), "badge.css has no --" + pair[0]);
            check(("ff" + found.group(1)).equals(Integer.toHexString((Integer) pair[1])), pair[0] + " differs from the Mac");
        }
    }

    private static void sameRoundedShapeAsTheMac(String css) {
        Matcher round = Pattern.compile("clip-path: inset\\(.* round (\\d+)px\\)").matcher(css);
        BadgeShape shape = new BadgeShape(BadgeShape.CARD_WIDTH, 400, BadgeShape.LEAST_WIDTH,
                BadgeShape.CLOSED_HEIGHT, BadgeShape.CLOSED_HEIGHT + BadgeShape.HEAD_EXTRA);
        for (int open = 0; open <= 1; open++) { // The badge's rounding comes first in the file, then the card's.
            check(round.find(), "badge.css does not say how round it is");
            check(shape.radius(open) == Integer.parseInt(round.group(1)), "the rounding differs from the Mac at " + open);
        }
        check(shape.radius(0) * 2 == shape.bottom(0), "the badge's ends are half circles");
        check(css.contains("--closed: " + BadgeShape.CLOSED_HEIGHT + "px; --head: " + Math.round(shape.head(1)) + "px"), "heights differ");
        check(css.contains("width: min(" + BadgeShape.CARD_WIDTH + "px") && css.contains("min-width: " + BadgeShape.LEAST_WIDTH + "px"), "widths differ");
    }

    private static void wordsCanBeRead() {
        for (String severity : new String[]{"high", "medium"}) { // The owner's choice (D180). The Mac must match, above.
            check(BadgeShape.on(severity) == 0xFF000000, severity + " words are not black");
        }
        for (String severity : new String[]{"high", "medium", "low"}) {
            check(contrast(BadgeShape.fill(severity), BadgeShape.on(severity)) >= 4.5, severity + " words are hard to read");
        }
        for (int color : new int[]{BadgeShape.TEXT, BadgeShape.TEXT_2, BadgeShape.MUTED, BadgeShape.LINK, BadgeShape.GOOD, BadgeShape.BAD}) {
            check(contrast(BadgeShape.CARD, color) >= 4.5, Integer.toHexString(color) + " is hard to read on the card");
        }
    }

    private static void growsFromTheBadge() {
        BadgeShape shape = new BadgeShape(348, 400, 160, 40, 54);
        check(shape.left(0) == 188 && shape.bottom(0) == 40 && shape.radius(0) == 20, "closed is exactly the badge");
        check(shape.left(1) == 0 && shape.bottom(1) == 400 && shape.radius(1) == 28, "open is the whole card");
        check(shape.head(0) == 40 && shape.head(1) == 54, "the color fills the badge, then the top of the card");
        check(shape.half(0) == 268 && shape.half(1) == 174, "two halves stay equal");
    }

    /** Turning around halfway starts from where it is, so the shape must depend on nothing but how far it has come. */
    private static void neverShrinksWhileOpening() {
        BadgeShape shape = new BadgeShape(348, 400, 160, 40, 54);
        for (float p = 0.01f; p <= 1; p += 0.01f) {
            check(shape.left(p) <= shape.left(p - 0.01f) && shape.bottom(p) >= shape.bottom(p - 0.01f), "shrinks at " + p);
        }
    }

    private static void titleFitsBesideTheCloseButton() {
        for (int words : new int[]{40, 120, 210, 400}) {
            float scale = BadgeShape.titleScale(words, 276, 1.2f);
            check(words * scale <= 276.01 && scale <= 1.2f, "a title of " + words + " does not fit");
        }
    }

    private static void cardStaysOnTheScreen() {
        for (int height : new int[]{320, 412, 640, 892, 1200}) {
            int card = BadgeShape.mostHeight(height, 92, 48);
            check(92 + card + 48 <= height && card <= height * 0.82, "the card leaves a screen of " + height);
        }
        check(BadgeShape.mostHeight(892, 92, 48) > 600, "there is room to read on a phone");
    }

    private static double contrast(int a, int b) {
        double x = light(a), y = light(b);
        return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
    }

    private static double light(int color) {
        double total = 0;
        double[] weight = {0.2126, 0.7152, 0.0722};
        for (int i = 0; i < 3; i++) {
            double c = ((color >> (16 - 8 * i)) & 0xff) / 255.0;
            total += weight[i] * (c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4));
        }
        return total;
    }

    private static void check(boolean good, String problem) {
        checks++;
        if (!good) throw new AssertionError(problem);
    }
}

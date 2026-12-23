import com.reframe.app.LiteRtModel;
import com.reframe.app.core.CCChunk;
import com.reframe.app.core.MiniJson;
import com.reframe.app.core.ModelStage1Classifier;
import com.reframe.app.core.ReelSnapshot;
import com.reframe.app.core.Stage1TriageOutput;

import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;

/** Scores the app's own Stage 1 code and phone model file on a labelled Reel dataset. */
public final class PhoneModelBench {
    public static void main(String[] args) throws Exception {
        boolean verbose = args.length > 3;
        try (LiteRtModel model = new LiteRtModel()) {
            long t0 = System.nanoTime();
            model.load(args[0], args[1], false);
            System.out.printf("loaded %s in %d ms%n", model.name(), (System.nanoTime() - t0) / 1_000_000);
            ModelStage1Classifier classifier = new ModelStage1Classifier(model);
            int tp = 0, fp = 0, fn = 0, tn = 0;
            List<Double> yes = new ArrayList<>();
            List<Double> no = new ArrayList<>();
            for (Object row : (List<?>) MiniJson.parse(Files.readString(Paths.get(args[2])))) {
                Map<?, ?> r = (Map<?, ?>) row;
                List<CCChunk> cc = new ArrayList<>();
                Object chunks = r.get("cc_chunks");
                if (chunks instanceof List) {
                    for (Object c : (List<?>) chunks) {
                        Map<?, ?> m = (Map<?, ?>) c;
                        cc.add(new CCChunk(((Number) m.get("t_sec")).doubleValue(), str(m.get("text"))));
                    }
                }
                Stage1TriageOutput out = classifier.classify(
                        new ReelSnapshot(str(r.get("handle")), Collections.<String>emptyList(),
                                str(r.get("display_name")), Boolean.TRUE.equals(r.get("is_ad")),
                                str(r.get("caption_line_1"))),
                        cc, Boolean.TRUE.equals(r.get("manual_tap")), 5.0);
                boolean want = Boolean.TRUE.equals(r.get("expected_gate1"));
                boolean got = out.shouldInvestigate;
                if (want && got) tp++; else if (want) fn++; else if (got) fp++; else tn++;
                if (out.triggerReason.equals("claim_detected")) yes.add(out.latencyMs);
                if (out.triggerReason.equals("silent_banter")) no.add(out.latencyMs);
                if (want != got || verbose) {
                    System.out.printf("  %s %s -> %s %s \"%s\" %s%n",
                            want == got ? "ok" : want ? "MISSED" : "FALSE ALARM", r.get("reel_id"),
                            out.triggerReason, out.domain, out.claimQuery, out.mentionedEntities);
                }
            }
            System.out.printf("F1=%.1f%% caught=%d/%d false_alarms=%d/%d median_ms yes=%.0f no=%.0f%n",
                    200.0 * tp / Math.max(1, 2 * tp + fp + fn), tp, tp + fn, fp, fp + tn,
                    median(yes), median(no));
        }
    }

    private static String str(Object o) {
        return o == null ? "" : o.toString();
    }

    private static double median(List<Double> v) {
        Collections.sort(v);
        return v.isEmpty() ? 0 : v.get(v.size() / 2);
    }
}

import com.reframe.app.core.*;
import java.util.*;

/**
 * Puts saved Gemma answers through the app's own Stage 0 and Stage 1 code, one JSON object per line,
 * so grade_clips.py sends exactly what the app would send and never a caption or transcript.
 */
public final class Stage1Replay {
    public static void main(String[] args) {
        Scanner in = new Scanner(System.in, "UTF-8");
        while (in.hasNextLine()) {
            Map<String, Object> row = MiniJson.parseObject(in.nextLine());
            final String answer = (String) row.get("answer");
            LocalModel saved = new LocalModel() {
                @Override public String name() { return "saved"; }
                @Override public boolean isReady() { return true; }
                @Override public String generate(String system, String user, String pattern) { return answer; }
            };
            ReelSnapshot reel = new ReelSnapshot((String) row.get("handle"), null, (String) row.get("name"),
                    false, (String) row.get("caption"));
            List<CCChunk> speech = Collections.singletonList(new CCChunk(1.0, (String) row.get("speech")));
            System.out.println(ContractJson.serializeStage1(
                    new ModelStage1Classifier(saved).classify(reel, speech, false, 60.0)));
        }
    }
}

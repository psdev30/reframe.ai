import com.reframe.app.LiteRtModel;
import com.reframe.app.core.ContractJson;
import com.reframe.app.core.MiniJson;
import com.reframe.app.core.ModelStage1Classifier;
import com.reframe.app.core.ReelSnapshot;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.List;

/** Desktop replay of invented cases through the app's Stage 0 and Stage 1. */
public final class FeedTriage {
    public static void main(String[] args) throws Exception {
        try (var model = new LiteRtModel();
             var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8))) {
            model.load(args[0], args[1], false);
            var classifier = new ModelStage1Classifier(model);
            for (String line; (line = input.readLine()) != null;) {
                var row = MiniJson.parseObject(line);
                var snapshot = new ReelSnapshot((String) row.get("handle"), List.of(),
                        (String) row.get("name"), false, (String) row.get("text"));
                var result = classifier.classify(snapshot, List.of(), false, 5.0);
                System.out.println(ContractJson.serializeStage1(result));
            }
        }
    }
}

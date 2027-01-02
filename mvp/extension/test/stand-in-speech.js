// Takes the place of speech.js: says how much audio arrived, so a test can see that all of it did.

let reel = null;
process.on("disconnect", () => process.exit());
process.on("message", ({ type, id, samples, done }) => {
  if (type === "load") process.send({ type: "ready" });
  if (type === "reel") reel = id;
  if (type !== "audio" || id !== reel || !done) return;
  const loud = samples.some((sample) => Math.abs(sample) > 0.05);
  process.send({ type: "text", id, start: 0, text: `heard ${Math.round(samples.length / 16000)} seconds of ${loud ? "sound" : "silence"}` });
  process.send({ type: "end", id });
});

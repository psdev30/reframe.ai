import http from "node:http";
import { describeError, usageReport } from "../claude.ts";
import { InvalidInput, type Pipeline } from "./pipeline.ts";

const MAX_BODY_BYTES = 100_000;

async function readJson(request: http.IncomingMessage): Promise<unknown> {
  const chunks: Buffer[] = [];
  let size = 0;
  for await (const chunk of request) {
    size += (chunk as Buffer).length;
    if (size > MAX_BODY_BYTES) throw new InvalidInput("request body is too large");
    chunks.push(chunk as Buffer);
  }
  try {
    return JSON.parse(Buffer.concat(chunks).toString("utf8"));
  } catch {
    throw new InvalidInput("request body is not valid JSON");
  }
}

/**
 * The API the extension talks to:
 *   GET  /v1/health                  is the server up, and does it have an API key
 *   POST /v1/reels                   { sessionId, reel } -> { card, kind, message, theme }
 *   GET  /v1/sessions/:id/summary    what the session's feed pushed
 *   GET  /v1/usage                   tokens used per step since the server started
 */
export function createServer(pipeline: Pipeline, hasKey: () => boolean): http.Server {
  return http.createServer(async (request, response) => {
    const send = (status: number, body: unknown) => {
      response.writeHead(status, { "content-type": "application/json" });
      response.end(JSON.stringify(body));
    };
    const url = new URL(request.url ?? "/", "http://localhost");
    const route = `${request.method} ${url.pathname}`;

    try {
      if (route === "GET /v1/health") return send(200, { ok: true, hasKey: hasKey() });
      if (route === "GET /v1/usage") return send(200, usageReport());

      const summary = url.pathname.match(/^\/v1\/sessions\/([^/]+)\/summary$/);
      if (request.method === "GET" && summary) {
        if (!hasKey()) return send(503, { error: "no_api_key", message: "The Reframe server has no Claude API key." });
        return send(200, await pipeline.summarize(decodeURIComponent(summary[1])));
      }

      if (route === "POST /v1/reels") {
        if (!hasKey()) return send(503, { error: "no_api_key", message: "The Reframe server has no Claude API key." });
        const body = (await readJson(request)) as { sessionId?: unknown; reel?: unknown } | null;
        const sessionId = typeof body?.sessionId === "string" ? body.sessionId : "";
        return send(200, await pipeline.processReel(sessionId, body?.reel));
      }

      send(404, { error: "not_found" });
    } catch (error) {
      if (error instanceof InvalidInput) return send(400, { error: "invalid_input", message: error.message });
      console.error(`${route} failed:`, error);
      send(502, { error: "analysis_failed", message: describeError(error) });
    }
  });
}

import type { z } from "zod";
import { normalizeHandle } from "../handle.ts";
import type { CreatorInput, CreatorProfile } from "../lookup/schema.ts";
import { buildCard } from "../reel/analyze.ts";
import type { Card, Reel, ReelAnalysis, Steer } from "../reel/schema.ts";
import { hasTieSignal } from "../reel/text.ts";
import { countThemes, type SessionReel, type Theme, type ThemeGrouping } from "../session/summary.ts";
import type { PageSignals, SignalsResult } from "../signals/schema.ts";
import type { Stake } from "../stake.ts";
import type { FileStore } from "./store.ts";

/** Everything the server remembers about a creator, built up from reels and web research. */
export interface CreatorRecord {
  handle: string;
  name: string | null;
  summary: string;
  stakes: Stake[];
  reelsSeen: number;
  /** Web research is slow and costly, so it runs at most once per creator, in the background. */
  webLookup: "none" | "pending" | "done" | "failed";
}

export interface SessionEntry extends SessionReel {
  card: Card | null;
}

export interface SessionRecord {
  id: string;
  startedAt: string;
  reels: SessionEntry[];
  /** The last theme grouping, reused until more persuasive reels arrive. */
  grouping?: { persuasiveCount: number; result: z.infer<typeof ThemeGrouping> };
}

export interface ReelResult {
  card: Card | null;
  kind: ReelAnalysis["kind"];
  message: string;
  theme: string;
}

export interface SessionSummary {
  sessionId: string;
  startedAt: string | null;
  reels: number;
  persuasive: number;
  themes: Theme[];
  /** Creators whose reels got a card, with what they gain from. */
  creators: { handle: string; name: string | null; reels: number; stakes: string[] }[];
}

/** The model-backed steps. Passed in so tests can replace them. */
export interface Steps {
  readSignals(signals: PageSignals): Promise<SignalsResult>;
  analyzeReel(reel: Reel, stakes: Stake[]): Promise<ReelAnalysis>;
  lookupCreator(input: CreatorInput): Promise<CreatorProfile>;
  groupThemes(reels: SessionReel[]): Promise<z.infer<typeof ThemeGrouping>>;
}

export interface PipelineConfig {
  /** Whether to research creators on the web at all. */
  webLookup: boolean;
  /** Research a creator only once this many of their reels have been seen. */
  lookupAfterReels: number;
  /** Ceiling on web research per day, since each lookup is the costliest call in the system. */
  maxLookupsPerDay: number;
  /** A theme is reported only when at least this many reels in the session push it. */
  minThemeReels: number;
}

export const DEFAULT_CONFIG: PipelineConfig = {
  webLookup: true,
  lookupAfterReels: 2,
  maxLookupsPerDay: 5,
  minThemeReels: 3,
};

export class InvalidInput extends Error {}

const MAX_CAPTION = 5_000;
const MAX_TRANSCRIPT = 20_000;
const SESSION_ID = /^[A-Za-z0-9_-]{8,64}$/;
const REEL_ID = /^[A-Za-z0-9_-]{1,64}$/;

/** Check and trim what the extension sent. Anything from a web page is untrusted. */
export function parseReel(input: unknown): Reel {
  if (!input || typeof input !== "object") throw new InvalidInput("reel must be an object");
  const raw = input as Record<string, unknown>;
  const text = (key: string, max: number): string | undefined => {
    const value = raw[key];
    if (value === undefined || value === null) return undefined;
    if (typeof value !== "string") throw new InvalidInput(`reel.${key} must be a string`);
    return value.slice(0, max).trim() || undefined;
  };

  const id = text("id", 64);
  if (!id || !REEL_ID.test(id)) throw new InvalidInput("reel.id is missing or malformed");
  let handle: string;
  try {
    handle = normalizeHandle(text("handle", 64) ?? "");
  } catch {
    throw new InvalidInput("reel.handle is missing or malformed");
  }
  const url = text("url", 300);
  return {
    id,
    handle,
    url: url && /^https:\/\/www\.instagram\.com\//.test(url) ? url : undefined,
    displayName: text("displayName", 100),
    caption: text("caption", MAX_CAPTION) ?? "",
    paidPartnership: text("paidPartnership", 100),
    transcript: text("transcript", MAX_TRANSCRIPT),
  };
}

const stakeKey = (stake: Stake) => `${stake.kind}:${stake.entity.toLowerCase().replace(/[^a-z0-9]/g, "")}`;

/** Add stakes not already known. The same brand can appear under two kinds, e.g. ownership and a discount code. */
export function mergeStakes(known: Stake[], incoming: Stake[]): Stake[] {
  const keys = new Set(known.map(stakeKey));
  const merged = [...known];
  for (const stake of incoming) {
    const key = stakeKey(stake);
    if (keys.has(key)) continue;
    keys.add(key);
    merged.push(stake);
  }
  return merged;
}

export class Pipeline {
  private inFlight = new Map<string, Promise<ReelResult>>();
  private lookups = { day: "", count: 0 };
  /** Background lookups still running, so tests and shutdown can wait for them. */
  readonly background = new Set<Promise<void>>();

  constructor(
    private steps: Steps,
    private creators: FileStore<CreatorRecord>,
    private sessions: FileStore<SessionRecord>,
    private config: PipelineConfig = DEFAULT_CONFIG,
  ) {}

  /** Analyze a reel the user is watching and decide whether it gets a card. Each reel counts once per session. */
  processReel(sessionId: string, input: unknown): Promise<ReelResult> {
    if (!SESSION_ID.test(sessionId)) throw new InvalidInput("sessionId is missing or malformed");
    const reel = parseReel(input);
    const key = `${sessionId}/${reel.id}`;
    const running = this.inFlight.get(key);
    if (running) return running;
    const promise = this.run(sessionId, reel).finally(() => this.inFlight.delete(key));
    this.inFlight.set(key, promise);
    return promise;
  }

  private async run(sessionId: string, reel: Reel): Promise<ReelResult> {
    const session = (await this.sessions.get(sessionId)) ?? { id: sessionId, startedAt: new Date().toISOString(), reels: [] };
    const seen = session.reels.find((entry) => entry.id === reel.id);
    if (seen) return { card: seen.card, kind: seen.kind, message: seen.message, theme: seen.theme };

    const creator: CreatorRecord = (await this.creators.get(reel.handle)) ?? {
      handle: reel.handle,
      name: null,
      summary: "",
      stakes: [],
      reelsSeen: 0,
      webLookup: "none",
    };
    creator.reelsSeen += 1;

    // Ties shown in this reel's own caption: a paid-partnership label, a promo code, paid picks, a declared team.
    let ownTies: Stake[] = [];
    if (hasTieSignal(reel)) {
      try {
        const signals = await this.steps.readSignals({
          handle: reel.handle,
          displayName: reel.displayName,
          captions: [{ text: reel.caption, url: reel.url, paidPartnership: reel.paidPartnership }],
        });
        ownTies = signals.stakes;
        creator.stakes = mergeStakes(creator.stakes, ownTies);
      } catch (error) {
        // The reel can still be analyzed against what is already known about the creator.
        console.error(`Reading ties from reel ${reel.id} failed:`, error);
      }
    }
    await this.creators.set(reel.handle, creator);

    const analysis = await this.steps.analyzeReel(reel, creator.stakes);
    const card = buildCard(reel.handle, creator.name, withOwnTies(analysis.steers, ownTies));

    // Re-read the session: other reels may have been saved while this one was being analyzed.
    const latest = (await this.sessions.get(sessionId)) ?? session;
    if (!latest.reels.some((entry) => entry.id === reel.id)) {
      latest.reels.push({
        id: reel.id,
        url: reel.url,
        handle: reel.handle,
        watchedAt: new Date().toISOString(),
        sports: analysis.sports,
        kind: analysis.kind,
        message: analysis.message,
        theme: analysis.theme,
        carded: card !== null,
        card,
      });
      await this.sessions.set(sessionId, latest);
    }

    this.maybeLookup(creator, reel);
    return { card, kind: analysis.kind, message: analysis.message, theme: analysis.theme };
  }

  /** Start web research for a creator who keeps showing up, within the daily ceiling. */
  private maybeLookup(creator: CreatorRecord, reel: Reel): void {
    const { webLookup, lookupAfterReels, maxLookupsPerDay } = this.config;
    if (!webLookup || creator.webLookup !== "none" || creator.reelsSeen < lookupAfterReels) return;
    const today = new Date().toISOString().slice(0, 10);
    if (this.lookups.day !== today) this.lookups = { day: today, count: 0 };
    if (this.lookups.count >= maxLookupsPerDay) return;
    this.lookups.count += 1;

    const task = (async () => {
      await this.updateCreator(creator.handle, (record) => ({ ...record, webLookup: "pending" }));
      try {
        const profile = await this.steps.lookupCreator({ handle: creator.handle, displayName: reel.displayName });
        await this.updateCreator(creator.handle, (record) => ({
          ...record,
          webLookup: "done",
          name: profile.identified ? profile.name : record.name,
          summary: profile.identified ? profile.summary : record.summary,
          stakes: mergeStakes(record.stakes, profile.stakes),
        }));
      } catch (error) {
        console.error(`Web lookup for @${creator.handle} failed:`, error);
        await this.updateCreator(creator.handle, (record) => ({ ...record, webLookup: "failed" }));
      }
    })();
    this.background.add(task);
    void task.finally(() => this.background.delete(task));
  }

  private async updateCreator(handle: string, change: (record: CreatorRecord) => CreatorRecord): Promise<void> {
    const record = await this.creators.get(handle);
    if (record) await this.creators.set(handle, change(record));
  }

  /** What the session's feed kept pushing, and which creators gained from their own reels. */
  async summarize(sessionId: string): Promise<SessionSummary> {
    if (!SESSION_ID.test(sessionId)) throw new InvalidInput("sessionId is missing or malformed");
    const session = await this.sessions.get(sessionId);
    if (!session) return { sessionId, startedAt: null, reels: 0, persuasive: 0, themes: [], creators: [] };

    // The starting scope is sports: only sports narratives count toward themes.
    const persuasive = session.reels.filter((reel) => reel.sports !== false && reel.kind === "persuasive" && reel.message);
    let themes: Theme[] = [];
    if (persuasive.length >= this.config.minThemeReels) {
      if (session.grouping?.persuasiveCount !== persuasive.length) {
        session.grouping = { persuasiveCount: persuasive.length, result: await this.steps.groupThemes(persuasive) };
        await this.sessions.set(sessionId, session);
      }
      themes = countThemes(session.grouping.result, persuasive, session.reels.length, this.config.minThemeReels);
    }

    const creators = new Map<string, SessionSummary["creators"][number]>();
    for (const entry of session.reels) {
      if (!entry.card) continue;
      const row = creators.get(entry.handle) ?? { handle: entry.handle, name: entry.card.name, reels: 0, stakes: [] };
      row.reels += 1;
      for (const item of entry.card.items) if (!row.stakes.includes(item.stake)) row.stakes.push(item.stake);
      creators.set(entry.handle, row);
    }

    return {
      sessionId,
      startedAt: session.startedAt,
      reels: session.reels.length,
      persuasive: persuasive.length,
      themes,
      creators: [...creators.values()].sort((a, b) => b.reels - a.reels),
    };
  }
}

/**
 * A sponsorship or discount code in a reel's own caption is relevant to that reel by
 * definition, so it gets a card even if the analysis did not connect the two.
 */
function withOwnTies(steers: Steer[], ownTies: Stake[]): Steer[] {
  const result = [...steers];
  for (const stake of ownTies) {
    if (stake.kind !== "sponsorship" && stake.kind !== "affiliate") continue;
    if (result.some((steer) => steer.stake.kind === stake.kind && steer.stake.entity === stake.entity)) continue;
    result.push({ stake, strength: "direct", how: "This reel carries the tie itself.", quote: stake.quote ?? "" });
  }
  return result;
}

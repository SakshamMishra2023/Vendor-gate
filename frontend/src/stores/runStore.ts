import { create } from "zustand";
import { RunDetail, RunEvent } from "../api/client";

interface RunStoreState {
  runId: string | null;
  caseId: string | null;
  vendorName: string;
  mode: "LIVE" | "CACHED" | "REPLAY";
  runStatus: string;
  caseStatus: string;
  pacedPlayback: boolean;
  queue: RunEvent[];
  renderedEvents: RunEvent[];
  seenSeqs: Set<number>;

  setPacedPlayback: (enabled: boolean) => void;
  initRun: (meta: {
    runId: string;
    caseId: string;
    vendorName: string;
    mode: "LIVE" | "CACHED" | "REPLAY";
    runStatus: string;
    caseStatus: string;
  }) => void;
  hydrateFromDetail: (detail: RunDetail) => void;
  enqueueEvent: (ev: RunEvent) => void;
  drainNext: () => void;
  flushAll: () => void;
  markStreamDone: (status: string) => void;
  reset: () => void;
}

export const useRunStore = create<RunStoreState>((set, get) => ({
  runId: null,
  caseId: null,
  vendorName: "",
  mode: "LIVE",
  runStatus: "IDLE",
  caseStatus: "RECEIVED",
  pacedPlayback: true,
  queue: [],
  renderedEvents: [],
  seenSeqs: new Set<number>(),

  setPacedPlayback: (enabled) => {
    set({ pacedPlayback: enabled });
    if (!enabled) {
      get().flushAll();
    }
  },

  initRun: (meta) =>
    set({
      runId: meta.runId,
      caseId: meta.caseId,
      vendorName: meta.vendorName,
      mode: meta.mode,
      runStatus: meta.runStatus,
      caseStatus: meta.caseStatus,
      queue: [],
      renderedEvents: [],
      seenSeqs: new Set<number>(),
    }),

  hydrateFromDetail: (detail) => {
    const seen = new Set<number>();
    const sorted = [...detail.events].sort((a, b) => a.seq - b.seq);
    for (const ev of sorted) seen.add(ev.seq);
    set({
      runId: detail.run_id,
      caseId: detail.case_id,
      vendorName: detail.vendor_name,
      mode: detail.mode,
      runStatus: detail.status,
      caseStatus: detail.case_status,
      renderedEvents: sorted,
      queue: [],
      seenSeqs: seen,
    });
  },

  enqueueEvent: (ev) => {
    const state = get();
    if (state.seenSeqs.has(ev.seq)) return;
    const nextSeen = new Set(state.seenSeqs);
    nextSeen.add(ev.seq);
    if (!state.pacedPlayback) {
      set({
        seenSeqs: nextSeen,
        renderedEvents: [...state.renderedEvents, ev],
      });
    } else {
      set({
        seenSeqs: nextSeen,
        queue: [...state.queue, ev],
      });
    }
  },

  drainNext: () => {
    const { queue, renderedEvents } = get();
    if (queue.length === 0) return;
    const [next, ...rest] = queue;
    set({
      queue: rest,
      renderedEvents: [...renderedEvents, next],
    });
  },

  flushAll: () => {
    const { queue, renderedEvents } = get();
    if (queue.length === 0) return;
    set({
      queue: [],
      renderedEvents: [...renderedEvents, ...queue],
    });
  },

  markStreamDone: (status) => set({ runStatus: status }),

  reset: () =>
    set({
      runId: null,
      caseId: null,
      vendorName: "",
      runStatus: "IDLE",
      caseStatus: "RECEIVED",
      queue: [],
      renderedEvents: [],
      seenSeqs: new Set<number>(),
    }),
}));

/* Zustand store for Account Mapping state management */
import { create } from 'zustand';
import type { UploadedFile, MappingSession, MappingResult, MappingStats } from '@/types';
import { mappingsApi } from '@/lib/api';

interface MappingState {
  // File selection
  sourceFile: UploadedFile | null;
  targetFile: UploadedFile | null;
  
  // Session
  currentSession: MappingSession | null;
  sessions: MappingSession[];
  
  // Results
  mappingResults: MappingResult[];
  stats: MappingStats | null;
  isLoading: boolean;
  isMapping: boolean;
  
  // UI
  selectedMapping: MappingResult | null;
  filterStatus: string | null;
  showExplanation: boolean;

  // Async job progress (from Socket.IO or polling)
  mappingProgress: number;
  mappingMessage: string;

  // Actions
  setSourceFile: (file: UploadedFile | null) => void;
  setTargetFile: (file: UploadedFile | null) => void;
  createSession: (name: string) => Promise<void>;
  fetchSessions: () => Promise<void>;
  selectSession: (session: MappingSession) => Promise<void>;
  runAIMapping: (forceRemap?: boolean, domain?: string) => Promise<void>;
  setMappingProgress: (progress: number, message: string) => void;
  fetchResults: (status?: string) => Promise<void>;
  fetchStats: () => Promise<void>;
  reviewMapping: (mappingId: string, decision: string, comment?: string, newTargetId?: string) => Promise<void>;
  manualMap: (mappingId: string, targetAccountId: string) => Promise<void>;
  selectMapping: (mapping: MappingResult | null) => void;
  setFilterStatus: (status: string | null) => void;
  setShowExplanation: (show: boolean) => void;
  markMappingsStale: (accountId: string) => void;
}

export const useMappingStore = create<MappingState>((set, get) => ({
  sourceFile: null,
  targetFile: null,
  currentSession: null,
  sessions: [],
  mappingResults: [],
  stats: null,
  isLoading: false,
  isMapping: false,
  selectedMapping: null,
  filterStatus: null,
  showExplanation: false,
  mappingProgress: 0,
  mappingMessage: "",

  setSourceFile: (file) => set({ sourceFile: file }),
  setTargetFile: (file) => set({ targetFile: file }),

  createSession: async (name) => {
    const { sourceFile, targetFile } = get();
    if (!sourceFile || !targetFile) return;
    try {
      const session = await mappingsApi.createSession({
        source_file_id: sourceFile.id,
        target_file_id: targetFile.id,
        name,
      });
      set({ currentSession: session });
      await get().fetchSessions();
    } catch (e) {
      console.error('Create session failed:', e);
    }
  },

  fetchSessions: async () => {
    try {
      const sessions = await mappingsApi.listSessions();
      set({ sessions });
    } catch (e) {
      console.error('Fetch sessions failed:', e);
    }
  },

  selectSession: async (session) => {
    set({ currentSession: session, isLoading: true });
    try {
      await get().fetchResults();
      await get().fetchStats();
    } finally {
      set({ isLoading: false });
    }
  },

  runAIMapping: async (forceRemap = false, domain?: string) => {
    const { currentSession } = get();
    if (!currentSession) return;
    set({ isMapping: true, mappingProgress: 0, mappingMessage: "Starting…" });
    try {
      // Returns immediately with {job_id, status:'queued'}
      await mappingsApi.runAIMapping(currentSession.id, forceRemap, domain);
      // Poll until the job completes (Socket.IO progress events update along the way)
      const sessionId = currentSession.id;
      const poll = async () => {
        while (true) {
          await new Promise((r) => setTimeout(r, 2000));
          try {
            const job = await mappingsApi.getJobStatus(sessionId);
            set({ mappingProgress: job.progress ?? 0, mappingMessage: job.message ?? "" });
            if (job.status === "completed" || job.status === "failed" || job.status === "not_found") {
              break;
            }
          } catch {
            break;
          }
        }
      };
      await poll();
      await get().fetchResults();
      await get().fetchStats();
      const updated = await mappingsApi.getSession(currentSession.id);
      set({ currentSession: updated });
    } catch (e) {
      console.error('AI mapping failed:', e);
    } finally {
      set({ isMapping: false, mappingProgress: 0, mappingMessage: "" });
    }
  },

  setMappingProgress: (progress, message) => set({ mappingProgress: progress, mappingMessage: message }),

  fetchResults: async (status) => {
    const { currentSession } = get();
    if (!currentSession) return;
    set({ isLoading: true });
    try {
      const results = await mappingsApi.getResults(currentSession.id, status || undefined);
      set({ mappingResults: results, isLoading: false });
    } catch {
      set({ isLoading: false });
    }
  },

  fetchStats: async () => {
    const { currentSession } = get();
    if (!currentSession) return;
    try {
      const stats = await mappingsApi.getStats(currentSession.id);
      set({ stats });
    } catch (e) {
      console.error('Fetch stats failed:', e);
    }
  },

  reviewMapping: async (mappingId, decision, comment, newTargetId) => {
    try {
      await mappingsApi.reviewMapping(mappingId, { decision, comment, new_target_id: newTargetId });
      await get().fetchResults(get().filterStatus || undefined);
      await get().fetchStats();
    } catch (e) {
      console.error('Review failed:', e);
    }
  },

  manualMap: async (mappingId, targetAccountId) => {
    try {
      await mappingsApi.manualMap(mappingId, targetAccountId);
      await get().fetchResults(get().filterStatus || undefined);
      await get().fetchStats();
    } catch (e) {
      console.error('Manual map failed:', e);
    }
  },

  selectMapping: (mapping) => set({ selectedMapping: mapping, showExplanation: !!mapping }),
  setFilterStatus: (status) => {
    set({ filterStatus: status });
    get().fetchResults(status || undefined);
  },
  setShowExplanation: (show) => set({ showExplanation: show }),

  markMappingsStale: (accountId) => {
    set((state) => ({
      mappingResults: state.mappingResults.map((m) =>
        m.source_account_id === accountId || m.target_account_id === accountId
          ? { ...m, is_stale: true, status: 'stale' as any }
          : m
      ),
    }));
  },
}));

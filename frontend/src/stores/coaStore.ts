/* Zustand store for Chart of Accounts state management */
import { create } from 'zustand';
import type { UploadedFile, Account, BulkAccountsResponse } from '@/types';
import { filesApi, coaApi, mappingsApi } from '@/lib/api';
import { useNotificationStore } from '@/stores/notificationStore';
import { navigate } from '@/lib/navigation';

interface COAState {
  // Files
  files: UploadedFile[];
  selectedFile: UploadedFile | null;
  isLoadingFiles: boolean;

  // Accounts
  accounts: Account[];
  totalAccounts: number;
  currentPage: number;
  isLoadingAccounts: boolean;
  searchQuery: string;

  // Editing
  editingCell: { accountId: string; field: string } | null;
  changedCells: Set<string>; // "accountId:field" format
  undoStack: Array<{ accountId: string; field: string; oldValue: string; newValue: string }>;
  redoStack: Array<{ accountId: string; field: string; oldValue: string; newValue: string }>;

  // Upload
  uploadProgress: Record<string, number>;
  isUploading: boolean;

  // Actions
  fetchFiles: () => Promise<void>;
  selectFile: (file: UploadedFile | null) => void;
  uploadFiles: (files: File[]) => Promise<void>;
  processFile: (fileId: string) => Promise<void>;
  deleteFile: (fileId: string) => Promise<void>;
  fetchAccounts: (fileId: string, page?: number, search?: string) => Promise<void>;
  updateAccount: (accountId: string, field: string, oldValue: string, newValue: string) => Promise<void>;
  setEditingCell: (cell: { accountId: string; field: string } | null) => void;
  setSearchQuery: (query: string) => void;
  undo: () => Promise<void>;
  redo: () => Promise<void>;
}

export const useCOAStore = create<COAState>((set, get) => ({
  files: [],
  selectedFile: null,
  isLoadingFiles: false,
  accounts: [],
  totalAccounts: 0,
  currentPage: 1,
  isLoadingAccounts: false,
  searchQuery: '',
  editingCell: null,
  changedCells: new Set(),
  undoStack: [],
  redoStack: [],
  uploadProgress: {},
  isUploading: false,

  fetchFiles: async () => {
    set({ isLoadingFiles: true });
    try {
      const files = await filesApi.list();
      set({ files, isLoadingFiles: false });
    } catch {
      set({ isLoadingFiles: false });
    }
  },

  selectFile: (file) => {
    set({ selectedFile: file, accounts: [], currentPage: 1, searchQuery: '' });
    if (file) get().fetchAccounts(file.id);
  },

  uploadFiles: async (files) => {
    set({ isUploading: true });
    try {
      const result = await filesApi.upload(files);
      for (const f of result) {
        await filesApi.process(f.id);
      }
      await get().fetchFiles();
      set({ isUploading: false });
    } catch {
      set({ isUploading: false });
    }
  },

  processFile: async (fileId) => {
    try {
      await filesApi.process(fileId);
      await get().fetchFiles();
    } catch (e) {
      console.error('Process failed:', e);
    }
  },

  deleteFile: async (fileId) => {
    try {
      await filesApi.delete(fileId);
      const { selectedFile } = get();
      if (selectedFile?.id === fileId) set({ selectedFile: null, accounts: [] });
      await get().fetchFiles();
    } catch (e) {
      console.error('Delete failed:', e);
    }
  },

  fetchAccounts: async (fileId, page = 1, search) => {
    set({ isLoadingAccounts: true });
    try {
      const data: BulkAccountsResponse = await coaApi.getAccounts(fileId, page, 100, search);
      set({
        accounts: data.accounts,
        totalAccounts: data.total,
        currentPage: page,
        isLoadingAccounts: false,
      });
    } catch {
      set({ isLoadingAccounts: false });
    }
  },

  updateAccount: async (accountId, field, oldValue, newValue) => {
    try {
      const response = await coaApi.updateAccount(accountId, { field_name: field, old_value: oldValue, new_value: newValue });

      // Update local state immediately
      set((state) => ({
        accounts: state.accounts.map((a) =>
          a.id === accountId ? { ...a, [field]: newValue, sync_status: 'stale' as const, updated_at: new Date().toISOString() } : a
        ),
        changedCells: new Set([...state.changedCells, `${accountId}:${field}`]),
        undoStack: [...state.undoStack, { accountId, field, oldValue, newValue }],
        redoStack: [],
      }));

      // Fire notification directly from the API response — no socket dependency
      const notify = useNotificationStore.getState().addNotification;
      const affectedCount: number = response?.affected_mappings_count ?? 0;
      const affectedSessions: Array<{ session_id: string; session_name: string }> =
        response?.affected_sessions ?? [];
      const accountCode: string =
        get().accounts.find((a) => a.id === accountId)?.account_code ?? accountId;

      if (affectedCount > 0 && affectedSessions.length > 0) {
        affectedSessions.forEach((s) => {
          const sessionUrl = `/account-mapping?session_id=${s.session_id}`;
          notify({
            type: 'warning',
            title: `${affectedCount} mapping${affectedCount !== 1 ? 's' : ''} turned stale`,
            message: `Editing "${accountCode}" (${field} → "${newValue}") invalidated ${affectedCount} mapping${affectedCount !== 1 ? 's' : ''} in "${s.session_name}". You can remap with AI or review manually — notification stays so you can switch.`,
            sessionId: s.session_id,
            sessionUrl,
            actions: [
              {
                label: '🤖 Remap with AI',
                variant: 'primary',
                onClick: () => {
                  mappingsApi.runAIMapping(s.session_id, true).catch(() => {});
                  navigate(sessionUrl);
                },
              },
              {
                label: '✏️ Review Manually',
                variant: 'secondary',
                onClick: () => navigate(sessionUrl),
              },
            ],
          });
        });
      } else if (affectedCount > 0) {
        notify({
          type: 'warning',
          title: `${affectedCount} mapping${affectedCount !== 1 ? 's' : ''} turned stale`,
          message: `Editing "${accountCode}" affected ${affectedCount} mapping${affectedCount !== 1 ? 's' : ''}. Go to Account Matching to remap.`,
          actions: [
            {
              label: '✏️ Go to Mappings',
              variant: 'primary',
              onClick: () => { navigate('/account-mapping'); },
            },
          ],
        });
      } else {
        notify({
          type: 'info',
          title: 'Account updated',
          message: `"${accountCode}": ${field} changed to "${newValue}".`,
        });
      }

      return response;
    } catch (e) {
      console.error('Update failed:', e);
      throw e;
    }
  },

  setEditingCell: (cell) => set({ editingCell: cell }),
  setSearchQuery: (query) => set({ searchQuery: query }),

  undo: async () => {
    const { undoStack } = get();
    if (undoStack.length === 0) return;
    const last = undoStack[undoStack.length - 1];
    await coaApi.updateAccount(last.accountId, { field_name: last.field, old_value: last.newValue, new_value: last.oldValue });
    set((state) => ({
      accounts: state.accounts.map((a) =>
        a.id === last.accountId ? { ...a, [last.field]: last.oldValue } : a
      ),
      undoStack: state.undoStack.slice(0, -1),
      redoStack: [...state.redoStack, last],
    }));
  },

  redo: async () => {
    const { redoStack } = get();
    if (redoStack.length === 0) return;
    const last = redoStack[redoStack.length - 1];
    await coaApi.updateAccount(last.accountId, { field_name: last.field, old_value: last.oldValue, new_value: last.newValue });
    set((state) => ({
      accounts: state.accounts.map((a) =>
        a.id === last.accountId ? { ...a, [last.field]: last.newValue } : a
      ),
      redoStack: state.redoStack.slice(0, -1),
      undoStack: [...state.undoStack, last],
    }));
  },
}));

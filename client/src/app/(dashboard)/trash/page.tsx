'use client';

import React, { useState } from 'react';
import { Trash2Icon, RotateCcwIcon, LucideFolder, AlertTriangleIcon } from 'lucide-react';
import { useGetTrashQuery, useEmptyTrashMutation } from '@/features/trash/api';
import { useRestoreFileMutation, usePermanentDeleteFileMutation } from '@/features/files/api';
import { useRestoreFolderMutation, usePermanentDeleteFolderMutation } from '@/features/folders/api';
import { Spinner } from '@/components/ui/Spinner';
import { EmptyState } from '@/components/ui/EmptyState';
import { Button } from '@/components/ui/Button';
import { ConfirmDialog } from '@/components/ui/ConfirmDialog';
import { formatBytes, getFileIcon } from '@/utils/assets';
import { format } from 'date-fns';
import toast from 'react-hot-toast';

export default function TrashPage() {
  const { data, isLoading } = useGetTrashQuery();
  const [emptyTrash, { isLoading: isEmptying }] = useEmptyTrashMutation();
  const [restoreFile] = useRestoreFileMutation();
  const [restoreFolder] = useRestoreFolderMutation();
  const [permanentDeleteFile] = usePermanentDeleteFileMutation();
  const [permanentDeleteFolder] = usePermanentDeleteFolderMutation();

  const [confirmEmptyOpen, setConfirmEmptyOpen] = useState(false);
  const [deleteItem, setDeleteItem] = useState<{ id: string; name: string; type: 'file' | 'folder' } | null>(null);

  const files = data?.files || [];
  const folders = data?.folders || [];
  const hasItems = files.length > 0 || folders.length > 0;

  const handleEmptyTrash = async () => {
    try {
      await emptyTrash().unwrap();
      toast.success('Trash emptied successfully');
      setConfirmEmptyOpen(false);
    } catch (err: any) {
      toast.error(err?.data?.error || 'Failed to empty trash');
    }
  };

  const handleRestore = async (id: string, type: 'file' | 'folder', name: string) => {
    try {
      if (type === 'file') {
        await restoreFile(id).unwrap();
      } else {
        await restoreFolder(id).unwrap();
      }
      toast.success(`Restored "${name}"`);
    } catch (err: any) {
      toast.error(err?.data?.error || `Failed to restore ${name}`);
    }
  };

  const handlePermanentDelete = async () => {
    if (!deleteItem) return;
    try {
      if (deleteItem.type === 'file') {
        await permanentDeleteFile(deleteItem.id).unwrap();
      } else {
        await permanentDeleteFolder(deleteItem.id).unwrap();
      }
      toast.success(`Permanently deleted "${deleteItem.name}"`);
      setDeleteItem(null);
    } catch (err: any) {
      toast.error(err?.data?.error || `Failed to delete ${deleteItem.name}`);
    }
  };

  if (isLoading) {
    return (
      <div className="py-20 flex flex-col items-center justify-center gap-3 text-slate-500">
        <Spinner size="lg" className="text-orange-600" />
        <p className="text-sm font-semibold">Loading trash items...</p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header Bar */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 pb-2 border-b border-slate-200">
        <div className="flex items-center gap-2">
          <Trash2Icon className="size-6 text-orange-600" />
          <h2 className="text-xl font-semibold text-slate-900">Trash</h2>
          <span className="text-xs bg-slate-100 text-slate-600 px-2 py-0.5 rounded-full font-medium">
            {folders.length + files.length} items
          </span>
        </div>

        {hasItems && (
          <Button
            variant="danger"
            onClick={() => setConfirmEmptyOpen(true)}
            className="flex items-center gap-2"
          >
            <Trash2Icon className="size-4" />
            <span>Empty Trash</span>
          </Button>
        )}
      </div>

      {!hasItems ? (
        <EmptyState
          title="Trash is empty"
          description="Items you move to trash will be stored here until you permanently delete them."
          icon={Trash2Icon}
        />
      ) : (
        <div className="space-y-6">
          {/* Folders */}
          {folders.length > 0 && (
            <div>
              <h3 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-3">Folders</h3>
              <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
                {folders.map((folder) => (
                  <div
                    key={folder.id}
                    className="bg-white border border-slate-200 rounded-2xl p-4 flex flex-col justify-between gap-3"
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <div className="p-2.5 rounded-xl bg-orange-50 text-orange-600 shrink-0 border border-orange-100">
                        <LucideFolder className="size-6 fill-orange-500/20" />
                      </div>
                      <div className="min-w-0 flex-1">
                        <h4 className="text-sm font-medium text-slate-800 truncate" title={folder.name}>
                          {folder.name}
                        </h4>
                        <p className="text-[11px] text-slate-400 mt-0.5">
                          {folder.trashed_at ? `Deleted ${format(new Date(folder.trashed_at), 'MMM d, yyyy')}` : 'Trashed'}
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-100">
                      <button
                        type="button"
                        onClick={() => handleRestore(folder.id, 'folder', folder.name)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-slate-600 hover:text-orange-600 hover:bg-orange-50 rounded-lg transition"
                      >
                        <RotateCcwIcon className="size-3.5" />
                        <span>Restore</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => setDeleteItem({ id: folder.id, name: folder.name, type: 'folder' })}
                        className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-red-600 hover:bg-red-50 rounded-lg transition"
                      >
                        <Trash2Icon className="size-3.5" />
                        <span>Delete</span>
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Files */}
          {files.length > 0 && (
            <div>
              <h3 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-3">Files</h3>
              <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
                {files.map((file) => (
                  <div
                    key={file.id}
                    className="bg-white border border-slate-200 rounded-2xl p-4 flex flex-col justify-between gap-3"
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <div className="p-2.5 rounded-xl bg-slate-50 border border-slate-100 shrink-0">
                        {getFileIcon(file.mime_type, 'size-6')}
                      </div>
                      <div className="min-w-0 flex-1">
                        <h4 className="text-sm font-medium text-slate-800 truncate" title={file.name}>
                          {file.name}
                        </h4>
                        <div className="flex items-center gap-2 text-[11px] text-slate-400 mt-0.5">
                          <span>{formatBytes(file.size)}</span>
                          <span>•</span>
                          <span>{file.trashed_at ? format(new Date(file.trashed_at), 'MMM d') : ''}</span>
                        </div>
                      </div>
                    </div>

                    <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-100">
                      <button
                        type="button"
                        onClick={() => handleRestore(file.id, 'file', file.name)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-slate-600 hover:text-orange-600 hover:bg-orange-50 rounded-lg transition"
                      >
                        <RotateCcwIcon className="size-3.5" />
                        <span>Restore</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => setDeleteItem({ id: file.id, name: file.name, type: 'file' })}
                        className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-red-600 hover:bg-red-50 rounded-lg transition"
                      >
                        <Trash2Icon className="size-3.5" />
                        <span>Delete</span>
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Confirm Empty Trash Dialog */}
      <ConfirmDialog
        isOpen={confirmEmptyOpen}
        onClose={() => setConfirmEmptyOpen(false)}
        onConfirm={handleEmptyTrash}
        isLoading={isEmptying}
        title="Empty Trash?"
        message="All items in the trash will be permanently deleted. This action cannot be undone."
        confirmText="Empty Trash"
      />

      {/* Confirm Single Delete Dialog */}
      {deleteItem && (
        <ConfirmDialog
          isOpen={!!deleteItem}
          onClose={() => setDeleteItem(null)}
          onConfirm={handlePermanentDelete}
          title={`Permanently delete "${deleteItem.name}"?`}
          message="This item will be deleted forever and cannot be recovered."
          confirmText="Delete Forever"
        />
      )}
    </div>
  );
}

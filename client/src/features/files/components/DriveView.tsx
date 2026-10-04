'use client';

import React, { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import Breadcrumbs from '@/components/layout/Breadcrumbs';
import FileGrid from './FileGrid';
import FilePreview from './FilePreview';
import ShareModal from './ShareModal';
import RenameModal from './RenameModal';
import MoveModal from './MoveModal';
import { ConfirmDialog } from '@/components/ui/ConfirmDialog';
import { ChatWithPdfPanel } from '@/features/ai/components/ChatWithPdfPanel';
import { useGetFilesQuery, useDeleteFileMutation } from '../api';
import { useGetFoldersQuery, useGetFolderQuery, useDeleteFolderMutation } from '@/features/folders/api';
import { useAppDispatch, useAppSelector } from '@/store/hooks';
import { setCurrentFolderId } from '@/store/slices/driveSlice';

interface DriveViewProps {
  folderId?: string;
}

const DriveView = ({ folderId }: DriveViewProps) => {
  const router = useRouter();
  const dispatch = useAppDispatch();
  const id = folderId || null;

  useEffect(() => {
    dispatch(setCurrentFolderId(id));
  }, [id, dispatch]);

  const searchQuery = useAppSelector((state) => state.drive.searchQuery);
  const sortBy = useAppSelector((state) => state.drive.sortBy);

  // Queries
  const { data: folderData, isLoading: folderLoading } = useGetFolderQuery(id as string, {
    skip: !id,
  });
  const { data: filesData, isLoading: filesLoading } = useGetFilesQuery({
    folder_id: id,
    search: searchQuery,
    sort: sortBy,
  });
  const { data: foldersData, isLoading: foldersLoading } = useGetFoldersQuery({
    parent_id: id,
  });

  const [deleteFile] = useDeleteFileMutation();
  const [deleteFolder] = useDeleteFolderMutation();

  // Active item modals
  const [previewFile, setPreviewFile] = useState<any>(null);
  const [shareItem, setShareItem] = useState<any>(null);
  const [renameItem, setRenameItem] = useState<any>(null);
  const [moveItem, setMoveItem] = useState<any>(null);
  const [deleteItem, setDeleteItem] = useState<any>(null);
  const [chatPdfFile, setChatPdfFile] = useState<any>(null);

  const breadcrumbs = id
    ? folderData?.breadcrumbs || []
    : [{ id: null, name: 'My Drive' }];

  const isLoading = filesLoading || foldersLoading || (!!id && folderLoading);

  const handleConfirmDelete = async () => {
    if (!deleteItem) return;
    if (deleteItem.item_type === 'file') {
      await deleteFile(deleteItem.id);
    } else {
      await deleteFolder(deleteItem.id);
    }
    setDeleteItem(null);
  };

  return (
    <div className="flex flex-col lg:flex-row gap-6 items-start">
      <div className="flex-1 min-w-0 w-full space-y-4">
        {/* Breadcrumbs */}
        <Breadcrumbs breadcrumbs={breadcrumbs} />

        {/* folder & files  */}
        <FileGrid
          folders={foldersData?.folders || []}
          files={filesData?.files || []}
          isLoading={isLoading}
          onFolderClick={(folder) => router.push(`/drive/${folder.id}`)}
          onPreviewFile={setPreviewFile}
          onShareItem={setShareItem}
          onChatWithPdf={setChatPdfFile}
          onRenameItem={setRenameItem}
          onMoveItem={setMoveItem}
          onDeleteItem={setDeleteItem}
        />
      </div>

      {/* Chat with PDF Panel on right side of same page */}
      {chatPdfFile && (
        <ChatWithPdfPanel
          file={chatPdfFile}
          onClose={() => setChatPdfFile(null)}
        />
      )}

      {/* Modals */}
      {previewFile && <FilePreview file={previewFile} onClose={() => setPreviewFile(null)} />}
      {shareItem && <ShareModal item={shareItem} isOpen={!!shareItem} onClose={() => setShareItem(null)} />}
      {renameItem && <RenameModal item={renameItem} isOpen={!!renameItem} onClose={() => setRenameItem(null)} />}
      {moveItem && <MoveModal item={moveItem} isOpen={!!moveItem} onClose={() => setMoveItem(null)} />}

      {deleteItem && (
        <ConfirmDialog
          isOpen={!!deleteItem}
          onClose={() => setDeleteItem(null)}
          onConfirm={handleConfirmDelete}
          title={`Move "${deleteItem.name}" to Trash?`}
          message="You can restore this item from Trash at any time."
          confirmText="Move to Trash"
        />
      )}
    </div>
  );
};

export default DriveView;

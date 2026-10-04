import React from 'react';
import { Spinner } from '@/components/ui/Spinner';
import { EmptyState } from '@/components/ui/EmptyState';
import FolderCard from '@/features/folders/components/FolderCard';
import FileCard from './FileCard';
import { FolderItem } from '@/features/folders/types';
import { FileItem } from '../types';

interface FileGridProps {
  folders: FolderItem[];
  files: FileItem[];
  isLoading: boolean;
  onFolderClick: (folder: FolderItem) => void;
  onPreviewFile: (file: FileItem) => void;
  onShareItem: (item: any) => void;
  onChatWithPdf?: (file: FileItem) => void;
  onRenameItem: (item: any) => void;
  onMoveItem: (item: any) => void;
  onDeleteItem: (item: any) => void;
}

const FileGrid = ({
  folders,
  files,
  isLoading,
  onFolderClick,
  onPreviewFile,
  onShareItem,
  onChatWithPdf,
  onRenameItem,
  onMoveItem,
  onDeleteItem,
}: FileGridProps) => {
  if (isLoading) {
    return (
      <div className="py-20 flex flex-col items-center justify-center gap-3 text-slate-500">
        <Spinner size="lg" className="text-orange-600" />
        <p className="text-sm font-semibold">Loading items...</p>
      </div>
    );
  }

  const hasFolders = folders && folders.length > 0;
  const hasFiles = files && files.length > 0;

  if (!hasFolders && !hasFiles) {
    return <EmptyState />;
  }

  return (
    <div className="space-y-6">
      {/* Folders Section */}
      {hasFolders && (
        <div>
          <h3 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-3">Folders</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
            {folders.map((folder) => (
              <FolderCard
                key={folder.id}
                folder={folder}
                onClick={onFolderClick}
                onShare={(item: any) => onShareItem({ ...item, item_type: 'folder' })}
                onRename={(item: any) => onRenameItem({ ...item, item_type: 'folder' })}
                onMove={(item: any) => onMoveItem({ ...item, item_type: 'folder' })}
                onDelete={(item: any) => onDeleteItem({ ...item, item_type: 'folder' })}
              />
            ))}
          </div>
        </div>
      )}

      {/* Files Section */}
      {hasFiles && (
        <div>
          <h3 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-3">Files</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
            {files.map((file) => (
              <FileCard
                key={file.id}
                file={file}
                onPreview={onPreviewFile}
                onShare={(item: any) => onShareItem({ ...item, item_type: 'file' })}
                onChatWithPdf={onChatWithPdf}
                onRename={(item: any) => onRenameItem({ ...item, item_type: 'file' })}
                onMove={(item: any) => onMoveItem({ ...item, item_type: 'file' })}
                onDelete={(item: any) => onDeleteItem({ ...item, item_type: 'file' })}
              />
            ))}
          </div>
        </div>
      )}
    </div>
  );
};

export default FileGrid;
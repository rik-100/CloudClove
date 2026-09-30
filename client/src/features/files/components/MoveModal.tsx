import React, { useEffect, useState } from 'react';
import { Modal } from '@/components/ui/Modal';
import { HardDriveIcon, LucideFolder } from 'lucide-react';
import { Button } from '@/components/ui/Button';
import { useMoveFileMutation } from '@/features/files/api';
import { useMoveFolderMutation, foldersApi } from '@/features/folders/api';
import { useAppDispatch } from '@/store/hooks';
import toast from 'react-hot-toast';

interface MoveModalProps {
  item: any;
  isOpen: boolean;
  onClose: () => void;
}

const MoveModal = ({ item, isOpen, onClose }: MoveModalProps) => {
  const [availableFolders, setAvailableFolders] = useState<any[]>([]);
  const [selectedFolderId, setSelectedFolderId] = useState<string | null>(null);
  
  const [moveFile, { isLoading: isFileMoving }] = useMoveFileMutation();
  const [moveFolder, { isLoading: isFolderMoving }] = useMoveFolderMutation();
  const isMoving = isFileMoving || isFolderMoving;

  const dispatch = useAppDispatch();

  useEffect(() => {
    if (!isOpen) return;
    
    // Fetch folders to display in move modal
    // Note: We use a raw dispatch to the RTK query endpoint because we just want the list once
    dispatch(foldersApi.endpoints.getFolders.initiate({ parent_id: null }))
      .unwrap()
      .then((data) => {
        const filtered = data.folders.filter((f: any) => item?.item_type !== 'folder' || f.id !== item.id);
        setAvailableFolders(filtered);
      })
      .catch((err) => console.error(err));
  }, [item, isOpen, dispatch]);

  const handleMove = async () => {
    if (!item) return;
    try {
      if (item.item_type === 'folder') {
        await moveFolder({ id: item.id, target_folder_id: selectedFolderId }).unwrap();
      } else {
        await moveFile({ id: item.id, target_folder_id: selectedFolderId }).unwrap();
      }
      toast.success('Moved successfully');
      onClose();
    } catch (err: any) {
      toast.error(err.data?.error || 'Failed to move');
    }
  };

  return (
    <Modal isOpen={isOpen} onClose={onClose} title={`Move "${item?.name}"`}>
      <div className="space-y-4">
        <p className="text-xs font-medium text-slate-500">Select destination folder:</p>

        <div className="bg-slate-50 border border-slate-200 rounded-xl max-h-60 overflow-y-auto divide-y divide-slate-200 p-1">
          <button
            onClick={() => setSelectedFolderId(null)}
            type="button"
            className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition ${
              selectedFolderId === null
                ? 'bg-orange-50 text-orange-700 border border-orange-200 font-semibold'
                : 'text-slate-700 hover:bg-slate-100'
            }`}
          >
            <HardDriveIcon className="size-4 text-orange-600" />
            <span>My Drive (Root)</span>
          </button>

          {/* Subfolders List */}
          {availableFolders.map((folder) => (
            <button
              key={folder.id}
              onClick={() => setSelectedFolderId(folder.id)}
              type="button"
              className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition ${
                selectedFolderId === folder.id
                  ? 'bg-orange-50 text-orange-700 border border-orange-200 font-semibold'
                  : 'text-slate-700 hover:bg-slate-100'
              }`}
            >
              <LucideFolder className="size-4 text-orange-600 fill-orange-500/20" />
              <span className="truncate">{folder.name}</span>
            </button>
          ))}
        </div>

        <div className="flex items-center justify-end gap-3 pt-2">
          <Button variant="ghost" onClick={onClose} type="button">
            Cancel
          </Button>
          <Button variant="primary" isLoading={isMoving} onClick={handleMove}>
            Move Here
          </Button>
        </div>
      </div>
    </Modal>
  );
};

export default MoveModal;
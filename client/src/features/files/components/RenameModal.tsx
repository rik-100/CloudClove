import React, { useEffect, useState } from 'react';
import { Modal } from '@/components/ui/Modal';
import { Input } from '@/components/ui/Input';
import { Button } from '@/components/ui/Button';
import { useRenameFileMutation } from '@/features/files/api';
import { useRenameFolderMutation } from '@/features/folders/api';
import toast from 'react-hot-toast';

interface RenameModalProps {
  item: any;
  isOpen: boolean;
  onClose: () => void;
}

const RenameModal = ({ item, isOpen, onClose }: RenameModalProps) => {
  const [name, setName] = useState('');
  const [renameFile, { isLoading: isFileLoading }] = useRenameFileMutation();
  const [renameFolder, { isLoading: isFolderLoading }] = useRenameFolderMutation();
  const isLoading = isFileLoading || isFolderLoading;

  useEffect(() => {
    if (item) setName(item.name || '');
  }, [item]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !item) return;

    try {
      if (item.item_type === 'folder') {
        await renameFolder({ id: item.id, name: name.trim() }).unwrap();
      } else {
        await renameFile({ id: item.id, name: name.trim() }).unwrap();
      }
      toast.success('Renamed successfully');
      onClose();
    } catch (err: any) {
      toast.error(err.data?.error || 'Failed to rename');
    }
  };

  return (
    <Modal isOpen={isOpen} onClose={onClose} title={`Rename ${item?.item_type === 'folder' ? 'Folder' : 'File'}`}>
      <form className="space-y-4" onSubmit={handleSubmit}>
        <Input label="Name" value={name} onChange={(e) => setName(e.target.value)} autoFocus required />

        <div className="flex items-center justify-end gap-3 pt-2">
          <Button variant="ghost" onClick={onClose} type="button">
            Cancel
          </Button>
          <Button variant="primary" isLoading={isLoading} disabled={!name.trim()} type="submit">
            Rename
          </Button>
        </div>
      </form>
    </Modal>
  );
};

export default RenameModal;
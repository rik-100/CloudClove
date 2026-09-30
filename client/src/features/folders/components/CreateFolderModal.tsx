import React, { useState } from 'react';
import { Modal } from '@/components/ui/Modal';
import { Input } from '@/components/ui/Input';
import { Button } from '@/components/ui/Button';
import { useCreateFolderMutation } from '@/features/folders/api';
import { useAppSelector } from '@/store/hooks';
import toast from 'react-hot-toast';

interface CreateFolderModalProps {
  isOpen: boolean;
  onClose: () => void;
}

const CreateFolderModal = ({ isOpen, onClose }: CreateFolderModalProps) => {
  const [name, setName] = useState('');
  const currentFolderId = useAppSelector((state) => state.drive.currentFolderId);
  const [createFolder, { isLoading }] = useCreateFolderMutation();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    try {
      await createFolder({ name: name.trim(), parent_id: currentFolderId }).unwrap();
      toast.success('Folder created successfully');
      setName('');
      onClose();
    } catch (err: any) {
      toast.error(err.data?.error || 'Failed to create folder');
    }
  };

  return (
    <Modal isOpen={isOpen} onClose={onClose} title="New Folder">
      <form className="space-y-4" onSubmit={handleSubmit}>
        <Input
          label="Folder Name"
          placeholder="Untitled Folder"
          value={name}
          onChange={(e) => setName(e.target.value)}
          autoFocus
          required
        />

        <div className="flex items-center justify-end gap-3 pt-2">
          <Button variant="ghost" onClick={onClose} type="button">
            Cancel
          </Button>

          <Button variant="primary" type="submit" disabled={!name.trim()} isLoading={isLoading}>
            Create
          </Button>
        </div>
      </form>
    </Modal>
  );
};

export default CreateFolderModal;
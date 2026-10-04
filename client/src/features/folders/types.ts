export interface FolderItem {
  id: string;
  name: string;
  parent_id: string | null;
  owner_id?: string;
  path?: string[];
  is_trashed?: boolean;
  trashed_at?: string | null;
  created_at: string;
  updated_at?: string;
}

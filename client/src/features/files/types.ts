export interface FileItem {
  id: string;
  name: string;
  original_name?: string;
  mime_type: string;
  size: number | string;
  s3_key?: string;
  folder_id: string | null;
  owner_id?: string;
  is_trashed?: boolean;
  trashed_at?: string | null;
  created_at: string;
  updated_at?: string;
  url?: string;
}

export interface Breadcrumb {
  id: string | null;
  name: string;
}

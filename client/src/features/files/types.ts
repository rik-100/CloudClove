export interface FileItem {
  id: string;
  name: string;
  type: string;
  size: number;
  url: string;
  folder_id: string | null;
  created_at: string;
  is_starred?: boolean;
}

export interface Breadcrumb {
  id: string | null;
  name: string;
}

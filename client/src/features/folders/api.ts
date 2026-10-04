import { api } from '@/services/api';
import { FolderItem } from './types';
import { Breadcrumb } from '../files/types';

export const foldersApi = api.injectEndpoints({
  endpoints: (builder) => ({
    getFolders: builder.query<{ folders: FolderItem[] }, { parent_id: string | null }>({
      query: (params) => ({
        url: '/api/folders',
        params: {
          parent_id: params.parent_id || 'null',
        },
      }),
      providesTags: ['Folder'],
    }),
    getFolder: builder.query<{ folder: FolderItem, breadcrumbs: Breadcrumb[] }, string>({
      query: (id) => `/api/folders/${id}`,
      providesTags: (result, error, id) => [{ type: 'Folder', id }],
    }),
    createFolder: builder.mutation<{ folder: FolderItem }, { name: string, parent_id: string | null }>({
      query: (body) => ({
        url: '/api/folders',
        method: 'POST',
        body,
      }),
      invalidatesTags: ['Folder'],
    }),
    deleteFolder: builder.mutation<void, string>({
      query: (id) => ({
        url: `/api/folders/${id}`,
        method: 'DELETE',
      }),
      invalidatesTags: ['Folder', 'File', 'Trash'],
    }),
    restoreFolder: builder.mutation<void, string>({
      query: (id) => ({
        url: `/api/folders/${id}/restore`,
        method: 'POST',
      }),
      invalidatesTags: ['Folder', 'File', 'Trash'],
    }),
    permanentDeleteFolder: builder.mutation<void, string>({
      query: (id) => ({
        url: `/api/folders/${id}/permanent`,
        method: 'DELETE',
      }),
      invalidatesTags: ['Folder', 'File', 'Trash', 'User'],
    }),
    renameFolder: builder.mutation<void, { id: string, name: string }>({
      query: ({ id, name }) => ({
        url: `/api/folders/${id}/rename`,
        method: 'PATCH',
        body: { name },
      }),
      invalidatesTags: ['Folder'],
    }),
    moveFolder: builder.mutation<void, { id: string, target_folder_id: string | null }>({
      query: ({ id, target_folder_id }) => ({
        url: `/api/folders/${id}/move`,
        method: 'PATCH',
        body: { target_parent: target_folder_id },
      }),
      invalidatesTags: ['Folder'],
    }),
  }),
});

export const {
  useGetFoldersQuery,
  useGetFolderQuery,
  useCreateFolderMutation,
  useDeleteFolderMutation,
  useRestoreFolderMutation,
  usePermanentDeleteFolderMutation,
  useRenameFolderMutation,
  useMoveFolderMutation,
} = foldersApi;

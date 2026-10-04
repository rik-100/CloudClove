import { api } from '@/services/api';
import { FileItem } from './types';

export const filesApi = api.injectEndpoints({
  endpoints: (builder) => ({
    getFiles: builder.query<{ files: FileItem[] }, { folder_id: string | null, search: string, sort: string }>({
      query: (params) => ({
        url: '/api/files',
        params: {
          folder_id: params.folder_id || 'null',
          search: params.search,
          sort: params.sort,
        },
      }),
      providesTags: ['File'],
    }),
    uploadFile: builder.mutation<any, { formData: FormData } | FormData>({
      query: (arg) => {
        const formData = 'formData' in arg ? arg.formData : arg;
        return {
          url: '/api/files/upload',
          method: 'POST',
          body: formData,
        };
      },
      invalidatesTags: ['File', 'User'],
    }),
    deleteFile: builder.mutation<void, string>({
      query: (id) => ({
        url: `/api/files/${id}`,
        method: 'DELETE',
      }),
      invalidatesTags: ['File', 'Trash'],
    }),
    restoreFile: builder.mutation<void, string>({
      query: (id) => ({
        url: `/api/files/${id}/restore`,
        method: 'POST',
      }),
      invalidatesTags: ['File', 'Trash'],
    }),
    permanentDeleteFile: builder.mutation<void, string>({
      query: (id) => ({
        url: `/api/files/${id}/permanent`,
        method: 'DELETE',
      }),
      invalidatesTags: ['File', 'Trash', 'User'],
    }),
    renameFile: builder.mutation<void, { id: string, name: string }>({
      query: ({ id, name }) => ({
        url: `/api/files/${id}/rename`,
        method: 'PATCH',
        body: { name },
      }),
      invalidatesTags: ['File'],
    }),
    moveFile: builder.mutation<void, { id: string, target_folder_id: string | null }>({
      query: ({ id, target_folder_id }) => ({
        url: `/api/files/${id}/move`,
        method: 'PATCH',
        body: { target_folder: target_folder_id },
      }),
      invalidatesTags: ['File'],
    }),
    getPreview: builder.query<{ url: string, file: FileItem }, string>({
      query: (id) => `/api/files/${id}/preview`,
    }),
    createShare: builder.mutation<{ share_link: any, is_existing: boolean }, { resource_type: string, resource_id: string, permission?: string, expires_at?: string | null }>({
      query: (body) => ({
        url: '/api/shares',
        method: 'POST',
        body,
      }),
      invalidatesTags: ['Share'],
    }),
    getUserShares: builder.query<{ share_links: any[] }, void>({
      query: () => '/api/shares',
      providesTags: ['Share'],
    }),
    deleteShare: builder.mutation<void, string>({
      query: (id) => ({
        url: `/api/shares/${id}`,
        method: 'DELETE',
      }),
      invalidatesTags: ['Share'],
    }),
    getShareAccess: builder.query<any, string>({
      query: (token) => `/api/shares/access/${token}`,
    }),
  }),
});

export const {
  useGetFilesQuery,
  useUploadFileMutation,
  useDeleteFileMutation,
  useRestoreFileMutation,
  usePermanentDeleteFileMutation,
  useRenameFileMutation,
  useMoveFileMutation,
  useGetPreviewQuery,
  useCreateShareMutation,
  useGetUserSharesQuery,
  useDeleteShareMutation,
  useGetShareAccessQuery,
} = filesApi;

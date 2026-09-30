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
    uploadFile: builder.mutation<any, { formData: FormData, onUploadProgress?: (e: any) => void }>({
      query: ({ formData }) => ({
        url: '/api/files/upload',
        method: 'POST',
        body: formData,
      }),
      invalidatesTags: ['File'],
    }),
    deleteFile: builder.mutation<void, string>({
      query: (id) => ({
        url: `/api/files/${id}`,
        method: 'DELETE',
      }),
      invalidatesTags: ['File'],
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
        body: { target_folder_id },
      }),
      invalidatesTags: ['File'],
    }),
    getPreview: builder.query<{ url: string }, string>({
      query: (id) => `/api/files/${id}/preview`,
    }),
    createShare: builder.mutation<{ share_link: { token: string, id: string } }, { resource_type: string, resource_id: string, permission: string }>({
      query: (body) => ({
        url: '/api/shares',
        method: 'POST',
        body,
      }),
    }),
    deleteShare: builder.mutation<void, string>({
      query: (id) => ({
        url: `/api/shares/${id}`,
        method: 'DELETE',
      }),
    }),
  }),
});

export const {
  useGetFilesQuery,
  useUploadFileMutation,
  useDeleteFileMutation,
  useRenameFileMutation,
  useMoveFileMutation,
  useGetPreviewQuery,
  useCreateShareMutation,
  useDeleteShareMutation,
} = filesApi;

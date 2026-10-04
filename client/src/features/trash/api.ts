import { api } from '@/services/api';
import { FileItem } from '../files/types';
import { FolderItem } from '../folders/types';

export const trashApi = api.injectEndpoints({
  endpoints: (builder) => ({
    getTrash: builder.query<{ files: FileItem[]; folders: FolderItem[] }, void>({
      query: () => '/api/trash',
      providesTags: ['Trash'],
    }),
    emptyTrash: builder.mutation<{ message: string }, void>({
      query: () => ({
        url: '/api/trash/empty',
        method: 'POST',
      }),
      invalidatesTags: ['Trash', 'User', 'File', 'Folder'],
    }),
  }),
});

export const {
  useGetTrashQuery,
  useEmptyTrashMutation,
} = trashApi;

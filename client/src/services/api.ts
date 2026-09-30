import { createApi, fetchBaseQuery } from '@reduxjs/toolkit/query/react';

export const api = createApi({
  reducerPath: 'api',
  baseQuery: fetchBaseQuery({ 
    baseUrl: process.env.NEXT_PUBLIC_API_URL || 'http://localhost:3000',
    prepareHeaders: (headers) => {
      // In a real app, if you are using cookies (withCredentials), you don't need to manually set the Authorization header
      return headers;
    },
    credentials: 'include',
  }),
  tagTypes: ['User', 'Folder', 'File', 'Trash', 'Share'],
  endpoints: () => ({}),
});

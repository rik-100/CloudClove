import { api } from '@/services/api';
import { User, LoginCredentials, RegisterCredentials } from './types';

export const authApi = api.injectEndpoints({
  endpoints: (builder) => ({
    getMe: builder.query<{ user: User }, void>({
      query: () => '/api/auth/me',
      providesTags: ['User'],
    }),
    login: builder.mutation<{ user: User }, LoginCredentials>({
      query: (credentials) => ({
        url: '/api/auth/login',
        method: 'POST',
        body: credentials,
      }),
      invalidatesTags: ['User'],
    }),
    register: builder.mutation<{ user: User }, RegisterCredentials>({
      query: (credentials) => ({
        url: '/api/auth/register',
        method: 'POST',
        body: credentials,
      }),
      invalidatesTags: ['User'],
    }),
    logout: builder.mutation<void, void>({
      query: () => ({
        url: '/api/auth/logout',
        method: 'POST',
      }),
      invalidatesTags: ['User'],
    }),
  }),
});

export const {
  useGetMeQuery,
  useLoginMutation,
  useRegisterMutation,
  useLogoutMutation,
} = authApi;

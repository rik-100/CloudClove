import { configureStore } from '@reduxjs/toolkit';
import { api } from '../services/api';
import driveReducer from './slices/driveSlice';
import uploadReducer from './slices/uploadSlice';

export const store = configureStore({
  reducer: {
    [api.reducerPath]: api.reducer,
    drive: driveReducer,
    upload: uploadReducer,
  },
  middleware: (getDefaultMiddleware) =>
    getDefaultMiddleware().concat(api.middleware),
});

export type RootState = ReturnType<typeof store.getState>;
export type AppDispatch = typeof store.dispatch;

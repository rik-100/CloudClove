import { createSlice, PayloadAction } from '@reduxjs/toolkit';

interface UploadState {
  isUploading: boolean;
  uploadProgress: number;
}

const initialState: UploadState = {
  isUploading: false,
  uploadProgress: 0,
};

const uploadSlice = createSlice({
  name: 'upload',
  initialState,
  reducers: {
    setIsUploading(state, action: PayloadAction<boolean>) {
      state.isUploading = action.payload;
      if (!action.payload) {
        state.uploadProgress = 0;
      }
    },
    setUploadProgress(state, action: PayloadAction<number>) {
      state.uploadProgress = action.payload;
    },
  },
});

export const { setIsUploading, setUploadProgress } = uploadSlice.actions;
export default uploadSlice.reducer;

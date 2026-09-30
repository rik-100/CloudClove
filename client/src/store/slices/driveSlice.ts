import { createSlice, PayloadAction } from '@reduxjs/toolkit';

interface DriveState {
  currentFolderId: string | null;
  searchQuery: string;
  sortBy: string;
}

const initialState: DriveState = {
  currentFolderId: null,
  searchQuery: "",
  sortBy: "name_asc",
};

const driveSlice = createSlice({
  name: 'drive',
  initialState,
  reducers: {
    setCurrentFolderId(state, action: PayloadAction<string | null>) {
      state.currentFolderId = action.payload;
    },
    setSearchQuery(state, action: PayloadAction<string>) {
      state.searchQuery = action.payload;
    },
    setSortBy(state, action: PayloadAction<string>) {
      state.sortBy = action.payload;
    }
  },
});

export const { setCurrentFolderId, setSearchQuery, setSortBy } = driveSlice.actions;
export default driveSlice.reducer;

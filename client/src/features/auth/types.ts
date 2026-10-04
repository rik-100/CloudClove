export interface User {
  id: string;
  name: string;
  email: string;
  storage_used: number | string;
  storage_limit: number | string;
  created_at?: string;
  updated_at?: string;
}

export interface LoginCredentials {
  email: string;
  password?: string; // made optional just in case, but usually required
}

export interface RegisterCredentials {
  name: string;
  email: string;
  password?: string;
}

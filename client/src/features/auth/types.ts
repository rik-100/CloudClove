export interface User {
  id: string;
  name: string;
  email: string;
  usedSpace: number;
  // add other fields based on backend response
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

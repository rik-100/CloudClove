import ProtectedRoute from '@/components/auth/ProtectedRoute';
import DashboardLayoutClient from '@/components/layout/DashboardLayout';

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  return (
    <ProtectedRoute>
      <DashboardLayoutClient>
        {children}
      </DashboardLayoutClient>
    </ProtectedRoute>
  );
}

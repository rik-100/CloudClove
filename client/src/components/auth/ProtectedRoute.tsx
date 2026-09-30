'use client';

import { useGetMeQuery } from '@/features/auth/api';
import { useRouter, usePathname } from 'next/navigation';
import { useEffect } from 'react';

export default function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { data, isLoading } = useGetMeQuery();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (!isLoading && !data?.user) {
      if (pathname !== '/login' && pathname !== '/register') {
        router.push('/login');
      }
    }
  }, [isLoading, data, router, pathname]);

  if (isLoading) {
    return (
      <div className="h-screen w-full flex items-center justify-center bg-zinc-50">
         <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-orange-600"></div>
      </div>
    );
  }

  if (!data?.user) {
    return null; // Will redirect
  }

  return <>{children}</>;
}

'use client';

import React, { useState } from 'react';
import Sidebar from './Sidebar';
import Header from './Header';
import CreateFolderModal from '@/features/folders/components/CreateFolderModal';

const DashboardLayout = ({ children }: { children: React.ReactNode }) => {
  const [isMobileOpen, setIsMobileOpen] = useState(false);
  const [isCreateFolderOpen, setIsCreateFolderOpen] = useState(false);

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 flex flex-col">
      {/* Sidebar */}
      <Sidebar
        isMobileOpen={isMobileOpen}
        setIsMobileOpen={setIsMobileOpen}
        onCreateFolderClick={() => setIsCreateFolderOpen(true)}
      />

      {/* Main Content Workspace */}
      <div className="md:pl-64 flex flex-col flex-1">
        {/* header  */}
        <Header onMobileMenuToggle={() => setIsMobileOpen(!isMobileOpen)} />

        <main className="flex-1 p-4 md:p-6 overflow-y-auto">
          {children}
        </main>
      </div>

      {/* Create Folder Modal */}
      {isCreateFolderOpen && (
        <CreateFolderModal isOpen={isCreateFolderOpen} onClose={() => setIsCreateFolderOpen(false)} />
      )}
    </div>
  );
};

export default DashboardLayout;
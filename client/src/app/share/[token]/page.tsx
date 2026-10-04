'use client';

import React, { use } from 'react';
import Link from 'next/link';
import { DownloadIcon, FileTextIcon, LucideFolder, ExternalLinkIcon, ShieldAlertIcon } from 'lucide-react';
import { useGetShareAccessQuery } from '@/features/files/api';
import { Spinner } from '@/components/ui/Spinner';
import { formatBytes, getFileIcon } from '@/utils/assets';
import { format } from 'date-fns';

export default function PublicSharePage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = use(params);
  const { data, error, isLoading } = useGetShareAccessQuery(token);

  if (isLoading) {
    return (
      <div className="min-h-screen bg-slate-50 flex flex-col items-center justify-center gap-3">
        <Spinner size="lg" className="text-orange-600" />
        <p className="text-sm font-medium text-slate-500">Loading shared resource...</p>
      </div>
    );
  }

  if (error || !data) {
    const errMessage = (error as any)?.data?.error || 'This link has expired, was revoked, or does not exist.';
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center p-4">
        <div className="max-w-md w-full bg-white border border-slate-200 rounded-3xl p-8 text-center space-y-4">
          <div className="size-16 rounded-2xl bg-red-50 text-red-600 mx-auto flex items-center justify-center">
            <ShieldAlertIcon className="size-8" />
          </div>
          <h2 className="text-xl font-semibold text-slate-900">Link Unavailable</h2>
          <p className="text-sm text-slate-500">{errMessage}</p>
          <div className="pt-2">
            <Link
              href="/"
              className="inline-flex items-center justify-center px-5 py-2.5 bg-orange-600 hover:bg-orange-700 text-white font-medium text-sm rounded-xl transition"
            >
              Go to Drivea
            </Link>
          </div>
        </div>
      </div>
    );
  }

  const isFolder = data.resource_type === 'folder';
  const owner = data.owner;

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col">
      {/* Public Header */}
      <header className="h-16 bg-white border-b border-slate-200 px-6 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <img src="/logo.svg" alt="Drivea Logo" className="size-8" />
          <span className="text-xl font-bold uppercase tracking-wider text-slate-800">Drivea</span>
          <span className="text-xs text-slate-400 border-l border-slate-200 pl-3">Shared via Public Link</span>
        </div>

        <Link
          href="/login"
          className="text-xs font-semibold text-orange-600 hover:text-orange-700 bg-orange-50 hover:bg-orange-100 px-3.5 py-1.5 rounded-lg transition"
        >
          Sign In
        </Link>
      </header>

      {/* Main Container */}
      <main className="flex-1 max-w-4xl w-full mx-auto p-4 md:p-8 space-y-6">
        {/* Owner Info Banner */}
        <div className="bg-white border border-slate-200 rounded-2xl p-6 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
          <div>
            <span className="text-xs font-semibold text-orange-600 uppercase tracking-wider">
              {isFolder ? 'Shared Folder' : 'Shared File'}
            </span>
            <h1 className="text-2xl font-bold text-slate-900 mt-1">
              {isFolder ? data.folder?.name : data.file?.name}
            </h1>
            <p className="text-xs text-slate-500 mt-1">
              Shared by {owner?.name || 'Drivea User'} ({owner?.email})
            </p>
          </div>

          {!isFolder && data.url && (
            <a
              href={data.url}
              download={data.file?.name}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-2 px-5 py-2.5 bg-orange-600 hover:bg-orange-700 text-white text-sm font-semibold rounded-xl transition shrink-0"
            >
              <DownloadIcon className="size-4" />
              <span>Download File</span>
            </a>
          )}
        </div>

        {/* Content Viewer */}
        {isFolder ? (
          <div className="space-y-6">
            {/* Subfolders */}
            {data.subfolders?.length > 0 && (
              <div>
                <h3 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-3">Folders</h3>
                <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-4">
                  {data.subfolders.map((sf: any) => (
                    <div
                      key={sf.id}
                      className="bg-white border border-slate-200 rounded-2xl p-4 flex items-center gap-3"
                    >
                      <div className="p-2.5 rounded-xl bg-orange-50 text-orange-600 shrink-0">
                        <LucideFolder className="size-5 fill-orange-500/20" />
                      </div>
                      <span className="text-sm font-medium text-slate-800 truncate">{sf.name}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Files in Folder */}
            <div>
              <h3 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-3">Files</h3>
              {data.files?.length === 0 ? (
                <div className="p-8 text-center bg-white border border-slate-200 rounded-2xl text-slate-500 text-sm">
                  This folder is empty.
                </div>
              ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-4">
                  {data.files?.map((file: any) => (
                    <div
                      key={file.id}
                      className="bg-white border border-slate-200 rounded-2xl p-4 flex flex-col justify-between gap-3"
                    >
                      <div className="flex items-start gap-3">
                        <div className="p-2 rounded-xl bg-slate-50 border border-slate-100 shrink-0">
                          {getFileIcon(file.mime_type, 'size-5')}
                        </div>
                        <div className="min-w-0 flex-1">
                          <p className="text-sm font-medium text-slate-800 truncate" title={file.name}>
                            {file.name}
                          </p>
                          <p className="text-xs text-slate-400 mt-0.5">{formatBytes(file.size)}</p>
                        </div>
                      </div>

                      {file.url && (
                        <div className="pt-2 border-t border-slate-100 flex justify-end">
                          <a
                            href={file.url}
                            download={file.name}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-orange-50 hover:bg-orange-100 text-orange-700 text-xs font-semibold rounded-lg transition"
                          >
                            <DownloadIcon className="size-3.5" />
                            <span>Download</span>
                          </a>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        ) : (
          /* File Preview */
          <div className="bg-white border border-slate-200 rounded-3xl p-6 overflow-hidden flex flex-col items-center justify-center min-h-96">
            {data.file?.mime_type?.startsWith('image/') && data.url ? (
              <img
                src={data.url}
                alt={data.file.name}
                className="max-h-[70vh] max-w-full rounded-2xl object-contain border border-slate-100"
              />
            ) : data.file?.mime_type?.startsWith('video/') && data.url ? (
              <video
                src={data.url}
                controls
                className="max-h-[70vh] max-w-full rounded-2xl border border-slate-100"
              />
            ) : data.file?.mime_type?.startsWith('audio/') && data.url ? (
              <div className="p-8 text-center space-y-4">
                <p className="text-base font-semibold text-slate-800">{data.file.name}</p>
                <audio src={data.url} controls className="w-80" />
              </div>
            ) : data.file?.mime_type === 'application/pdf' && data.url ? (
              <iframe
                src={data.url}
                title={data.file.name}
                className="w-full h-[70vh] rounded-2xl border border-slate-100"
              />
            ) : (
              <div className="text-center p-12 space-y-3">
                <FileTextIcon className="size-16 text-slate-300 mx-auto" />
                <p className="text-base font-semibold text-slate-800">{data.file?.name}</p>
                <p className="text-xs text-slate-500">{formatBytes(data.file?.size)}</p>
                <p className="text-xs text-slate-400">Preview not available for this file type.</p>
              </div>
            )}
          </div>
        )}
      </main>
    </div>
  );
}

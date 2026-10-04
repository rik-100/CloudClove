'use client';

import React, { useState } from 'react';
import { UsersIcon, CopyIcon, CheckIcon, XIcon, LucideFolder, ExternalLinkIcon, Link2Icon } from 'lucide-react';
import { useGetUserSharesQuery, useDeleteShareMutation } from '@/features/files/api';
import { Spinner } from '@/components/ui/Spinner';
import { EmptyState } from '@/components/ui/EmptyState';
import { ConfirmDialog } from '@/components/ui/ConfirmDialog';
import { formatBytes, getFileIcon } from '@/utils/assets';
import { format } from 'date-fns';
import toast from 'react-hot-toast';

export default function SharedPage() {
  const { data, isLoading } = useGetUserSharesQuery();
  const [deleteShare, { isLoading: isRevoking }] = useDeleteShareMutation();
  const [revokeTarget, setRevokeTarget] = useState<any>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const shareLinks = data?.share_links || [];

  const handleCopyLink = async (token: string, id: string) => {
    const url = `${window.location.origin}/share/${token}`;
    try {
      await navigator.clipboard.writeText(url);
      setCopiedId(id);
      toast.success('Link copied to clipboard!');
      setTimeout(() => setCopiedId(null), 2000);
    } catch {
      toast.error('Could not copy link to clipboard');
    }
  };

  const handleRevoke = async () => {
    if (!revokeTarget) return;
    try {
      await deleteShare(revokeTarget.id).unwrap();
      toast.success('Share link revoked successfully');
      setRevokeTarget(null);
    } catch (err: any) {
      toast.error(err?.data?.error || 'Failed to revoke link');
    }
  };

  if (isLoading) {
    return (
      <div className="py-20 flex flex-col items-center justify-center gap-3 text-slate-500">
        <Spinner size="lg" className="text-orange-600" />
        <p className="text-sm font-semibold">Loading shared links...</p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header Bar */}
      <div className="flex items-center justify-between pb-2 border-b border-slate-200">
        <div className="flex items-center gap-2">
          <UsersIcon className="size-6 text-orange-600" />
          <h2 className="text-xl font-semibold text-slate-900">Shared Links</h2>
          <span className="text-xs bg-slate-100 text-slate-600 px-2 py-0.5 rounded-full font-medium">
            {shareLinks.length} active
          </span>
        </div>
      </div>

      {shareLinks.length === 0 ? (
        <EmptyState
          title="No shared links yet"
          description="Create shareable links for your files or folders from the Drive view."
          icon={Link2Icon}
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {shareLinks.map((link) => {
            const isFolder = link.resource_type === 'folder';
            const resource = link.resource || {};
            const isCopied = copiedId === link.id;

            return (
              <div
                key={link.id}
                className="bg-white border border-slate-200 rounded-2xl p-4 flex flex-col justify-between gap-4 transition hover:border-orange-200"
              >
                <div className="flex items-start gap-3">
                  <div className="p-2.5 rounded-xl bg-orange-50 border border-orange-100 shrink-0">
                    {isFolder ? (
                      <LucideFolder className="size-6 text-orange-600 fill-orange-500/20" />
                    ) : (
                      getFileIcon(resource.mime_type, 'size-6')
                    )}
                  </div>

                  <div className="min-w-0 flex-1">
                    <h4 className="text-sm font-medium text-slate-900 truncate" title={resource.name || 'Shared Resource'}>
                      {resource.name || 'Shared Resource'}
                    </h4>
                    <div className="flex items-center gap-2 text-[11px] text-slate-500 mt-1">
                      <span className="capitalize px-1.5 py-0.5 rounded bg-slate-100 font-medium text-slate-600">
                        {link.resource_type}
                      </span>
                      <span>•</span>
                      <span>{link.access_count} {link.access_count === 1 ? 'view' : 'views'}</span>
                      <span>•</span>
                      <span>{format(new Date(link.created_at), 'MMM d, yyyy')}</span>
                    </div>
                  </div>
                </div>

                {/* Actions */}
                <div className="flex items-center justify-between pt-3 border-t border-slate-100">
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => handleCopyLink(link.token, link.id)}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-orange-700 bg-orange-50 hover:bg-orange-100 rounded-lg transition"
                    >
                      {isCopied ? <CheckIcon className="size-3.5" /> : <CopyIcon className="size-3.5" />}
                      <span>{isCopied ? 'Copied' : 'Copy Link'}</span>
                    </button>

                    <a
                      href={`/share/${link.token}`}
                      target="_blank"
                      rel="noreferrer"
                      className="p-1.5 text-slate-400 hover:text-slate-700 hover:bg-slate-100 rounded-lg transition"
                      title="Open link"
                    >
                      <ExternalLinkIcon className="size-4" />
                    </a>
                  </div>

                  <button
                    type="button"
                    onClick={() => setRevokeTarget(link)}
                    className="p-1.5 text-slate-400 hover:text-red-600 hover:bg-red-50 rounded-lg transition"
                    title="Revoke link"
                  >
                    <XIcon className="size-4" />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Confirm Revoke Modal */}
      {revokeTarget && (
        <ConfirmDialog
          isOpen={!!revokeTarget}
          onClose={() => setRevokeTarget(null)}
          onConfirm={handleRevoke}
          isLoading={isRevoking}
          title="Revoke Share Link?"
          message="Anyone with this link will no longer be able to access the shared file or folder."
          confirmText="Revoke Link"
        />
      )}
    </div>
  );
}

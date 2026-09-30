import DriveView from '@/features/files/components/DriveView';

export default async function FolderPage({ params }: { params: Promise<{ folderId: string }> }) {
  const { folderId } = await params;
  return <DriveView folderId={folderId} />;
}

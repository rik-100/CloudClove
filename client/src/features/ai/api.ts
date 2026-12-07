import { api } from '@/services/api';

export interface ChatMessage {
  role: 'user' | 'assistant';
  content: string;
}

export interface ChatWithPdfRequest {
  fileId: string;
  question: string;
  history?: ChatMessage[];
}

export interface ChatWithPdfResponse {
  success: boolean;
  answer: string;
  citations?: number[];
  detailedCitations?: Array<{
    file_id: string;
    page_number: number;
    chunk_id: string;
    modality: string;
  }>;
  chunks?: Array<{
    chunkId?: string;
    chunkIndex: number;
    pageNumber?: number;
    modality?: string;
    similarity: number;
    rerankScore?: number | null;
    contentPreview: string;
    s3Key?: string | null;
    fileId?: string | null;
    fileName?: string | null;
  }>;
  fileId: string;
}

export interface PdfStatusResponse {
  fileId: string;
  fileName?: string;
  isIndexed: boolean;
  chunkCount: number;
}

export const aiApi = api.injectEndpoints({
  endpoints: (builder) => ({
    chatWithPdf: builder.mutation<ChatWithPdfResponse, ChatWithPdfRequest>({
      query: (body) => ({
        url: '/api/ai/chat',
        method: 'POST',
        body,
      }),
    }),
    ingestPdf: builder.mutation<{ success: boolean; message: string; chunkCount: number }, { fileId: string; forceReindex?: boolean }>({
      query: (body) => ({
        url: '/api/ai/ingest',
        method: 'POST',
        body,
      }),
    }),
    getPdfStatus: builder.query<PdfStatusResponse, string>({
      query: (fileId) => ({
        url: `/api/ai/status/${fileId}`,
        method: 'GET',
      }),
    }),
  }),
});

export const {
  useChatWithPdfMutation,
  useIngestPdfMutation,
  useGetPdfStatusQuery,
} = aiApi;

import { config } from '../config/aiConfig.js';

/**
 * Splits continuous text into overlapping chunks suitable for embeddings.
 * Respects paragraph, sentence, and word boundaries where practical.
 * 
 * @param {string} text - Clean text to chunk
 * @param {object} options - Optional chunkSize and chunkOverlap overrides
 * @returns {Array<{ index: number, text: string, charCount: number }>}
 */
export function chunkText(text, options = {}) {
  const chunkSize = options.chunkSize || config.chunkSize || 1000;
  const chunkOverlap = options.chunkOverlap || config.chunkOverlap || 200;

  if (!text || typeof text !== 'string') {
    return [];
  }

  const trimmed = text.trim();
  if (trimmed.length === 0) {
    return [];
  }

  // If text fits in one chunk, return it immediately
  if (trimmed.length <= chunkSize) {
    return [{ index: 0, text: trimmed, charCount: trimmed.length }];
  }

  const chunks = [];
  const step = Math.max(1, chunkSize - chunkOverlap);
  let start = 0;
  let chunkIndex = 0;

  while (start < trimmed.length) {
    let end = Math.min(start + chunkSize, trimmed.length);

    // If not at the end of the text, try to find a natural break point (paragraph > sentence > space)
    if (end < trimmed.length) {
      const slice = trimmed.slice(start, end);
      const lastParagraph = slice.lastIndexOf('\n\n');
      const lastSentence = Math.max(slice.lastIndexOf('. '), slice.lastIndexOf('.\n'), slice.lastIndexOf('? '), slice.lastIndexOf('! '));
      const lastSpace = slice.lastIndexOf(' ');

      // Only adjust boundary if break occurs in the latter half of the chunk
      if (lastParagraph > chunkSize * 0.5) {
        end = start + lastParagraph + 2;
      } else if (lastSentence > chunkSize * 0.5) {
        end = start + lastSentence + 1;
      } else if (lastSpace > chunkSize * 0.5) {
        end = start + lastSpace + 1;
      }
    }

    const chunkContent = trimmed.slice(start, end).trim();
    if (chunkContent.length > 0) {
      chunks.push({
        index: chunkIndex++,
        text: chunkContent,
        charCount: chunkContent.length,
      });
    }

    // Move start forward by step (or to end if near the end to prevent infinite loops)
    if (end >= trimmed.length) {
      break;
    }
    start = Math.max(start + 1, end - chunkOverlap);
  }

  return chunks;
}

import pdf from 'pdf-parse';

/**
 * Extracts plain text from a PDF Buffer or remote PDF URL.
 * @param {Buffer | string} input - PDF buffer or downloadable URL
 * @returns {Promise<{ text: string, numPages: number, info: any }>}
 */
export async function extractTextFromPdf(input) {
  let buffer;

  if (Buffer.isBuffer(input)) {
    buffer = input;
  } else if (typeof input === 'string' && (input.startsWith('http://') || input.startsWith('https://'))) {
    const response = await fetch(input);
    if (!response.ok) {
      throw new Error(`Failed to download PDF from URL (Status ${response.status}: ${response.statusText})`);
    }
    const arrayBuffer = await response.arrayBuffer();
    buffer = Buffer.from(arrayBuffer);
  } else {
    throw new Error('Invalid input to extractTextFromPdf: expected Buffer or HTTP/HTTPS URL');
  }

  try {
    const data = await pdf(buffer);
    const rawText = data.text || '';

    // Basic cleaning: normalize carriage returns and consecutive spaces
    const cleanedText = rawText
      .replace(/\r\n/g, '\n')
      .replace(/\r/g, '\n')
      .replace(/[ \t]+/g, ' ')
      .replace(/\n{3,}/g, '\n\n')
      .trim();

    return {
      text: cleanedText,
      numPages: data.numpages || 1,
      info: data.info || {},
    };
  } catch (err) {
    throw new Error(`PDF text extraction failed: ${err.message}`);
  }
}

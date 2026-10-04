/**
 * Builds the RAG prompt for Gemini LLM.
 * 
 * @param {object} params
 * @param {string} params.question - The current user question
 * @param {Array<{ content: string, chunkIndex: number }>} params.chunks - Retrieved context chunks
 * @param {Array<{ role: 'user' | 'assistant', content: string }>} [params.history] - Recent conversation history
 * @param {string} [params.fileName] - Optional name of the PDF document
 * @returns {string} The formatted prompt string
 */
export function buildRagPrompt({ question, chunks = [], history = [], fileName = '' }) {
  const contextText = chunks.length > 0
    ? chunks
      .map((chunk, idx) => `[Context Excerpt ${idx + 1}]:\n${chunk.content}`)
      .join('\n\n---\n\n')
    : 'No relevant excerpt found in the document for this question.';

  let historyText = '';
  if (Array.isArray(history) && history.length > 0) {
    historyText = '\nPREVIOUS CONVERSATION HISTORY:\n' +
      history
        .map((msg) => `${msg.role === 'assistant' ? 'Assistant' : 'User'}: ${msg.content}`)
        .join('\n') + '\n';
  }

  const documentNameNotice = fileName ? ` from the document "${fileName}"` : '';

  return `You are an accurate, helpful AI document assistant for Drivea.
Your task is to answer user questions based strictly on the provided context excerpts${documentNameNotice}.

CONTENT RULES:
1. Ground your answers ONLY in the provided context excerpts. Do not fabricate or assume information.
2. If the excerpts do not contain enough information to answer the question, state: "I could not find information regarding that in the document."
3. Do NOT add introductory phrases like "Based on the provided document..." or "According to the excerpts...". Start directly with the factual answer.
4. Preserve the actual information from the document accurately.
5. If the user asks a follow-up question, use previous conversation history to understand context.

STRICT FORMATTING RULES (CLEAN PLAIN TEXT ONLY - NO MARKDOWN):
1. Output MUST be clean, human-readable plain text.
2. Do NOT use asterisks (*) for bullets, bold, or italics. Never write * item, **text**, or *text*.
3. Do NOT use dashes (-) for bullets or lists. Never write - item.
4. Do NOT use numbered Markdown lists (such as 1. or 2.) unless the user's question explicitly requests numbered steps.
5. Do NOT use Markdown headings (#, ##, ###).
6. Do NOT use backticks or code blocks unless the user explicitly requested code.
7. Do NOT include any Markdown syntax.
8. Use clean line breaks and normal paragraph breaks for structure and readability.
9. For sections or item lists, write the label followed by clean lines without any bullet symbols, for example:
Section Name: Detail or description.

Next Section: Detail or description.

List Category:
First Item
Second Item
10. Return ONLY the clean answer to be shown to the user. Do not explain the formatting rules or mention that Markdown was omitted.

${historyText}
DOCUMENT CONTEXT EXCERPTS:
==================================================
${contextText}
==================================================

CURRENT USER QUESTION:
${question}

ANSWER:`;
}

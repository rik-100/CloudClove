import { GoogleGenerativeAI } from '@google/generative-ai';
import { config, getApiKey } from '../config/aiConfig.js';

let genAIInstance = null;
let cachedKey = null;

function getGenAI() {
  const apiKey = getApiKey();
  if (!apiKey) {
    throw new Error('GOOGLE_API_KEY is not set in AI/.env. Please configure your Google Gemini API key.');
  }
  if (!genAIInstance || cachedKey !== apiKey) {
    genAIInstance = new GoogleGenerativeAI(apiKey);
    cachedKey = apiKey;
  }
  return genAIInstance;
}

/**
 * Strips any unintended Markdown symbols, bullets, asterisks, and introductory boilerplate
 * to ensure 100% clean, human-readable plain text output.
 * 
 * @param {string} text - Raw model response
 * @returns {string} Clean plain text
 */
export function cleanPlainTextResponse(text) {
  if (!text || typeof text !== 'string') return '';

  let cleaned = text;

  // 1. Remove introductory phrases at start of answer
  cleaned = cleaned.replace(/^(Based on the (provided )?document,?\s*|According to the (provided )?document,?\s*|In the (provided )?document,?\s*)/i, '');

  // 2. Remove markdown headings (# Heading -> Heading)
  cleaned = cleaned.replace(/^#{1,6}\s+/gm, '');

  // 3. Remove bold and italic markers (**word** -> word, *word* -> word, __word__ -> word)
  cleaned = cleaned.replace(/\*\*([^*]+)\*\*/g, '$1');
  cleaned = cleaned.replace(/\*([^*]+)\*/g, '$1');
  cleaned = cleaned.replace(/__([^_]+)__/g, '$1');

  // 4. Remove markdown bullet characters (*, -, +) including leading whitespace
  cleaned = cleaned.replace(/^[ \t]*[*\-+]\s+/gm, '');

  // 5. Remove any leftover stray asterisks
  cleaned = cleaned.replace(/\*/g, '');

  // 6. Remove stray backticks unless part of a code block requested by user
  if (!cleaned.includes('```')) {
    cleaned = cleaned.replace(/`/g, '');
  }

  // 7. Normalize excessive consecutive line breaks (3 or more -> 2)
  cleaned = cleaned.replace(/\n{3,}/g, '\n\n');

  return cleaned.trim();
}

/**
 * Calls Gemini LLM to generate an answer from the constructed prompt.
 * 
 * @param {string} prompt - The full prompt containing system instructions, context, and question
 * @returns {Promise<string>} The generated text response
 */
export async function generateAnswer(prompt) {
  if (!prompt || typeof prompt !== 'string') {
    throw new Error('Prompt is required for LLM generation');
  }

  const ai = getGenAI();
  const primaryModel = config.llmModel || 'gemini-3.8-flash';
  const modelsToTry = [primaryModel];
  if (primaryModel !== 'gemini-flash-latest') {
    modelsToTry.push('gemini-flash-latest');
  }

  let lastError = null;

  for (const modelName of modelsToTry) {
    const model = ai.getGenerativeModel({
      model: modelName,
      generationConfig: {
        temperature: 0.2, // Low temperature for high factual accuracy
        topP: 0.95,
        maxOutputTokens: 2048,
      },
    });

    for (let attempt = 1; attempt <= 2; attempt++) {
      try {
        const result = await model.generateContent(prompt);
        const response = await result.response;
        const rawText = response.text();
        return cleanPlainTextResponse(rawText);
      } catch (error) {
        lastError = error;
        const isTransient = error.message?.includes('503') || error.message?.includes('429');
        if (isTransient && attempt < 2) {
          await new Promise((resolve) => setTimeout(resolve, 1000));
          continue;
        }
        break;
      }
    }
  }

  console.error('[LLMService] Error generating content from Gemini:', lastError?.message);
  throw new Error(`LLM generation failed: ${lastError?.message}`);
}

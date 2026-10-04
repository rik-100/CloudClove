'use client';

import React, { useState, useRef, useEffect } from 'react';
import { SparklesIcon, SendIcon, XIcon, BotIcon, UserIcon, RefreshCwIcon, FileTextIcon } from 'lucide-react';
import { useChatWithPdfMutation, ChatMessage } from '../api';
import { Spinner } from '@/components/ui/Spinner';
import toast from 'react-hot-toast';

interface ChatWithPdfPanelProps {
  file: {
    id: string;
    name: string;
    mime_type?: string;
  };
  onClose: () => void;
}

export const ChatWithPdfPanel: React.FC<ChatWithPdfPanelProps> = ({ file, onClose }) => {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [chatWithPdf, { isLoading }] = useChatWithPdfMutation();
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  // Auto-scroll to bottom of conversation
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isLoading]);

  // Focus input when file changes or panel opens
  useEffect(() => {
    inputRef.current?.focus();
    // Reset messages when switching to a different file
    setMessages([]);
  }, [file.id]);

  const handleSend = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    const query = input.trim();
    if (!query || isLoading) return;

    // Add user message
    const userMsg: ChatMessage = { role: 'user', content: query };
    const updatedMessages = [...messages, userMsg];
    setMessages(updatedMessages);
    setInput('');

    try {
      // Send query along with recent conversation history for multi-turn context
      const res = await chatWithPdf({
        fileId: file.id,
        question: query,
        history: messages.slice(-6), // Send up to last 6 messages as recent history
      }).unwrap();

      if (res?.answer) {
        const aiMsg: ChatMessage = { role: 'assistant', content: res.answer };
        setMessages([...updatedMessages, aiMsg]);
      }
    } catch (err: any) {
      console.error('Chat error:', err);
      const errMsg = err?.data?.error || err?.message || 'Failed to get answer from AI.';
      toast.error(errMsg);
      setMessages([
        ...updatedMessages,
        {
          role: 'assistant',
          content: `⚠️ Error: ${errMsg}`,
        },
      ]);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  return (
    <aside className="w-full lg:w-[420px] shrink-0 bg-white border border-slate-200 rounded-2xl shadow-sm flex flex-col h-[calc(100vh-140px)] sticky top-6 overflow-hidden transition-all duration-200">
      {/* Header */}
      <div className="px-5 py-4 border-b border-slate-100 flex items-center justify-between bg-gradient-to-r from-orange-50/50 via-white to-white">
        <div className="flex items-center gap-3 min-w-0">
          <div className="p-2 rounded-xl bg-orange-600 text-white shadow-sm shrink-0">
            <SparklesIcon className="size-4" />
          </div>
          <div className="min-w-0">
            <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-1.5">
              <span>Chat with PDF</span>
              <span className="text-[10px] uppercase font-bold tracking-wider px-1.5 py-0.5 rounded-full bg-orange-100 text-orange-700">
                AI
              </span>
            </h3>
            <p className="text-xs text-slate-500 truncate max-w-[260px] font-medium" title={file.name}>
              {file.name}
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={onClose}
          className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition-colors shrink-0"
          title="Close chat panel"
        >
          <XIcon className="size-5" />
        </button>
      </div>

      {/* Messages View */}
      <div className="flex-1 overflow-y-auto p-4 space-y-4 bg-slate-50/40">
        {/* Welcome State */}
        {messages.length === 0 && (
          <div className="h-full flex flex-col items-center justify-center text-center p-6 space-y-3 my-auto">
            <div className="size-12 rounded-2xl bg-orange-100 text-orange-600 flex items-center justify-center">
              <FileTextIcon className="size-6" />
            </div>
            <div>
              <h4 className="text-sm font-semibold text-slate-800">Ask anything about this document</h4>
              <p className="text-xs text-slate-500 mt-1 max-w-[240px]">
                I can summarize key points, locate specific information, or answer questions strictly based on{' '}
                <span className="font-semibold text-slate-700 truncate inline-block max-w-full align-bottom">
                  {file.name}
                </span>.
              </p>
            </div>
            <div className="pt-2 flex flex-col gap-1.5 w-full">
              {[
                'What is this document about?',
                'Summarize the key points.',
                'What are the main requirements or dates mentioned?',
              ].map((prompt, i) => (
                <button
                  key={i}
                  type="button"
                  onClick={() => {
                    setInput(prompt);
                    inputRef.current?.focus();
                  }}
                  className="text-left text-xs text-slate-600 bg-white hover:bg-orange-50 hover:text-orange-700 border border-slate-200 hover:border-orange-200 rounded-xl px-3 py-2 transition"
                >
                  "{prompt}"
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Message Thread */}
        {messages.map((msg, idx) => {
          const isUser = msg.role === 'user';
          return (
            <div
              key={idx}
              className={`flex items-start gap-2.5 ${isUser ? 'flex-row-reverse' : 'flex-row'}`}
            >
              <div
                className={`size-7 rounded-lg flex items-center justify-center shrink-0 text-xs font-semibold ${
                  isUser ? 'bg-orange-600 text-white' : 'bg-slate-200 text-slate-700'
                }`}
              >
                {isUser ? <UserIcon className="size-3.5" /> : <BotIcon className="size-3.5" />}
              </div>

              <div
                className={`max-w-[82%] rounded-2xl px-3.5 py-2.5 text-xs leading-relaxed ${
                  isUser
                    ? 'bg-orange-600 text-white rounded-tr-none'
                    : 'bg-white border border-slate-200 text-slate-800 rounded-tl-none shadow-2xs whitespace-pre-wrap'
                }`}
              >
                {msg.content}
              </div>
            </div>
          );
        })}

        {/* Loading / Generating State */}
        {isLoading && (
          <div className="flex items-start gap-2.5">
            <div className="size-7 rounded-lg bg-slate-200 text-slate-700 flex items-center justify-center shrink-0">
              <BotIcon className="size-3.5" />
            </div>
            <div className="bg-white border border-slate-200 rounded-2xl rounded-tl-none px-4 py-3 shadow-2xs flex items-center gap-2">
              <Spinner size="sm" className="text-orange-600" />
              <span className="text-xs text-slate-500 font-medium animate-pulse">
                Thinking and searching document...
              </span>
            </div>
          </div>
        )}

        <div ref={messagesEndRef} />
      </div>

      {/* Input Footer */}
      <form onSubmit={handleSend} className="p-3 bg-white border-t border-slate-100 flex items-center gap-2">
        <input
          ref={inputRef}
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Ask a question about this document..."
          disabled={isLoading}
          className="flex-1 bg-slate-50 hover:bg-slate-100/70 focus:bg-white text-xs text-slate-800 placeholder-slate-400 px-3.5 py-2.5 rounded-xl border border-slate-200 focus:border-orange-500 focus:outline-none transition disabled:opacity-60"
        />

        <button
          type="submit"
          disabled={isLoading || !input.trim()}
          className="p-2.5 rounded-xl bg-orange-600 hover:bg-orange-700 active:bg-orange-800 text-white font-medium disabled:opacity-40 disabled:cursor-not-allowed transition shadow-sm shrink-0"
          title="Send question"
        >
          <SendIcon className="size-4" />
        </button>
      </form>
    </aside>
  );
};

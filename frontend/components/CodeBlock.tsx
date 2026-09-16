'use client';

import { useState } from 'react';
import { Copy, Check, Terminal } from 'lucide-react';
import Prism from 'prismjs';
import 'prismjs/components/prism-sql';
import 'prismjs/components/prism-python';
import 'prismjs/components/prism-json';

interface CodeBlockProps {
  code: string;
  language?: 'python' | 'sql' | 'json' | string;
  title?: string;
  showLineNumbers?: boolean;
}

export function CodeBlock({
  code,
  language = 'sql',
  title,
  showLineNumbers = true,
}: CodeBlockProps) {
  const [copied, setCopied] = useState(false);

  const cleanCode = (code || '').trim();

  // Normalize language for Prism
  const grammarLang = language.toLowerCase() === 'python'
    ? Prism.languages.python
    : language.toLowerCase() === 'json'
    ? Prism.languages.json
    : Prism.languages.sql || Prism.languages.javascript;

  const highlightedHtml = Prism.highlight(cleanCode, grammarLang, language);

  const lines = cleanCode.split('\n');

  const handleCopy = () => {
    navigator.clipboard.writeText(cleanCode);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-950 shadow-xl">
      {/* Header Bar */}
      <div className="flex items-center justify-between border-b border-slate-800/80 bg-slate-900/60 px-4 py-2.5">
        <div className="flex items-center gap-2 text-xs font-medium text-slate-400">
          <Terminal className="h-3.5 w-3.5 text-cyan-400" />
          <span>{title || `${language.toUpperCase()} Snippet`}</span>
        </div>

        <button
          onClick={handleCopy}
          className="flex items-center gap-1.5 rounded-lg border border-slate-700/80 bg-slate-800/80 px-2.5 py-1 text-[11px] font-medium text-slate-300 transition hover:bg-slate-700 hover:text-white"
        >
          {copied ? (
            <>
              <Check className="h-3 w-3 text-emerald-400" />
              <span className="text-emerald-400">Copied</span>
            </>
          ) : (
            <>
              <Copy className="h-3 w-3" />
              <span>Copy</span>
            </>
          )}
        </button>
      </div>

      {/* Code Container */}
      <div className="relative overflow-x-auto p-4 text-xs font-mono leading-relaxed">
        {showLineNumbers ? (
          <table className="w-full border-collapse">
            <tbody>
              {lines.map((line, idx) => {
                const lineHtml = Prism.highlight(line, grammarLang, language);
                return (
                  <tr key={idx} className="hover:bg-slate-900/40">
                    <td className="w-8 select-none pr-4 text-right text-slate-600 font-mono text-[11px]">
                      {idx + 1}
                    </td>
                    <td
                      className="text-slate-200 whitespace-pre"
                      dangerouslySetInnerHTML={{ __html: lineHtml || '&nbsp;' }}
                    />
                  </tr>
                );
              })}
            </tbody>
          </table>
        ) : (
          <pre
            className="text-slate-200"
            dangerouslySetInnerHTML={{ __html: highlightedHtml }}
          />
        )}
      </div>
    </div>
  );
}

"use client";

import { Check, Copy } from "lucide-react";
import { useEffect, useState } from "react";

/**
 * Code block with Shiki syntax colours. Shiki loads on first use, and the plain
 * text shows until it is ready. Both themes are rendered; CSS in globals.css
 * picks the colours for the current theme.
 */
export function CodeBlock({ code, lang }: { code: string; lang: string }) {
  const [html, setHtml] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    let alive = true;
    import("shiki")
      .then(async ({ codeToHtml, bundledLanguages }) => {
        const language = lang in bundledLanguages ? lang : "text";
        const out = await codeToHtml(code, {
          lang: language,
          themes: { light: "github-light", dark: "github-dark" },
          defaultColor: false,
        });
        if (alive) setHtml(out);
      })
      .catch(() => {
        // keep plain text
      });
    return () => {
      alive = false;
    };
  }, [code, lang]);

  return (
    <div className="group/code relative my-2 overflow-hidden rounded-lg border border-line bg-canvas">
      <div className="flex items-center justify-between border-b border-line px-3 py-1 text-[11px] text-muted">
        <span>{lang || "code"}</span>
        <button
          onClick={() => {
            void navigator.clipboard.writeText(code);
            setCopied(true);
            setTimeout(() => setCopied(false), 1200);
          }}
          className="inline-flex items-center gap-1 hover:text-ink"
          aria-label="Copy code"
        >
          {copied ? <Check size={12} /> : <Copy size={12} />} {copied ? "Copied" : "Copy"}
        </button>
      </div>
      {html ? (
        // Shiki escapes the code it renders, so this HTML is safe to insert.
        <div className="code-shiki overflow-x-auto p-3 font-mono text-[13px] leading-snug" dangerouslySetInnerHTML={{ __html: html }} />
      ) : (
        <pre className="overflow-x-auto p-3 font-mono text-[13px] leading-snug">
          <code>{code}</code>
        </pre>
      )}
    </div>
  );
}

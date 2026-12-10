"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import Link from "next/link";
import type { Citation } from "@/lib/contract";
import { mentionsToMarkdown, useMentionData } from "@/lib/mentions";
import { cn } from "@/lib/utils";
import { CitationChip } from "./citation-chip";
import { CodeBlock } from "./code-block";

/**
 * Renders message markdown (F5). Citation markers like [S2] become chips (F8)
 * when a matching citation exists; unknown ids stay as plain text.
 * Raw HTML in messages is not rendered (react-markdown's default).
 */
export function Markdown({ body, citations = [], className }: { body: string; citations?: Citation[]; className?: string }) {
  const mentionData = useMentionData();
  const known = new Set(citations.map((c) => c.ref));
  const withLinks = mentionsToMarkdown(body, mentionData).replace(/\[(S\d+)\](?!\()/g, (all, ref: string) => (known.has(ref) ? `[${ref}](#cite-${ref})` : all));

  return (
    <div className={cn("prose-recolly min-w-0 break-words text-sm leading-relaxed", className)}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a({ href, children }) {
            if (href?.startsWith("#cite-")) {
              const c = citations.find((x) => x.ref === href.slice(6));
              if (c) return <CitationChip citation={c} />;
            }
            if (href?.startsWith("#mention-")) {
              const isMe = href === `#mention-user-${mentionData.me?.id}`;
              return (
                <span className={cn("rounded px-0.5 font-medium", isMe ? "bg-warn-soft text-warn" : href === "#mention-agent" ? "bg-accent-soft text-accent" : "bg-accent-2-soft text-accent-2")}>
                  {children}
                </span>
              );
            }
            if (href?.startsWith("/")) {
              return (
                <Link href={href} className="rounded bg-accent-soft px-0.5 font-medium text-accent hover:underline">
                  {children}
                </Link>
              );
            }
            return (
              <a href={href} target="_blank" rel="noreferrer noopener" className="text-accent underline-offset-2 hover:underline">
                {children}
              </a>
            );
          },
          p: ({ children }) => <p className="my-1">{children}</p>,
          ul: ({ children }) => <ul className="my-1 list-disc pl-5">{children}</ul>,
          ol: ({ children }) => <ol className="my-1 list-decimal pl-5">{children}</ol>,
          blockquote: ({ children }) => <blockquote className="my-1 border-l-2 border-line pl-3 text-muted">{children}</blockquote>,
          table: ({ children }) => (
            <div className="my-2 overflow-x-auto">
              <table className="border-collapse text-xs">{children}</table>
            </div>
          ),
          th: ({ children }) => <th className="border border-line px-2 py-1 text-left">{children}</th>,
          td: ({ children }) => <td className="border border-line px-2 py-1">{children}</td>,
          pre: ({ children }) => <>{children}</>,
          code({ className, children }) {
            const isBlock = /language-/.test(className ?? "") || String(children).includes("\n");
            return isBlock ? (
              <CodeBlock code={String(children).replace(/\n$/, "")} lang={/language-([\w+-]+)/.exec(className ?? "")?.[1] ?? ""} />
            ) : (
              <code className="rounded bg-surface-2 px-1 py-0.5 font-mono text-[0.85em]">{children}</code>
            );
          },
        }}
      >
        {withLinks}
      </ReactMarkdown>
    </div>
  );
}

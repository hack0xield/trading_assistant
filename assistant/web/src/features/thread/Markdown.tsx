// Replies and thinking summaries as markdown with GitHub's extensions (AC-40). The model's output is untrusted (spec 9.2):
// no HTML plugin, so HTML shows as text, and no image loads by itself, since its address can carry
// data out; it shows as a link.

import { MarkdownTextPrimitive } from "@assistant-ui/react-markdown";
import type { ComponentProps } from "react";
import remarkGfm from "remark-gfm";

function ExternalLink({ node: _, children, ...props }: ComponentProps<"a"> & { node?: unknown }) {
  // A footnote's link stays on the page.
  const target = props.href?.startsWith("#") ? undefined : "_blank";
  return (
    <a {...props} target={target} rel="noreferrer" className="underline underline-offset-2">
      {children}
    </a>
  );
}

function ImageLink({ src, alt }: ComponentProps<"img">) {
  return (
    <ExternalLink href={typeof src === "string" ? src : undefined}>{alt || "image"}</ExternalLink>
  );
}

/** A wide table scrolls inside the message, so it never widens the page. */
function Table({ node: _, ...props }: ComponentProps<"table"> & { node?: unknown }) {
  return (
    <div className="max-w-full overflow-x-auto">
      <table {...props} className="border-collapse" />
    </div>
  );
}

const components = { a: ExternalLink, img: ImageLink, table: Table };
const remarkPlugins = [remarkGfm];

const STYLE = [
  "flex min-w-0 flex-col gap-2 break-words",
  "[&_h1]:text-base [&_h1]:font-semibold [&_h2]:text-base [&_h2]:font-semibold [&_h3]:font-semibold",
  "[&_ul]:list-disc [&_ul]:pl-5 [&_ol]:list-decimal [&_ol]:pl-5",
  "[&_blockquote]:border-l-2 [&_blockquote]:pl-3 [&_blockquote]:text-muted-foreground",
  "[&_code]:rounded-sm [&_code]:bg-surface-2 [&_code]:px-1 [&_code]:font-mono",
  "[&_pre]:overflow-x-auto [&_pre]:rounded-md [&_pre]:border [&_pre]:bg-surface-2 [&_pre]:p-2",
  "[&_pre_code]:bg-transparent [&_pre_code]:p-0",
  "[&_th]:border [&_th]:bg-surface-2 [&_th]:px-2 [&_th]:py-1 [&_th]:text-left [&_th]:font-semibold",
  "[&_td]:border [&_td]:px-2 [&_td]:py-1 [&_td]:align-top",
  "[&_.task-list-item]:list-none [&_.sr-only]:sr-only",
].join(" ");

/** The markdown of the text or thinking part it is rendered in. */
export function Markdown() {
  return (
    <MarkdownTextPrimitive
      smooth={false}
      className={STYLE}
      components={components}
      remarkPlugins={remarkPlugins}
    />
  );
}

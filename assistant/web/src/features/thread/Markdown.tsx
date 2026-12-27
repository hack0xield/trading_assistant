// Replies and thinking summaries as markdown with GitHub's extensions (AC-40). The model's output is untrusted (spec 9.2):
// no HTML plugin, so HTML shows as text, and no image loads by itself, since its address can carry
// data out; it shows as a link.

import { MarkdownTextPrimitive, type SyntaxHighlighterProps } from "@assistant-ui/react-markdown";
import type { ComponentProps } from "react";
import remarkGfm from "remark-gfm";

function ExternalLink({ node: _, children, ...props }: ComponentProps<"a"> & { node?: unknown }) {
  // A footnote's link stays on the page.
  const target = props.href?.startsWith("#") ? undefined : "_blank";
  return (
    <a
      {...props}
      target={target}
      rel="noreferrer"
      className="text-foreground underline underline-offset-2"
    >
      {children}
    </a>
  );
}

function ImageLink({ src, alt }: ComponentProps<"img">) {
  return (
    <ExternalLink href={typeof src === "string" ? src : undefined}>{alt || "image"}</ExternalLink>
  );
}

/** A table scrolls inside its own box, so it never widens the page. */
function Table({ node: _, ...props }: ComponentProps<"table"> & { node?: unknown }) {
  return (
    <div className="max-w-full overflow-x-auto rounded-md border">
      <table {...props} className="w-full border-separate border-spacing-0 text-[13px]" />
    </div>
  );
}

/** A figure alone: a sign, a currency, digits, `%` or `R`. */
const NUMBER = /^[+\-−]?[$€£]?(\d{1,3}([,\s]\d{3})+|\d+)(\.\d+)?\s?(%|R)?$/;

type Node = { value?: string; children?: Node[] };

const textOf = (node: Node | undefined): string =>
  node?.value ?? node?.children?.map(textOf).join("") ?? "";

/** A cell that holds only a number is right-aligned; the column's own alignment wins. */
function Cell({ node, ...props }: ComponentProps<"td"> & { node?: Node }) {
  const figure = NUMBER.test(textOf(node).trim());
  return <td {...props} className={figure ? "text-right tabular-nums" : undefined} />;
}

/** A code block without the line break that ends its text, so the caret ends its last line. */
function CodeBlock({ node, components: { Pre, Code }, code }: SyntaxHighlighterProps) {
  return (
    <Pre>
      <Code node={node}>{code.replace(/\n$/, "")}</Code>
    </Pre>
  );
}

const components = {
  a: ExternalLink,
  img: ImageLink,
  table: Table,
  td: Cell,
  SyntaxHighlighter: CodeBlock,
};
const remarkPlugins = [remarkGfm];

// The block caret of a reply being written ends its last line: of its last block, of the last item
// when that block is a list, or of the code when it is a code block. Each target names its parent,
// since `:is()` holds whole selectors: `&>:is(X,P>li)` would need the li's parent to be `&` too.
const CARET = [
  "[&[data-status=running]_:is([data-status=running]>:not(ol,ul,pre):last-child,[data-status=running]>:is(ol,ul):last-child>li:last-child,[data-status=running]>pre:last-child>code)]:after:ml-0.5",
  "[&[data-status=running]_:is([data-status=running]>:not(ol,ul,pre):last-child,[data-status=running]>:is(ol,ul):last-child>li:last-child,[data-status=running]>pre:last-child>code)]:after:inline-block",
  "[&[data-status=running]_:is([data-status=running]>:not(ol,ul,pre):last-child,[data-status=running]>:is(ol,ul):last-child>li:last-child,[data-status=running]>pre:last-child>code)]:after:h-4",
  "[&[data-status=running]_:is([data-status=running]>:not(ol,ul,pre):last-child,[data-status=running]>:is(ol,ul):last-child>li:last-child,[data-status=running]>pre:last-child>code)]:after:w-[7px]",
  "[&[data-status=running]_:is([data-status=running]>:not(ol,ul,pre):last-child,[data-status=running]>:is(ol,ul):last-child>li:last-child,[data-status=running]>pre:last-child>code)]:after:bg-foreground",
  "[&[data-status=running]_:is([data-status=running]>:not(ol,ul,pre):last-child,[data-status=running]>:is(ol,ul):last-child>li:last-child,[data-status=running]>pre:last-child>code)]:after:align-[-3px]",
  "[&[data-status=running]_:is([data-status=running]>:not(ol,ul,pre):last-child,[data-status=running]>:is(ol,ul):last-child>li:last-child,[data-status=running]>pre:last-child>code)]:after:content-['']",
];

const STYLE = [
  "flex min-w-0 flex-col gap-2 break-words",
  "[&_:is(h1,h2,h3,h4,h5,h6)]:text-[15px] [&_:is(h1,h2,h3,h4,h5,h6)]:font-semibold",
  "[&_ul]:list-disc [&_ul]:pl-5 [&_ol]:list-decimal [&_ol]:pl-5",
  "[&_li+li]:mt-1 [&_li>:is(ul,ol)]:mt-1",
  "[&_blockquote]:border-l-2 [&_blockquote]:pl-3 [&_blockquote]:text-muted-foreground",
  "[&_code]:rounded-sm [&_code]:bg-surface-2 [&_code]:px-1 [&_code]:font-mono [&_code]:text-[12.5px]",
  "[&_pre]:max-h-60 [&_pre]:overflow-auto [&_pre]:rounded-md [&_pre]:bg-surface-2 [&_pre]:px-2.5",
  "[&_pre]:py-1.5 [&_pre]:text-xs [&_pre_code]:bg-transparent [&_pre_code]:p-0 [&_pre_code]:text-xs",
  // Tables as `backtester`'s: 28 px rows, a line between rows only.
  "[&_th]:h-7 [&_th]:border-b [&_th]:px-2 [&_th]:text-left [&_th]:whitespace-nowrap",
  "[&_th]:text-xs [&_th]:font-medium [&_th]:text-muted-foreground",
  "[&_td]:h-7 [&_td]:border-b [&_td]:px-2 [&_td]:whitespace-nowrap",
  "[&_tbody_tr:last-child_td]:border-b-0",
  "[&_.task-list-item]:list-none [&_.sr-only]:sr-only",
  ...CARET,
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

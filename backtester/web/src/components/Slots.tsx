import { Fragment, type ReactNode } from "react";

/** A translated text with `{name}` slots filled by nodes, so a slot can carry its own style. */
export function Slots({ text, nodes }: { text: string; nodes: Record<string, ReactNode> }) {
  return (
    <>
      {text.split(/(\{\w+\})/).map((part, i) => {
        const name = /^\{(\w+)\}$/.exec(part)?.[1];
        // biome-ignore lint/suspicious/noArrayIndexKey: the parts of one fixed template
        return <Fragment key={i}>{name && name in nodes ? nodes[name] : part}</Fragment>;
      })}
    </>
  );
}

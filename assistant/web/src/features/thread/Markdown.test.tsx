import "@testing-library/jest-dom/vitest";
import {
  AssistantRuntimeProvider,
  TextMessagePartProvider,
  type ThreadMessage,
  useExternalStoreRuntime,
} from "@assistant-ui/react";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { Markdown } from "./Markdown";

afterEach(cleanup);

function Part({ text }: { text: string }) {
  const runtime = useExternalStoreRuntime<ThreadMessage>({ messages: [], onNew: async () => {} });
  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <TextMessagePartProvider text={text}>
        <Markdown />
      </TextMessagePartProvider>
    </AssistantRuntimeProvider>
  );
}

test("rt_ac40_ renders markdown", () => {
  render(<Part text={"## Levels\n\n- **support** at `1900`\n\n[news](https://example.com/n)"} />);

  expect(screen.getByRole("heading", { name: "Levels" })).toBeInTheDocument();
  expect(screen.getByRole("listitem")).toHaveTextContent("support at 1900");
  expect(screen.getByText("support").tagName).toBe("STRONG");
  expect(screen.getByRole("link", { name: "news" })).toHaveAttribute("rel", "noreferrer");
});

test("rt_ac40_ shows HTML as text, never as HTML", () => {
  const html = '<img src="x" onerror="alert(1)"><script>alert(2)</script>';
  const { container } = render(<Part text={`before\n\n${html}\n\nand <b>inline</b>`} />);

  expect(container).toHaveTextContent(html);
  expect(container).toHaveTextContent("and <b>inline</b>");
  expect(container.querySelector("img, script, b")).toBeNull();
});

test("loads no image by itself", () => {
  const { container } = render(<Part text="![chart](https://evil.example/p.png?d=secret)" />);

  expect(container.querySelector("img")).toBeNull();
  expect(screen.getByRole("link", { name: "chart" })).toHaveAttribute(
    "href",
    "https://evil.example/p.png?d=secret",
  );
});

test("rt_ac40_ renders a GFM table with its header and cells", () => {
  render(<Part text={"| Level | Price |\n| --- | ---: |\n| support | 1900 |"} />);

  const headers = screen.getAllByRole("columnheader").map((cell) => cell.textContent);
  const cells = screen.getAllByRole("cell").map((cell) => cell.textContent);
  expect(headers).toEqual(["Level", "Price"]);
  expect(cells).toEqual(["support", "1900"]);
  expect(screen.getByRole("table").parentElement).toHaveClass("overflow-x-auto");
});

test("rt_ac40_ renders strikethrough and a bare link", () => {
  render(<Part text={"~~old~~ see https://example.com/a"} />);

  expect(screen.getByText("old").tagName).toBe("DEL");
  const link = screen.getByRole("link", { name: "https://example.com/a" });
  expect(link).toHaveAttribute("href", "https://example.com/a");
  expect(link).toHaveAttribute("target", "_blank");
});

test("rt_ac40_ renders a task list with read-only checkboxes", () => {
  render(<Part text={"- [x] stop set\n- [ ] size checked"} />);

  const [done, open] = screen.getAllByRole("checkbox");
  expect(done).toBeChecked();
  expect(done).toBeDisabled();
  expect(open).not.toBeChecked();
  expect(open).toBeDisabled();
});

test("rt_ac40_ shows HTML in a table cell as text", () => {
  const html = '<img src="x" onerror="alert(1)">';
  const { container } = render(<Part text={`| Note |\n| --- |\n| ${html} |`} />);

  expect(screen.getByRole("cell")).toHaveTextContent(html);
  expect(container.querySelector("img")).toBeNull();
});

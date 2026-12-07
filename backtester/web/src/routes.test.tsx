import { render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { describe, expect, it } from "vitest";
import { routes } from "./routes";

function open(path: string) {
  render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: [path] })} />);
}

// B1-minimal-chart AC-33
describe("routes", () => {
  it("shows how to open a run on /", () => {
    open("/");
    expect(screen.getByText("Open a run from its link; bt run prints it.")).toBeInTheDocument();
  });

  it.each(["/nope", "/runs", "/runs/A/B", "/api-docs"])("shows Page not found. on %s", (path) => {
    open(path);
    expect(screen.getByText("Page not found.")).toBeInTheDocument();
  });
});

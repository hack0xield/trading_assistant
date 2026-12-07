import { createBrowserRouter, type RouteObject } from "react-router";
import { RunViewer } from "@/features/run-viewer/RunViewer";

function Home() {
  return <p className="p-6">Open a run from its link; bt run prints it.</p>;
}

function NotFound() {
  return <p className="p-6">Page not found.</p>;
}

/** Every run opens at its own path with its ID in it (ARCH-5.4). */
export const routes: RouteObject[] = [
  { path: "/", element: <Home /> },
  { path: "/runs/:runId", element: <RunViewer /> },
  { path: "*", element: <NotFound /> },
];

export const router = () => createBrowserRouter(routes);

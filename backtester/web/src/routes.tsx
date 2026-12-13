import { createBrowserRouter, Navigate, Outlet, type RouteObject } from "react-router";
import { TopBar } from "@/components/TopBar";
import { DataPage } from "@/features/data-view/DataPage";
import { JobPage } from "@/features/jobs/JobPage";
import { LaunchPage } from "@/features/launcher/LaunchPage";
import { RunViewer } from "@/features/run-viewer/RunViewer";
import { RunsPage } from "@/features/runs/RunsPage";
import { useT } from "@/lib/i18n";

/** The top bar on every page (AC-16). */
function Shell() {
  return (
    <div className="flex min-h-svh flex-col">
      <TopBar />
      <Outlet />
    </div>
  );
}

function NotFound() {
  const t = useT();
  return <p className="p-6">{t("not_found")}</p>;
}

/** Every run opens at its own path with its ID in it (ARCH-5.4). */
export const routes: RouteObject[] = [
  {
    element: <Shell />,
    children: [
      { path: "/", element: <Navigate to="/strategies" replace /> },
      { path: "/strategies", element: <RunsPage /> },
      { path: "/strategies/:type", element: <RunsPage /> },
      { path: "/strategies/:type/:name", element: <RunsPage /> },
      { path: "/data", element: <DataPage /> },
      { path: "/launch", element: <LaunchPage /> },
      { path: "/jobs/:jobId", element: <JobPage /> },
      { path: "/runs/:runId", element: <RunViewer /> },
      { path: "*", element: <NotFound /> },
    ],
  },
];

export const router = () => createBrowserRouter(routes);

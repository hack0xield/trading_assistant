import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "react-router";
import { I18nProvider } from "./lib/i18n";
import { initTheme } from "./lib/theme";
import { router } from "./routes";
import "./index.css";

// No retries: an error shows at once, and Retry repeats only the failed requests (plan 1.12).
const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });

initTheme();

const root = document.getElementById("root");
if (root) {
  createRoot(root).render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <I18nProvider>
          <RouterProvider router={router()} />
        </I18nProvider>
      </QueryClientProvider>
    </StrictMode>,
  );
}

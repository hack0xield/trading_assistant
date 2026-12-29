import { QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { createBrowserRouter, RouterProvider } from "react-router";
import { createQueryClient } from "./api/client";
import { routes } from "./routes";
import { onChatTapped } from "./sw/onChatTapped";

export function App() {
  const [queryClient] = useState(createQueryClient);
  const [router] = useState(() => createBrowserRouter(routes));
  // Here, not in a page: a notification can be tapped with any page open (`A3-push` AC-15).
  useEffect(
    () =>
      onChatTapped((path) => {
        // Also to the chat already open: moving closes the chat list a phone shows over it.
        void router.navigate(path, { replace: router.state.location.pathname === path });
      }),
    [router],
  );
  return (
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
}

import { Navigate, Outlet, type RouteObject } from "react-router";
import { Button } from "#components/ui/button";
import { useMe } from "./api/client";
import { ChatLayout } from "./features/chats/ChatLayout";
import { LoginPage } from "./features/login/LoginPage";

/** Without a session only the login page shows (AC-4). */
function RequireSession() {
  const me = useMe();
  if (me.data) return <Outlet />;
  if (me.data === null) return <Navigate to="/login" replace />;
  if (me.isError) {
    return (
      <main className="flex h-dvh flex-col items-center justify-center gap-3 p-4">
        <p role="alert">The service is not answering.</p>
        <Button variant="outline" className="max-md:h-11" onClick={() => void me.refetch()}>
          Retry
        </Button>
      </main>
    );
  }
  return null;
}

export const routes: RouteObject[] = [
  { path: "/login", element: <LoginPage /> },
  {
    element: <RequireSession />,
    children: [
      { path: "/chats/:chatId?", element: <ChatLayout /> },
      { path: "/settings", element: <ChatLayout settings /> },
    ],
  },
  { path: "*", element: <Navigate to="/chats" replace /> },
];

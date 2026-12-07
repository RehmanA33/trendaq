import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, Navigate, RouterProvider } from "react-router";
import { Toaster } from "sonner";
import { api, ApiError } from "./api";
import Login from "./pages/Login";
import Terminal from "./pages/Terminal";
import { useStore, type User } from "./store";
import { Spinner } from "./ui";
import "./styles.css";

const qc = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      retry: (n, e) => !(e instanceof ApiError && [400, 401, 404, 409].includes(e.status)) && n < 2,
    },
  },
});

export function useAuthCheck() {
  const setUser = useStore((s) => s.setUser);
  return useQuery({
    queryKey: ["auth_me"],
    queryFn: async () => {
      const res = await api<{ ok: boolean; user?: User }>("/auth/me");
      if (res?.ok && res?.user) {
        setUser(res.user);
        return res.user;
      }
      return null;
    },
    staleTime: 60 * 1000,
    retry: 1,
  });
}

/** Private route: not signed in -> /login */
function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { data: user, isLoading, isError } = useAuthCheck();

  if (isLoading) {
    return (
      <div className="grid h-screen w-screen place-items-center bg-bg">
        <Spinner className="size-6 text-accent" />
      </div>
    );
  }

  if (isError || !user) {
    return <Navigate to="/login" replace />;
  }

  return <>{children}</>;
}

/** Public-only route: already signed in -> the terminal (/) */
function PublicOnlyRoute({ children }: { children: React.ReactNode }) {
  const { data: user, isLoading } = useAuthCheck();

  if (isLoading) {
    return (
      <div className="grid h-screen w-screen place-items-center bg-bg">
        <Spinner className="size-6 text-accent" />
      </div>
    );
  }

  if (user) {
    return <Navigate to="/" replace />;
  }

  return <>{children}</>;
}

const router = createBrowserRouter([
  {
    path: "/login",
    element: (
      <PublicOnlyRoute>
        <Login />
      </PublicOnlyRoute>
    ),
  },
  {
    path: "/",
    element: (
      <ProtectedRoute>
        <Terminal />
      </ProtectedRoute>
    ),
  },
  { path: "*", element: <Navigate to="/" replace /> },
], { basename: import.meta.env.BASE_URL.replace(/\/$/, "") || undefined });

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
      <Toaster
        theme="light"
        position="bottom-right"
        toastOptions={{ style: { background: "#ffffff", border: "1px solid #e8e8ec", color: "#111116", fontFamily: "Inter", fontSize: 14 } }}
      />
    </QueryClientProvider>
  </StrictMode>,
);

import { lazy, Suspense, useState, type ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MotionConfig } from "motion/react";
import { AuthProvider, useAuth } from "./lib/auth";
import { ToastProvider } from "./lib/toast";
import { AppShell } from "./components/AppShell";
import { Login } from "./pages/Login";
import { Overview } from "./pages/Overview";
import { Spinner } from "./components/ui";

// Heavier pages load on demand so the first screen is fast.
const Ask = lazy(() => import("./pages/Ask").then((m) => ({ default: m.Ask })));
const Approvals = lazy(() => import("./pages/Approvals").then((m) => ({ default: m.Approvals })));
const Jobs = lazy(() => import("./pages/Jobs").then((m) => ({ default: m.Jobs })));
const Companies = lazy(() => import("./pages/Companies").then((m) => ({ default: m.Companies })));
const Applications = lazy(() => import("./pages/Applications").then((m) => ({ default: m.Applications })));
const Drafts = lazy(() => import("./pages/Drafts").then((m) => ({ default: m.Drafts })));
const Interview = lazy(() => import("./pages/Interview").then((m) => ({ default: m.Interview })));
const Profile = lazy(() => import("./pages/Profile").then((m) => ({ default: m.Profile })));

function FullPageSpinner() {
  return <div className="grid min-h-dvh place-items-center bg-ink-950"><Spinner className="size-6 text-brand-300" /></div>;
}

function RequireAuth({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <FullPageSpinner />;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  return <>{children}</>;
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<Login mode="login" />} />
      <Route path="/register" element={<Login mode="register" />} />
      <Route element={<RequireAuth><AppShell /></RequireAuth>}>
        <Route index element={<Overview />} />
        {([
          ["ask", <Ask />], ["approvals", <Approvals />], ["jobs", <Jobs />], ["companies", <Companies />],
          ["applications", <Applications />], ["drafts", <Drafts />], ["interview", <Interview />], ["profile", <Profile />],
        ] as const).map(([path, el]) => (
          <Route key={path} path={path} element={<Suspense fallback={<div className="grid h-60 place-items-center"><Spinner className="size-5 text-brand-300" /></div>}>{el}</Suspense>} />
        ))}
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export function makeQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { refetchOnWindowFocus: true, retry: 1 } } });
}

export default function App() {
  const [qc] = useState(makeQueryClient);
  return (
    <QueryClientProvider client={qc}>
      <MotionConfig reducedMotion="user">
        <BrowserRouter>
          <AuthProvider>
            <ToastProvider>
              <AppRoutes />
            </ToastProvider>
          </AuthProvider>
        </BrowserRouter>
      </MotionConfig>
    </QueryClientProvider>
  );
}

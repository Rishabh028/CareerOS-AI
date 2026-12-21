import React, { useEffect, useState } from "react";
import { BrowserRouter, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Shell } from "./components/Shell";
import { FeedPage } from "./pages/FeedPage";
import { TrackerPage } from "./pages/TrackerPage";
import { ProfilePage } from "./pages/ProfilePage";
import { AgentsPage } from "./pages/AgentsPage";
import { AuthPage } from "./pages/AuthPage";
import { LegalPage } from "./pages/LegalPage";
import { api, getStoredToken, setAuthSession } from "./lib/api";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 20_000,
      refetchOnWindowFocus: false,
    },
  },
});

function AuthenticatedRoutes() {
  const navigate = useNavigate();
  const location = useLocation();
  const [token, setToken] = useState<string | null>(() => getStoredToken());

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const oauthToken = params.get("auth_token");
    const isNewUser = params.get("new_user") === "1";
    if (oauthToken) {
      localStorage.setItem("careeros_auth_token", oauthToken);
      api
        .me()
        .then((user) => {
          setAuthSession(oauthToken, user);
          setToken(oauthToken);
          queryClient.clear();
          window.history.replaceState({}, "", isNewUser ? "/profile" : "/");
          navigate(isNewUser ? "/profile" : "/", { replace: true });
        })
        .catch(() => {
          localStorage.removeItem("careeros_auth_token");
        });
    }
  }, [navigate]);

  useEffect(() => {
    const syncAuth = () => {
      const next = getStoredToken();
      setToken(next);
      if (!next) {
        queryClient.clear();
      }
    };
    window.addEventListener("careeros-auth-changed", syncAuth);
    window.addEventListener("storage", syncAuth);
    return () => {
      window.removeEventListener("careeros-auth-changed", syncAuth);
      window.removeEventListener("storage", syncAuth);
    };
  }, []);

  if (location.pathname === "/privacy") {
    return <LegalPage mode="privacy" />;
  }
  if (location.pathname === "/terms") {
    return <LegalPage mode="terms" />;
  }

  if (!token) {
    return (
      <AuthPage
        onSuccess={(isNewUser) => {
          setToken(getStoredToken());
          queryClient.clear();
          navigate(isNewUser ? "/profile" : "/");
        }}
      />
    );
  }

  return (
    <Shell>
      <Routes>
        <Route path="/" element={<FeedPage />} />
        <Route path="/jobs/:jobId" element={<FeedPage />} />
        <Route path="/tracker" element={<TrackerPage />} />
        <Route path="/profile" element={<ProfilePage />} />
        <Route path="/agents" element={<AgentsPage />} />
      </Routes>
    </Shell>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AuthenticatedRoutes />
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, Navigate, NavLink, Outlet, Route, Routes } from "react-router";
import { AuthProvider, useAuth } from "./auth";
import { BusinessesPage } from "./pages/BusinessesPage";
import { BusinessPage } from "./pages/BusinessPage";
import { ConfirmEmailPage } from "./pages/ConfirmEmailPage";
import { ForgotPasswordPage } from "./pages/ForgotPasswordPage";
import { HistoryPage } from "./pages/HistoryPage";
import { LoginPage } from "./pages/LoginPage";
import { MemberPage } from "./pages/MemberPage";
import { ProfilePage } from "./pages/ProfilePage";
import { PublicPage } from "./pages/PublicPage";
import { RegisterPage } from "./pages/RegisterPage";
import { ResetPasswordPage } from "./pages/ResetPasswordPage";
import "./styles.css";

function Layout() {
  const { user, logout } = useAuth();
  return (
    <>
      <header>
        <Link to="/" className="brand">Booking Marketplace</Link>
        {user && (
          <nav>
            <NavLink to="/businesses">Businesses</NavLink>
            <NavLink to="/" end>Profile</NavLink>
            <button className="secondary" onClick={() => logout()}>Log out</button>
          </nav>
        )}
      </header>
      <main><Outlet /></main>
    </>
  );
}

const UsersOnly = () => (useAuth().user ? <Outlet /> : <Navigate to="/login" replace />);
const GuestsOnly = () => (useAuth().user ? <Navigate to="/" replace /> : <Outlet />);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route element={<Layout />}>
            <Route element={<UsersOnly />}>
              <Route index element={<ProfilePage />} />
              <Route path="businesses" element={<BusinessesPage />} />
              <Route path="businesses/:vendorId" element={<BusinessPage />} />
              <Route path="businesses/:vendorId/history" element={<HistoryPage />} />
              <Route path="businesses/:vendorId/members/:memberId" element={<MemberPage />} />
            </Route>
            <Route element={<GuestsOnly />}>
              <Route path="login" element={<LoginPage />} />
              <Route path="register" element={<RegisterPage />} />
              <Route path="password/forgot" element={<ForgotPasswordPage />} />
            </Route>
            <Route path="b/:vendorId" element={<PublicPage />} />
            <Route path="register/confirm" element={<ConfirmEmailPage />} />
            <Route path="password/reset" element={<ResetPasswordPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  </StrictMode>,
);

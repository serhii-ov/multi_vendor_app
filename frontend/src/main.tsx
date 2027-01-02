import { StrictMode, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, Navigate, NavLink, Outlet, Route, Routes, useLocation } from "react-router";
import { AuthProvider, useAuth } from "./auth";
import { BusinessesPage } from "./pages/BusinessesPage";
import { BusinessPage } from "./pages/BusinessPage";
import { ConfirmEmailPage } from "./pages/ConfirmEmailPage";
import { ForgotPasswordPage } from "./pages/ForgotPasswordPage";
import { HistoryPage } from "./pages/HistoryPage";
import { HomePage } from "./pages/HomePage";
import { LoginPage } from "./pages/LoginPage";
import { MemberPage } from "./pages/MemberPage";
import { MyBookingsPage } from "./pages/MyBookingsPage";
import { PrivacyPage } from "./pages/PrivacyPage";
import { ProfilePage } from "./pages/ProfilePage";
import { PublicPage } from "./pages/PublicPage";
import { RegisterPage } from "./pages/RegisterPage";
import { ResetPasswordPage } from "./pages/ResetPasswordPage";
import { ServiceCatalog } from "./pages/ServiceCatalog";
import { TermsPage } from "./pages/TermsPage";
import { VendorBookingsPage } from "./pages/VendorBookingsPage";
import { VendorReviewsPage } from "./pages/VendorReviewsPage";
import "./styles.css";

function Layout() {
  const { user, logout } = useAuth();
  const { pathname, search, state } = useLocation();
  // Who comes from the page of a business returns there after logging in
  const back = pathname.startsWith("/b/") ? { from: pathname + search } : state;
  return (
    <>
      <header>
        <Link to="/" className="brand">Booking Marketplace</Link>
        {user ? (
          <nav>
            <NavLink to="/services">Services</NavLink>
            <NavLink to="/bookings">My bookings</NavLink>
            <NavLink to="/businesses">Businesses</NavLink>
            <NavLink to="/" end>Profile</NavLink>
            <button className="secondary" onClick={() => logout()}>Log out</button>
          </nav>
        ) : (
          <nav>
            <NavLink to="/login" state={back}>Log in</NavLink>
            <NavLink to="/register" state={back}>Sign up</NavLink>
          </nav>
        )}
      </header>
      <main><Outlet /></main>
      <footer><Link to="/terms">Terms of service</Link> · <Link to="/privacy">Privacy policy</Link></footer>
    </>
  );
}

/** Who opens a link, for example in an email, without being logged in gets there afterwards. */
function UsersOnly() {
  const { user } = useAuth();
  const { pathname, search } = useLocation();
  // Not after logging out: the next person may not be allowed to see the page.
  const [openedByGuest] = useState(!user);
  return user ? <Outlet /> : <Navigate to="/login" replace state={openedByGuest ? { from: pathname + search } : null} />;
}

/** After logging in, people return to the page that sent them here, such as that of a business. */
function GuestsOnly() {
  const { user } = useAuth();
  const from = (useLocation().state as { from?: string } | null)?.from;
  return user ? <Navigate to={from ?? "/"} replace /> : <Outlet />;
}

function StartPage() {
  return useAuth().user ? <ProfilePage /> : <HomePage />;
}

/** The list of the start page, for those who are logged in and see their profile there. */
function ServicesPage() {
  return <><h1>Services</h1><ServiceCatalog /></>;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route element={<Layout />}>
            <Route index element={<StartPage />} />
            <Route element={<UsersOnly />}>
              <Route path="bookings" element={<MyBookingsPage />} />
              <Route path="businesses" element={<BusinessesPage />} />
              <Route path="businesses/:vendorId" element={<BusinessPage />} />
              <Route path="businesses/:vendorId/bookings" element={<VendorBookingsPage />} />
              <Route path="businesses/:vendorId/reviews" element={<VendorReviewsPage />} />
              <Route path="businesses/:vendorId/history" element={<HistoryPage />} />
              <Route path="businesses/:vendorId/members/:memberId" element={<MemberPage />} />
            </Route>
            <Route element={<GuestsOnly />}>
              <Route path="login" element={<LoginPage />} />
              <Route path="register" element={<RegisterPage />} />
              <Route path="password/forgot" element={<ForgotPasswordPage />} />
            </Route>
            <Route path="services" element={<ServicesPage />} />
            <Route path="terms" element={<TermsPage />} />
            <Route path="privacy" element={<PrivacyPage />} />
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

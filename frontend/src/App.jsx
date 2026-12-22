import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, RequireRole, SignInPage } from "./Auth";
import { atsRoles, candidateRoles, crmRoles, useAuth } from "./session";
import AtsWorkspace from "./ats/AtsWorkspace";
import CrmRoutes from "./crm/CrmRoutes";
import { CrmProvider } from "./crm/CrmStore";
import CandidateWorkspace from "./candidate/CandidateWorkspace";
import { CandidateRegistration, PublicCareers, PublicJobPage } from "./candidate/Careers";
import "./platform.css";

function Home() {
  const { user, loading, home } = useAuth();
  return loading ? <p className="platform-loading" role="status">Opening HireFlow…</p>
    : <Navigate to={user ? home : "/login"} replace />;
}

export default function App() {
  return <BrowserRouter>
    <AuthProvider>
      <Routes>
        <Route path="/login" element={<SignInPage />} />
        <Route path="/register" element={<SignInPage key="register" mode="register" />} />
        <Route path="/forgot-password" element={<SignInPage mode="forgot" />} />
        <Route path="/reset-password" element={<SignInPage key="reset" mode="reset" />} />
        <Route path="/careers" element={<PublicCareers />} />
        <Route path="/careers/jobs/:jobId" element={<PublicJobPage />} />
        <Route path="/candidate/register" element={<CandidateRegistration />} />
        <Route path="/candidate/login" element={<SignInPage key="candidate-login" candidate />} />
        <Route path="/candidate/verify" element={<SignInPage key="candidate-verify" candidate mode="register" />} />
        <Route path="/candidate/forgot-password" element={<SignInPage key="candidate-forgot" candidate mode="forgot" />} />
        <Route path="/candidate/reset-password" element={<SignInPage key="candidate-reset" candidate mode="reset" />} />
        <Route path="/candidate/*" element={<RequireRole roles={candidateRoles} signIn="/candidate/login"><CandidateWorkspace /></RequireRole>} />
        <Route path="/crm/*" element={<RequireRole roles={crmRoles}><CrmProvider><CrmRoutes /></CrmProvider></RequireRole>} />
        <Route path="/ats/*" element={<RequireRole roles={atsRoles}><AtsWorkspace /></RequireRole>} />
        <Route path="*" element={<Home />} />
      </Routes>
    </AuthProvider>
  </BrowserRouter>;
}

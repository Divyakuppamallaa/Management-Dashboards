import { useEffect, useRef, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { api } from "./api";
import { useAction } from "./hooks";
import { AuthContext, atsRoles, candidateRoles, crmRoles, homeForRole, useAuth } from "./session";

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const sessionCheck = useRef(null);
  const sessionChannel = useRef(null);
  useEffect(() => {
    const refreshSession = () => {
      sessionCheck.current?.abort();
      const controller = new AbortController();
      sessionCheck.current = controller;
      api("/api/auth/me", { signal: controller.signal })
        .then(account => { if (!controller.signal.aborted) setUser(account); })
        .catch(error => {
          if (!controller.signal.aborted && error.status === 401) setUser(null);
        })
        .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    };
    const expire = () => {
      sessionCheck.current?.abort();
      setUser(null);
      setLoading(false);
    };
    const channel = typeof BroadcastChannel === "function" ? new BroadcastChannel("hireflow-session") : null;
    sessionChannel.current = channel;
    channel?.addEventListener("message", refreshSession);
    window.addEventListener("focus", refreshSession);
    window.addEventListener("hireflow-session-expired", expire);
    refreshSession();
    return () => {
      sessionCheck.current?.abort();
      channel?.close();
      sessionChannel.current = null;
      window.removeEventListener("focus", refreshSession);
      window.removeEventListener("hireflow-session-expired", expire);
    };
  }, []);
  const value = {
    user, loading, setUser,
    home: user ? homeForRole(user.role) : "/login",
    login: async body => {
      const account = await api("/api/auth/login", { method: "POST", body });
      sessionCheck.current?.abort();
      setUser(account);
      setLoading(false);
      sessionChannel.current?.postMessage("changed");
      return account;
    },
    logout: async () => {
      await api("/api/auth/logout", { method: "POST" });
      sessionCheck.current?.abort();
      setUser(null);
      setLoading(false);
      sessionChannel.current?.postMessage("changed");
    },
  };
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function RequireRole({ roles, children, signIn = "/login" }) {
  const { user, loading, home } = useAuth();
  const { pathname, search, hash } = useLocation();
  if (loading) return <p className="platform-loading" role="status">Opening HireFlow…</p>;
  if (!user) return <Navigate to={signIn} replace state={{ returnTo: pathname + search + hash }} />;
  return roles.includes(user.role) ? children : <Navigate to={home} replace />;
}

export function Feedback({ notice }) {
  return notice ? <p role={notice.error ? "alert" : "status"} className={`crm-feedback${notice.error ? " crm-feedback-error" : ""}`}>{notice.text}</p> : null;
}

function tokenFromFragment(fragment) {
  return new URLSearchParams(fragment).get("token")?.trim() || "";
}

export function SignInPage({ mode = "login", candidate = false }) {
  const auth = useAuth();
  const action = useAction();
  const location = useLocation();
  const navigate = useNavigate();
  const linkToken = tokenFromFragment(location.hash.slice(1));
  const requestedJob = (new URLSearchParams(location.search)).get("job");
  const job = /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(requestedJob ?? "") ? requestedJob : "";
  const jobQuery = job ? `?job=${job}` : "";
  const signIn = candidate ? `/candidate/login${jobQuery}` : "/login";
  const applicationPath = job ? `/candidate/apply/${job}` : null;
  const signedIn = mode === "login" && auth.user;
  if (signedIn) return <Navigate replace to={candidateRoles.includes(auth.user.role) && applicationPath ? applicationPath : auth.home} />;
  const reset = mode === "reset";
  const register = mode === "register";
  const forgot = mode === "forgot";
  const title = register ? (candidate ? "Set your candidate password" : "Register for HireFlow") : reset ? "Set your password"
    : forgot ? "Reset your password" : candidate ? "Candidate sign in" : "Sign in to HireFlow";
  const submitLabel = register ? "Register" : reset ? "Save password" : forgot ? "Email reset link" : "Sign in";

  async function submit(event) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    if (forgot) {
      return action.run(() => api("/api/auth/forgot-password", { method: "POST", body: { email: values.get("email") } }),
        "If the account is eligible, you’ll receive a password link by email.");
    }
    if (reset || register) {
      const saved = await action.run(async () => {
        const password = values.get("password");
        if (register && password !== values.get("confirmPassword")) throw new Error("Passwords do not match.");
        const invitation = (values.get("invitation") || "").trim();
        const fragment = invitation.indexOf("#");
        const token = linkToken || (fragment < 0 ? invitation : tokenFromFragment(invitation.slice(fragment + 1)));
        if (!token) throw new Error("Enter a valid invitation link or code.");
        await api(register ? "/api/auth/register" : "/api/auth/reset-password", { method: "POST", body: { token, password } });
      });
      const notice = register ? "Registration complete. Sign in to continue." : "Password saved. Sign in to continue.";
      if (saved) navigate(signIn, { replace: true, state: { notice } });
      return;
    }
    await action.run(async () => {
      const account = await auth.login({ email: values.get("email"), password: values.get("password") });
      const target = location.state?.returnTo;
      const allowed = target && (
        (/^\/ats(?:[/?]|$)/.test(target) && atsRoles.includes(account.role)) ||
        (/^\/crm(?:[/?]|$)/.test(target) && crmRoles.includes(account.role)) ||
        (/^\/candidate(?:[/?]|$)/.test(target) && candidateRoles.includes(account.role))
      );
      const next = candidateRoles.includes(account.role) && applicationPath ? applicationPath : homeForRole(account.role);
      navigate(allowed ? target : next, { replace: true });
    });
  }

  return <div className="crm auth-screen">
    <main className="auth-card crm-panel">
      <div className="auth-brand"><span className="crm-brand-mark">H</span> HireFlow</div>
      <h1>{title}</h1>
      {register && !linkToken && !candidate && <p>Enter the invitation your HireFlow administrator sent you.</p>}
      <Feedback notice={action.notice || (location.state?.notice ? { text: location.state.notice } : null)} />
      {candidate && register && !linkToken ? <p role="alert">Open the verification link from your email, or <Link to={`/candidate/register${jobQuery}`}>resend the link</Link>.</p> : reset && !linkToken ? <p role="alert">Open the password link from your email, or <Link to={candidate ? "/candidate/forgot-password" : "/forgot-password"}>request a new link</Link>.</p> :
        <form onSubmit={submit} className="auth-form">
          {register && !linkToken && <label>Invitation link or code<input name="invitation" autoComplete="off" required /></label>}
          {!reset && !register && <label>Email<input name="email" type="email" autoComplete="username" required /></label>}
          {!forgot && <label>Password<input name="password" type="password" autoComplete={reset || register ? "new-password" : "current-password"} minLength={reset || register ? 12 : 1} maxLength={256} required /></label>}
          {register && <label>Confirm password<input name="confirmPassword" type="password" autoComplete="new-password" minLength={12} maxLength={256} required /></label>}
          <button disabled={action.busy}>{action.busy ? "One moment…" : submitLabel}</button>
        </form>}
      {mode === "login" ? <div className="auth-links">
        <Link to={candidate ? "/candidate/forgot-password" : "/forgot-password"}>Forgot password?</Link>
        <Link to={candidate ? `/candidate/register${jobQuery}` : "/register"}>Register</Link><Link to="/careers">Browse careers</Link>
      </div> : <Link to={signIn}>Back to sign in</Link>}
    </main>
  </div>;
}

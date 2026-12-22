import { useState } from "react";
import { api } from "./api";
import { Feedback } from "./Auth";
import Button from "./candidate/CandidateButton";
import { useAction } from "./hooks";
import { useAuth } from "./session";

export default function PasswordSettings({ allowLogoutAll = false, cancelVariant }) {
  const { logout } = useAuth();
  const action = useAction({ successDuration: 6000 });
  const [visible, setVisible] = useState(false);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const mismatch = Boolean(confirm && password !== confirm);
  const lengthRating = password.length >= 20 ? 3 : password.length >= 16 ? 2 : password.length >= 12 ? 1 : 0;
  const type = visible ? "text" : "password";
  return <section className="crm-panel candidate-section">
    <h2>Password and security</h2>
    <Feedback notice={action.notice} />
    <form className="crm-form candidate-section" onSubmit={event => {
      event.preventDefault();
      const form = event.currentTarget;
      const values = new FormData(form);
      action.run(async () => {
        await api("/api/auth/password", { method: "PUT", body: Object.fromEntries(values) });
        form.reset();
        setPassword("");
        setConfirm("");
        setVisible(false);
      }, "Password updated. Other sessions have been signed out.");
    }}>
      <label>Current password<input name="currentPassword" type={type} autoComplete="current-password" required maxLength={256} /></label>
      <label>New password<input name="newPassword" type={type} autoComplete="new-password" required minLength={12}
        maxLength={256} value={password} onChange={event => setPassword(event.target.value)} aria-describedby="candidate-password-guidance" /></label>
      <label>Confirm new password<input name="confirmPassword" type={type} autoComplete="new-password" required minLength={12}
        maxLength={256} value={confirm} onChange={event => setConfirm(event.target.value)} aria-invalid={mismatch} /></label>
      <small className="crm-wide" id="candidate-password-guidance">{mismatch ? "Passwords do not match."
        : password.length >= 12 ? "Minimum length met. A longer, unique passphrase is stronger." : "Use at least 12 characters."}</small>
      {password && <label className="crm-wide">Password strength by length
        <meter min={0} max={3} value={lengthRating} />{["Below minimum", "Minimum length", "Long passphrase", "Very long passphrase"][lengthRating]}
      </label>}
      <div className="crm-actions crm-wide"><Button busy={action.busy} disabled={mismatch}>Update password</Button>
        <Button type="button" onClick={() => setVisible(!visible)}>{visible ? "Hide passwords" : "Show passwords"}</Button>
        {cancelVariant && <Button type="reset" variant={cancelVariant} disabled={action.busy} onClick={() => {
          setPassword(""); setConfirm(""); setVisible(false); action.clear();
        }}>Cancel</Button>}
        {allowLogoutAll && <Button type="button" variant="danger" disabled={action.busy} onClick={() => {
          if (window.confirm("Sign out on all devices, including this one?")) {
            action.run(async () => { await api("/api/auth/logout-all", { method: "POST" }); await logout(); });
          }
        }}>Log out all devices</Button>}
        <Button variant="text" to="/candidate/forgot-password">Reset by email</Button></div>
    </form>
  </section>;
}

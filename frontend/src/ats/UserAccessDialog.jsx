import { useEffect, useId, useRef, useState } from "react";
import { X } from "lucide-react";
import { Feedback } from "../Auth";
import { roleNames } from "../session";

export default function UserAccessDialog({ person, roles, action, onSave, onDelete, onClose }) {
  const dialog = useRef(null);
  const closeButton = useRef(null);
  const confirmationCancel = useRef(null);
  const titleId = useId();
  const [role, setRole] = useState(person.role);
  const [active, setActive] = useState(person.active);
  const [confirming, setConfirming] = useState(false);
  const canEdit = person.role !== "SUPER_ADMIN";

  useEffect(() => {
    const current = dialog.current;
    current.showModal();
    return () => current.close();
  }, []);

  useEffect(() => {
    (confirming ? confirmationCancel : closeButton).current.focus();
  }, [confirming]);

  function cancelDelete() {
    setConfirming(false);
    if (action.notice?.error) action.clear();
  }

  function closeOnEscape(event) {
    event.preventDefault();
    if (action.busy) return;
    if (confirming) cancelDelete();
    else onClose();
  }

  function showConfirmation() {
    if (action.notice?.error) action.clear();
    setConfirming(true);
  }

  return <dialog ref={dialog} className="crm-panel ats-access-dialog" aria-labelledby={titleId} onCancel={closeOnEscape}>
    <header className="ats-access-heading">
      <h2 id={titleId}>{confirming ? "Delete user" : "Edit access"}</h2>
      <button ref={closeButton} type="button" className="crm-secondary" aria-label="Close" onClick={onClose} disabled={action.busy}>
        <X size={17} />
      </button>
    </header>
    <Feedback notice={action.notice?.error ? action.notice : null} />
    {confirming ? <>
      <p>Delete <strong>{person.name}</strong>? Their HireFlow access will end and their recruitment history will be kept.</p>
      <div className="crm-actions ats-access-actions">
        <button type="button" className="crm-danger" onClick={onDelete} disabled={action.busy}>Delete</button>
        <button ref={confirmationCancel} type="button" className="crm-secondary" disabled={action.busy} onClick={cancelDelete}>Cancel</button>
      </div>
    </> : <>
      <p className="ats-access-person"><strong>{person.name}</strong><span>{person.email}</span></p>
      <form className="crm-form" onSubmit={event => {
        event.preventDefault();
        if (canEdit) onSave({ role, active });
      }}>
        {canEdit ? <>
          <label>Role<select value={role} onChange={event => setRole(event.target.value)} disabled={action.busy}>
            {roles.map(([value, label]) => <option value={value} key={value}>{label}</option>)}
          </select></label>
          <fieldset className="ats-access-status" disabled={action.busy}>
            <legend>Account status</legend>
            <label><input type="radio" name="active" value="true" checked={active} onChange={() => setActive(true)} /> Active</label>
            <label><input type="radio" name="active" value="false" checked={!active} onChange={() => setActive(false)} /> Inactive</label>
          </fieldset>
        </> : <p>{roleNames[role]} · {active ? "Active" : "Inactive"}</p>}
        <div className="crm-actions ats-access-actions">
          {canEdit && <button disabled={action.busy}>Save Access</button>}
          <button type="button" className="crm-secondary" onClick={onClose} disabled={action.busy}>Cancel</button>
          <button type="button" className="crm-danger" onClick={showConfirmation} disabled={action.busy}>Delete User</button>
        </div>
      </form>
    </>}
  </dialog>;
}

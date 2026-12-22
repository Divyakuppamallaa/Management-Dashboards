import { useMemo, useState } from "react";
import { CalendarClock, Check, Clock3, RefreshCw } from "lucide-react";
import { Feedback } from "../../Auth";
import { useAction } from "../../hooks";
import { useCrm } from "../crmContext";

const emptyActivities = [];

function localDateValue(date = new Date()) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function displayDate(value) {
  if (!value) return "No due date";
  const date = new Date(`${value}T00:00:00`);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString();
}

export default function FollowUpQueue() {
  const crm = useCrm();
  const action = useAction();
  const today = localDateValue();
  const [view, setView] = useState("due");
  const [owner, setOwner] = useState("all");
  const [reschedulingId, setReschedulingId] = useState(null);
  const [newDueDate, setNewDueDate] = useState(today);
  const activities = crm.records.activities ?? emptyActivities;

  const openActivities = useMemo(
    () => activities.filter(activity => activity.status !== "Done" && activity.dueDate),
    [activities],
  );
  const dueActivities = useMemo(
    () => openActivities.filter(activity => activity.dueDate === today),
    [openActivities, today],
  );
  const overdueActivities = useMemo(
    () => openActivities.filter(activity => activity.dueDate < today),
    [openActivities, today],
  );
  const owners = useMemo(
    () => [...new Set(activities.map(activity => activity.owner?.trim()).filter(Boolean))]
      .sort((first, second) => first.localeCompare(second)),
    [activities],
  );
  const selectedActivities = (view === "due" ? dueActivities : overdueActivities)
    .filter(activity => owner === "all"
      || (owner === "unassigned" ? !activity.owner?.trim() : activity.owner?.trim() === owner))
    .sort((first, second) => (first.dueTime || "").localeCompare(second.dueTime || "")
      || first.name.localeCompare(second.name));
  const visibleDueCount = dueActivities.filter(activity => owner === "all"
    || (owner === "unassigned" ? !activity.owner?.trim() : activity.owner?.trim() === owner)).length;
  const visibleOverdueCount = overdueActivities.filter(activity => owner === "all"
    || (owner === "unassigned" ? !activity.owner?.trim() : activity.owner?.trim() === owner)).length;
  const busy = action.busy || crm.refreshing;

  async function completeActivity(activity) {
    await action.run(
      () => crm.save("activities", activity.id, { status: "Done" }),
      `“${activity.name}” marked as complete.`,
    );
  }

  function openReschedule(activity) {
    setReschedulingId(activity.id);
    setNewDueDate(activity.dueDate || today);
    action.clear();
  }

  async function rescheduleActivity(event, activity) {
    event.preventDefault();
    if (!newDueDate) {
      action.run(() => { throw new Error("Choose a new due date."); });
      return;
    }
    if (newDueDate < today) {
      action.run(() => { throw new Error("Choose today or a future date to reschedule this activity."); });
      return;
    }
    const saved = await action.run(
      () => crm.save("activities", activity.id, { dueDate: newDueDate }),
      `“${activity.name}” rescheduled to ${displayDate(newDueDate)}.`,
    );
    if (saved) setReschedulingId(null);
  }

  return <>
    <header className="crm-heading">
      <div>
        <h1>CRM Follow-up Queue</h1>
        <p>Review due and overdue activities, then complete or reschedule follow-ups.</p>
      </div>
      <button className="crm-secondary" type="button" onClick={crm.refresh} disabled={busy}>
        <RefreshCw size={16} /> {crm.refreshing ? "Refreshing…" : "Refresh queue"}
      </button>
    </header>

    <Feedback notice={action.notice} />

    <section className="crm-followup-stats" aria-label="Follow-up activity totals">
      <button type="button" className={`crm-followup-stat${view === "due" ? " is-selected" : ""}`}
        aria-pressed={view === "due"} onClick={() => setView("due")}>
        <span className="crm-followup-stat-icon"><Clock3 size={18} /></span>
        <span><strong>{visibleDueCount}</strong><small>Due today</small></span>
      </button>
      <button type="button" className={`crm-followup-stat crm-followup-stat-overdue${view === "overdue" ? " is-selected" : ""}`}
        aria-pressed={view === "overdue"} onClick={() => setView("overdue")}>
        <span className="crm-followup-stat-icon"><CalendarClock size={18} /></span>
        <span><strong>{visibleOverdueCount}</strong><small>Overdue</small></span>
      </button>
    </section>

    <section className="crm-panel crm-followup-panel">
      <div className="crm-panel-head">
        <div>
          <h2>{view === "due" ? "Activities due today" : "Overdue activities"}</h2>
          <p>{view === "due" ? "Open activities scheduled for today." : "Open activities with a due date before today."}</p>
        </div>
        <label className="crm-followup-owner-filter">
          <span>Filter by owner</span>
          <select aria-label="Filter follow-up activities by owner" value={owner} onChange={event => setOwner(event.target.value)}>
            <option value="all">All owners</option>
            <option value="unassigned">Unassigned</option>
            {owners.map(name => <option key={name} value={name}>{name}</option>)}
          </select>
        </label>
      </div>

      {crm.refreshing && <p className="crm-followup-refreshing" role="status">Refreshing follow-up activities…</p>}

      {selectedActivities.length ? <div className="crm-followup-list">
        {selectedActivities.map(activity => <article className="crm-followup-card" key={activity.id}>
          <div className="crm-followup-card-main">
            <div className="crm-followup-card-title">
              <h3>{activity.name}</h3>
              <span className={`crm-status ${view === "overdue" ? "crm-tone-red" : "crm-tone-blue"}`}>
                {view === "overdue" ? "Overdue" : "Due today"}
              </span>
            </div>
            <p className="crm-followup-meta">
              {[activity.kind, activity.owner ? `Owner: ${activity.owner}` : "Unassigned", activity.priority ? `${activity.priority} priority` : null]
                .filter(Boolean).join(" · ")}
            </p>
            <p className="crm-followup-date">Due: {displayDate(activity.dueDate)}{activity.dueTime ? ` · ${activity.dueTime}` : ""}</p>
          </div>
          <div className="crm-followup-actions">
            <button type="button" disabled={busy} onClick={() => completeActivity(activity)}>
              <Check size={15} /> Complete
            </button>
            <button type="button" className="crm-secondary" disabled={busy}
              onClick={() => openReschedule(activity)}>Reschedule</button>
          </div>
          {reschedulingId === activity.id && <form className="crm-followup-reschedule" onSubmit={event => rescheduleActivity(event, activity)}>
            <label>
              New due date
              <input type="date" aria-label={`New due date for ${activity.name}`} min={today}
                value={newDueDate} onChange={event => setNewDueDate(event.target.value)} required />
            </label>
            <div className="crm-actions">
              <button type="submit" disabled={busy}>Save date</button>
              <button type="button" className="crm-secondary" disabled={busy}
                onClick={() => setReschedulingId(null)}>Cancel</button>
            </div>
          </form>}
        </article>)}
      </div> : <div className="crm-followup-empty" role="status">
        <CalendarClock size={28} />
        <strong>{view === "due" ? "No activities due today" : "No overdue activities"}</strong>
        <span>{owner === "all" ? "There are no open activities in this queue." : "Try selecting another owner to see more activities."}</span>
      </div>}
    </section>
  </>;
}

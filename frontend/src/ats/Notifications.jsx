import { EmptyState } from "../components/shared/EmptyState";
import { Pagination } from "../components/shared/Pagination";
import { useContext, useState } from "react";
import { Link } from "react-router-dom";
import { Bell, BriefcaseBusiness, CalendarDays, ClipboardList, Info, UserPlus } from "lucide-react";
import { api } from "../api";
import { Feedback } from "../Auth";
import { useAction, useData } from "../hooks";
import { useAuth } from "../session";
import { LoadStatus } from "./HrControls";
import { formatAtsDate, NotificationRefresh } from "./hrState";

const categories = {
  "/ats/applications": ["Application update", "Application", ClipboardList, "application"],
  "/ats/interviews": ["Interview update", "Interview", CalendarDays, "interview"],
  "/ats/assignments": ["Interview assignment", "Interview assignments", CalendarDays, "interview"],
  "/ats/referrals": ["Referral update", "Referral", UserPlus, "referral"],
  "/ats/jobs": ["Job update", "Job", BriefcaseBusiness, "job"],
};

function NoticeCard({ item, user, busy, mark }) {
  const [pathname, search] = item.path.split("?");
  const [title, target, Icon, category] = categories[pathname] ?? ["System notification", null, Info, "system"];
  const allowed = user.role !== "INTERVIEWER" || ["/ats/assignments", "/ats/interviews"].includes(pathname);
  const label = pathname === "/ats/assignments" ? target : search ? target?.toLowerCase() : pathname.split("/").at(-1);
  return <article className={`crm-panel hr-notice ${item.read ? "" : "hr-unread"}`}>
    <span className={`hr-notice-icon hr-tone-${category}`}><Icon size={21} aria-hidden="true" /></span>
    <div className="hr-notice-copy">
      <h2>{title}</h2><p>{item.message}</p>
      <time dateTime={item.createdAt}>{formatAtsDate(item.createdAt, user)}</time>
    </div>
    <div className="hr-notice-actions">
      <span className="hr-notice-state">{item.read ? "Read" : "Unread"}</span>
      {allowed && target && <Link to={item.path}>View {label}</Link>}
      {!item.read && <button className="crm-secondary" disabled={busy} onClick={() => mark(item)}>Mark as read</button>}
    </div>
  </article>;
}

export default function Notifications() {
  const [unread, setUnread] = useState(false);
  const [page, setPage] = useState(1);
  const { user } = useAuth();
  const refreshCount = useContext(NotificationRefresh);
  const source = useData(`/api/ats/notifications?unread=${unread}&page=${page}`);
  const action = useAction();
  const last = Math.max(1, Math.ceil((source.data?.total ?? 0) / 25));

  function mark(item) {
    action.run(async () => {
      await api(`/api/ats/notifications/${item ? `${item.id}/read` : "read-all"}`, { method: "POST" });
      if (unread && (!item || source.data?.items.length === 1)) setPage(1);
      source.reload();
      refreshCount?.();
    }, item ? "Notification marked as read." : "All notifications marked as read.");
  }

  return <div className="hr-module">
    <header className="crm-heading"><div><h1>Notifications</h1><p>Keep up with activity in your recruitment workspace.</p></div>
      <button className="crm-secondary" disabled={action.busy || source.loading || !source.data?.unread}
        onClick={() => mark(null)}>Mark all as read</button>
    </header>
    <div className="hr-filter-buttons" role="group" aria-label="Filter notifications">
      {[[false, "All"], [true, "Unread"]].map(([value, label]) => <button type="button" key={label} aria-pressed={unread === value}
        disabled={action.busy} onClick={() => { setUnread(value); setPage(1); }}>{label}</button>)}
    </div>
    <Feedback notice={action.notice} /><LoadStatus source={source} label="notifications" />
    {source.data && <div className="hr-notice-list">
      {!source.data.items.length && <EmptyState title="You're all caught up!" description="There are no new notifications at the moment." icon={Bell} />}
      {source.data.items.map(item => <NoticeCard key={item.id} {...{ item, user, mark }} busy={action.busy || source.loading} />)}
    </div>}
    <Pagination
      page={page}
      totalPages={last}
      onPageChange={setPage}
      disabled={action.busy || source.loading}
      label="Notification pages"
    />
  </div>;
}

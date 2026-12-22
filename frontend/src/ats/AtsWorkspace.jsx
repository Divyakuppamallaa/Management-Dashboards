import { LoadingState } from "../components/shared/LoadingState";
import { EmptyState } from "../components/shared/EmptyState";
import { lazy, Suspense, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  BarChart3, Bell, BriefcaseBusiness, CalendarDays, ClipboardList, Columns3,
  LayoutDashboard, Settings2, ShieldCheck, UserPlus, Users, UsersRound,
} from "lucide-react";
import { api } from "../api";
import { Feedback } from "../Auth";
import { admins, roleNames, useAuth } from "../session";
import { formValues, useAction, useData } from "../hooks";
import WorkspaceShell from "../WorkspaceShell";
import CinVerificationDashboard from "../crm/dashboards/CinVerificationDashboard";
import { ApplicationsPage, CandidatesPage, InterviewsPage, JobsPage, PipelinePage, ReferralsPage } from "./AtsRecords";
import InterviewerInterviews, { MyInterviews } from "./InterviewerInterviews";
import { InterviewAssignments } from "./Screening";
import UserAccessDialog from "./UserAccessDialog";
import HrSettings from "./HrSettings";
import Notifications from "./Notifications";
import { NotificationRefresh } from "./hrState";
import { LoadStatus } from "./HrControls";
import "./hrModules.css";
import { JobPreview } from "../candidate/Careers";

const HrReports = lazy(() => import("./HrReports"));
const ManagementDashboard = lazy(() => import("./ManagementDashboard"));

function HrReportsPage() {
  return <Suspense fallback={<LoadingState message="Loading recruitment reports…" compact />}><HrReports /></Suspense>;
}

function RecruitmentReport({ dashboard = false }) {
  const { user } = useAuth();
  const source = useData("/api/ats/reports");
  const stats = source.data;
  const stageMax = Math.max(1, ...(stats?.stages.map(row => row.count) || []));
  return <>
    <header className="crm-heading"><div><h1>{dashboard ? "Recruitment Dashboard" : "Recruitment Reports"}</h1>
      <p>{dashboard ? "Track openings, candidates and upcoming interviews." : "Review application stages and hiring outcomes for jobs you can access."}</p></div>
      {dashboard && <Link className="crm-button" to="/ats/jobs">View jobs</Link>}
    </header>
    <LoadStatus source={source} label="recruitment results" />
    {stats && <>
      <div className="crm-metrics ats-metrics">{[["Active jobs", "activeJobs", BriefcaseBusiness], ["Openings on active jobs", "openings", Columns3],
        ["Applications", "applications", ClipboardList], ["Confirmed hires", "hired", Users], ["Upcoming interviews", "scheduled", CalendarDays]].map(([label, key, Icon]) =>
        <article className="crm-panel crm-metric" key={key}><span className="crm-icon crm-tone-violet"><Icon size={19} /></span><span>{label}</span><strong>{stats[key]}</strong></article>)}</div>
      <section className="crm-panel">
        <div className="crm-panel-head"><div><h2>Applications by stage</h2><p>{stats.applications ? `${stats.applications} applications across your jobs` : "Applications appear here after candidates are added to jobs."}</p></div>
          <Link to="/ats/pipeline">Open pipeline</Link></div>
        <div className="crm-chart">{stats.stages.map(row => <div key={row.name}><span>{row.name}</span>
          <div className="crm-track" aria-hidden="true"><i style={{ width: `${100 * row.count / stageMax}%` }} /></div><b>{row.count}</b></div>)}</div>
      </section>
      {dashboard && <div className="ats-quick-links">
        <Link className="crm-panel" to="/ats/candidates"><Users size={18} /> Candidate directory</Link>
        <Link className="crm-panel" to="/ats/interviews"><CalendarDays size={18} /> Interview schedule</Link>
        <Link className="crm-panel" to="/ats/notifications"><Bell size={18} /> Notifications</Link>
        {admins.includes(user.role) && <Link className="crm-panel" to="/ats/cin-verification"><ShieldCheck size={18} /> CIN Verification</Link>}
      </div>}
    </>}
  </>;
}

function Dashboard() {
  return <Suspense fallback={<LoadingState message="Loading dashboard…" compact />}><ManagementDashboard /></Suspense>;
}
function Reports() { return <RecruitmentReport />; }

function UsersPage() {
  const { user } = useAuth();
  const source = useData("/api/users");
  const action = useAction({ successDuration: 6000 });
  const [inviting, setInviting] = useState(false);
  const [edited, setEdited] = useState(null);
  const [search, setSearch] = useState("");
  const isSuperAdmin = user.role === "SUPER_ADMIN";
  const roles = Object.entries(roleNames).filter(([role]) => !["SUPER_ADMIN", "CANDIDATE"].includes(role) && (role !== "ADMIN" || isSuperAdmin));
  const people = source.data?.filter(row => `${row.name} ${row.email} ${roleNames[row.role]}`.toLowerCase().includes(search.toLowerCase().trim())) ?? [];

  function clearError() {
    if (action.notice?.error) action.clear();
  }

  async function invite(event) {
    event.preventDefault();
    const body = formValues(event.currentTarget);
    const saved = await action.run(async () => {
      await api("/api/users", { method: "POST", body });
      source.reload();
    }, "Account created. An invitation email was requested.");
    if (saved) setInviting(false);
  }

  async function manageAccess(method, success, body) {
    const saved = await action.run(async () => {
      await api(`/api/users/${edited.id}`, { method, body });
      source.reload();
    }, success);
    if (saved) setEdited(null);
  }

  return <>
    <header className="crm-heading"><div><h1>User Management</h1><p>Invite users and manage their workspace access.</p></div>
      <button disabled={action.busy} onClick={() => { setInviting(true); clearError(); }}><UserPlus size={16} /> Invite user</button>
    </header>
    <Feedback notice={edited && action.notice?.error ? null : action.notice} />
    {inviting && <section className="crm-panel crm-editor">
      <h2>Invite user</h2>
      <form className="crm-form" onSubmit={invite}>
        <label>Name<input name="name" maxLength={200} required /></label>
        <label>Email<input type="email" name="email" maxLength={254} required /></label>
        <label>Role<select name="role" defaultValue="RECRUITER">{roles.map(([role, label]) =>
          <option value={role} key={role}>{label}</option>)}</select></label>
        <div className="crm-actions"><button disabled={action.busy}>Send invitation</button>
          <button type="button" className="crm-secondary" disabled={action.busy} onClick={() => setInviting(false)}>Cancel</button></div>
      </form>
    </section>}
    {edited && <UserAccessDialog person={edited} roles={edited.role === "CANDIDATE" ? [[edited.role, roleNames[edited.role]]] : roles} action={action}
      onSave={body => manageAccess("PUT", "Access updated.", body)}
      onDelete={() => manageAccess("DELETE", "User deleted.")}
      onClose={() => { setEdited(null); clearError(); }} />}
    <div className="crm-toolbar"><label className="crm-search"><input type="search" aria-label="Search users" placeholder="Search users…" value={search} onChange={event => setSearch(event.target.value)} /></label></div>
    <LoadStatus source={source} label="users" />
    {source.data && <div className="crm-table-wrap"><table>
      <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th>Actions</th></tr></thead>
      <tbody>{people.map(row => <tr key={row.id}><td>{row.name}</td><td>{row.email}</td><td>{roleNames[row.role]}</td>
        <td>{row.active ? "Active" : "Inactive"}</td><td>
          {row.id !== user.id && (isSuperAdmin || !admins.includes(row.role)) &&
            <button className="crm-secondary" disabled={action.busy} onClick={() => {
              setInviting(false);
              setEdited(row);
              clearError();
            }}>Edit access</button>}
        </td></tr>)}
        {!people.length && <tr><td colSpan={5}><EmptyState title="No matching users" compact /></td></tr>}
      </tbody>
    </table></div>}
  </>;
}

function Preferences() {
  const { user, setUser } = useAuth();
  const action = useAction();
  return <>
    <header className="crm-heading"><div><h1>ATS Settings</h1><p>Set your display time zone and notification preferences.</p></div></header>
    <Feedback notice={action.notice} />
    <section className="crm-panel crm-editor">
      <h2>Your preferences</h2>
      <form className="crm-form" onSubmit={event => {
        event.preventDefault();
        const form = event.currentTarget;
        const body = { timezone: formValues(form).timezone, notify: new FormData(form).has("notify") };
        action.run(async () => setUser(await api("/api/auth/preferences", { method: "PUT", body })), "Preferences saved.");
      }}>
        <label>Time zone<input name="timezone" required maxLength={64} defaultValue={user.timezone} placeholder="Asia/Kolkata" /></label>
        <label className="ats-check"><input type="checkbox" name="notify" defaultChecked={user.notify} /> Receive in-app recruitment notifications</label>
        <div className="crm-actions"><button disabled={action.busy}>Save preferences</button>
          <button type="reset" className="crm-secondary" disabled={action.busy}>Reset</button></div>
      </form>
    </section>
  </>;
}

export default function AtsWorkspace() {
  const { user } = useAuth();
  const hr = user.role === "HR_MANAGER";
  const notices = useData(hr ? "/api/ats/notifications?unread=true&limit=1" : null);
  const reloadNotices = notices.reload;
  useEffect(() => {
    if (!hr) return undefined;
    const interval = setInterval(reloadNotices, 60000);
    window.addEventListener("focus", reloadNotices);
    return () => {
      clearInterval(interval);
      window.removeEventListener("focus", reloadNotices);
    };
  }, [hr, reloadNotices]);
  const groups = [
    ["Workspace", [["", "Dashboard", Dashboard, LayoutDashboard]]],
    ["Recruitment", [
      ["candidates", "Candidates", CandidatesPage, Users],
      ["jobs", "Jobs", JobsPage, BriefcaseBusiness],
      ["applications", "Applications", ApplicationsPage, ClipboardList],
      ["pipeline", "Pipeline", PipelinePage, Columns3],
      ["interviews", "Interviews", InterviewsPage, CalendarDays],
      ...(user.role === "HIRING_MANAGER" ? [["assignments", "Interview assignments", InterviewAssignments, ClipboardList]] : []),
      ["referrals", "Referrals", ReferralsPage, UserPlus],
    ]],
    ["Administration", [
      ["notifications", "Notifications", Notifications, Bell], ["reports", "Reports", hr ? HrReportsPage : Reports, BarChart3],
      ...(admins.includes(user.role) ? [["users", "User Management", UsersPage, UsersRound], ["cin-verification", "CIN Verification", CinVerificationDashboard, ShieldCheck]] : []),
      ["settings", "Settings", hr ? HrSettings : Preferences, Settings2],
    ]],
  ];
  if (user.role === "INTERVIEWER") {
    const interviewerGroups = [
      ["Workspace", [
        ["", "My Interviews", MyInterviews, CalendarDays],
        ["interviews", "Interviews", InterviewerInterviews, CalendarDays],
        ["assignments", "Interview assignments", InterviewAssignments, ClipboardList],
      ]],
      ["Personal", [
        ["notifications", "Notifications", Notifications, Bell],
        ["settings", "Settings", HrSettings, Settings2],
      ]],
    ];
    return <WorkspaceShell kind="ATS" groups={interviewerGroups} />;
  }

  return <NotificationRefresh.Provider value={hr ? reloadNotices : null}>
    <WorkspaceShell kind="ATS" groups={groups} badges={{ notifications: notices.data?.unread }}
      extraRoutes={[["jobs/preview/:jobId", "Public job preview", JobPreview]]} />
  </NotificationRefresh.Provider>;
}

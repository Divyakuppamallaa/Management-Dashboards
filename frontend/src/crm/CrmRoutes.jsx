import { Activity, BarChart3, BriefcaseBusiness, Building2, CalendarClock, Contact, Layers3, LayoutDashboard, Settings, ShieldCheck, Target } from "lucide-react";
import WorkspaceShell from "../WorkspaceShell";
import { admins, useAuth } from "../session";
import CinVerificationDashboard from "./dashboards/CinVerificationDashboard";
import OverviewDashboard from "./dashboards/OverviewDashboard";
import CompaniesDashboard from "./dashboards/CompaniesDashboard";
import ContactsDashboard from "./dashboards/ContactsDashboard";
import LeadsDashboard from "./dashboards/LeadsDashboard";
import DealsDashboard from "./dashboards/DealsDashboard";
import FollowUpQueue from "./dashboards/FollowUpQueue";
import ActivitiesDashboard from "./dashboards/ActivitiesDashboard";
import ReportsDashboard from "./dashboards/ReportsDashboard";
import RequirementsDashboard from "./dashboards/RequirementsDashboard";
import SettingsDashboard from "./dashboards/SettingsDashboard";
import AtsLinkedJobs from "./dashboards/AtsLinkedJobs";

const groups = [
  ["Workspace", [["", "Overview", OverviewDashboard, LayoutDashboard]]],
  ["Relationships", [
    ["leads", "Leads", LeadsDashboard, Target],
    ["companies", "Companies", CompaniesDashboard, Building2],
    ["contacts", "Contacts", ContactsDashboard, Contact],
    ["deals", "Deals & Pipeline", DealsDashboard, Layers3],
    ["activities", "Activities & Tasks", ActivitiesDashboard, Activity],
    ["follow-ups", "Follow-up Queue", FollowUpQueue, CalendarClock],
  ]],
  ["Recruitment", [["requirements", "Hiring Requirements", RequirementsDashboard, BriefcaseBusiness], ["jobs", "Linked Jobs", AtsLinkedJobs, BriefcaseBusiness]]],
  ["Administration", [["reports", "Reports", ReportsDashboard, BarChart3], ["settings", "Settings", SettingsDashboard, Settings]]],
];

export default function CrmRoutes() {
  const { user } = useAuth();
  const visibleGroups = groups.map(([label, entries]) => [
    label, label === "Administration" && admins.includes(user.role)
      ? [["cin-verification", "CIN Verification", CinVerificationDashboard, ShieldCheck], ...entries] : entries,
  ]);
  return <div className="crm-release"><WorkspaceShell kind="CRM" groups={visibleGroups} /></div>;
}

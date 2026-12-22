import { useState } from "react";
import { matchPath, Navigate, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { ArrowLeftRight, LogOut, Menu } from "lucide-react";
import { Feedback } from "./Auth";
import { atsRoles, crmRoles, roleNames, useAuth } from "./session";
import { useAction } from "./hooks";
import "./crm/crm.css";

export default function WorkspaceShell({ kind, groups, extraRoutes = [], headerAction, badges = {} }) {
  const { user, logout } = useAuth();
  const action = useAction();
  const { pathname } = useLocation();
  const [menu, setMenu] = useState(null);
  const base = { ATS: "/ats", CRM: "/crm", Candidate: "/candidate" }[kind];
  const switchTo = kind === "ATS" && crmRoles.includes(user.role) ? "/crm"
    : kind === "CRM" && atsRoles.includes(user.role) ? "/ats" : null;
  const pages = [...groups.flatMap(([, entries]) => entries), ...extraRoutes];
  const url = path => path ? `${base}/${path}` : base;
  const title = pages.find(([path]) => matchPath(url(path), pathname))?.[1] ?? pages[0][1];
  return <section className={`crm crm-workspace ${kind === "Candidate" ? "candidate-workspace" : ""} ${menu === null ? "" : menu ? "crm-nav-open" : "crm-nav-closed"}`}>
    <aside className="crm-sidebar" id="workspace-navigation">
      <NavLink className="crm-brand" to={base}><span className="crm-brand-mark">H</span><span>HireFlow<small>{{ ATS: "Applicant tracking", CRM: "Recruitment CRM", Candidate: "Candidate portal" }[kind]}</small></span></NavLink>
      <nav aria-label={`${kind} navigation`}>
        {groups.map(([group, entries]) => <div className="crm-nav-group" key={group}>
          <p>{group}</p>
          {entries.map(([path, label, , Icon]) => <NavLink key={path} to={url(path)} end onClick={() => {
            if (matchMedia("(max-width: 760px)").matches) setMenu(false);
          }}><Icon size={17} />{label}{badges[path] > 0 &&
            <span className="hr-sidebar-badge" aria-label={`${badges[path]} unread notifications`}>
              {badges[path] > 99 ? "99+" : badges[path]}
            </span>}</NavLink>)}
        </div>)}
        {switchTo && <div className="crm-nav-group">
          <NavLink to={switchTo}><ArrowLeftRight size={17} />Switch to {switchTo === "/ats" ? "ATS" : "CRM"}</NavLink>
        </div>}
      </nav>
    </aside>
    <div className="crm-main">
      <header className="crm-topbar">
        <button className="crm-secondary crm-menu" aria-label="Toggle workspace navigation" aria-controls="workspace-navigation"
          aria-expanded={menu ?? !matchMedia("(max-width: 760px)").matches}
          onClick={() => setMenu(value => !(value ?? !matchMedia("(max-width: 760px)").matches))}><Menu size={19} /></button>
        <nav className="crm-breadcrumb" aria-label="Breadcrumb">
          {kind}{" "}<b aria-hidden="true">/</b>{" "}
          {kind !== "Candidate" && <><span className="crm-breadcrumb-role">{roleNames[user.role]}</span>{" "}<b aria-hidden="true">/</b>{" "}</>}
          <span aria-current="page">{title}</span>
        </nav>
        {headerAction}
        <span className="crm-profile"><i>{user.name.slice(0, 2).toUpperCase()}</i><strong>{user.name}</strong></span>
        <button className="crm-secondary crm-logout" onClick={() => action.run(logout)} disabled={action.busy} aria-label="Sign out"><LogOut size={16} /></button>
      </header>
      <main className="crm-content">
        <Feedback notice={action.notice} />
        <Routes>
          {pages.map(([path, label, Page]) => path ? <Route key={label} path={path} element={<Page />} /> : <Route key={label} index element={<Page />} />)}
          <Route path="*" element={<Navigate to={url(pages[0][0])} replace />} />
        </Routes>
      </main>
    </div>
  </section>;
}

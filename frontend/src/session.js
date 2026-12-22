import { createContext, useContext } from "react";

export const AuthContext = createContext(null);
export const useAuth = () => useContext(AuthContext);
export const admins = ["SUPER_ADMIN", "ADMIN"];
export const crmRoles = [...admins, "CRM_USER"];
export const atsWriters = [...admins, "RECRUITER", "HR_MANAGER"];
export const atsRoles = [...atsWriters, "HIRING_MANAGER", "INTERVIEWER"];
export const candidateRoles = ["CANDIDATE"];
export function homeForRole(role) {
  if (candidateRoles.includes(role)) return "/candidate/dashboard";
  return atsRoles.includes(role) ? "/ats" : "/crm";
}
export const roleNames = {
  SUPER_ADMIN: "Super Admin", ADMIN: "Admin", RECRUITER: "Recruiter",
  HIRING_MANAGER: "Hiring Manager", CRM_USER: "CRM User", CANDIDATE: "Candidate",
  INTERVIEWER: "Interviewer", HR_MANAGER: "HR Manager",
};

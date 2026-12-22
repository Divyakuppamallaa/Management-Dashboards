import { createContext, useContext } from "react";

export const CrmContext = createContext(null);
export const useCrm = () => useContext(CrmContext);

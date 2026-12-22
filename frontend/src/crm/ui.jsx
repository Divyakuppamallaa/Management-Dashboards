import { RefreshCw } from "lucide-react";
import { useCrm } from "./crmContext";
import { StatusBadge } from "../components/shared/StatusBadge";

export function Status({ value }) {
  return <StatusBadge value={value} />;
}

export function RefreshRecords({ disabled }) {
  const { refresh, refreshing } = useCrm();

  return (
    <button
      className="crm-secondary"
      disabled={disabled || refreshing}
      onClick={refresh}
    >
      <RefreshCw size={16} />
      {refreshing ? "Refreshing..." : "Refresh"}
    </button>
  );
}

import { Link } from "react-router-dom";

export default function CandidateButton({ variant = "primary", busy = false, disabled, to, href, children, ...props }) {
  const className = "candidate-button candidate-button-" + variant;
  if (to) return <Link className={className} to={to} {...props}>{children}</Link>;
  if (href) return <a className={className} href={href} {...props}>{children}</a>;
  return <button className={className} disabled={disabled || busy} aria-busy={busy || undefined} {...props}>{busy ? "Saving…" : children}</button>;
}

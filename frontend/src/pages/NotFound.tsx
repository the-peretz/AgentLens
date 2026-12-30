import { Link } from "react-router";
import { usePageTitle } from "../lib/usePageHeader";

export function NotFound() {
  usePageTitle("Page not found");
  return (
    <div className="text-sm text-muted">
      <p>Page not found</p>
      <Link to="/" className="text-accent">Return to Overview</Link>
    </div>
  );
}

import { TelemetryLink } from "./TelemetryLink";
import { useLocation } from "react-router";

/** A Jira key as a small mono link to the ticket page, keeping the URL's date range. */
export function TicketKeyLink({ ticketKey }: { ticketKey: string }) {
  const { search } = useLocation();
  return (
    <TelemetryLink
      to={{ pathname: `/tickets/${encodeURIComponent(ticketKey)}`, search }}
      className="font-mono text-[11.5px] font-medium text-accent hover:underline"
    >
      {ticketKey}
    </TelemetryLink>
  );
}

/** Zero or more key links in a row; renders nothing for an empty list. */
export function TicketKeyLinks({ keys }: { keys: string[] }) {
  if (keys.length === 0) return null;
  return (
    <span className="inline-flex shrink-0 flex-wrap items-center gap-x-2">
      {keys.map((k) => (
        <TicketKeyLink key={k} ticketKey={k} />
      ))}
    </span>
  );
}

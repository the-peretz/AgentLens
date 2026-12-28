import { Link, type LinkProps } from "react-router";
import { useTelemetry } from "../lib/telemetry";

/** Keep the label when its destination has no custom rollups. */
export function TelemetryLink(props: LinkProps) {
  const { supports } = useTelemetry();
  const path = typeof props.to === "string" ? props.to : props.to.pathname;
  if (path && !supports(path)) {
    return <span className={props.className} title={props.title}>{props.children}</span>;
  }
  return <Link {...props} />;
}

import { usePageTitle } from "../../lib/usePageHeader";

/**
 * Placeholder for pages not yet built (replaced route-by-route by later
 * tasks). Sets the title as the Topbar's page-title slot via usePageTitle —
 * the Topbar's <h1> is the page's single semantic heading (matches
 * DESIGN-NOTES §3: the title lives in the topbar, not repeated in the body),
 * so the body here uses a plain heading-less paragraph.
 */
export function PageStub({ title }: { title: string }) {
  usePageTitle(title);

  return (
    <div className="flex flex-col gap-2">
      <p className="text-[12.5px] text-muted">
        {title} — this page is not built yet.
      </p>
    </div>
  );
}

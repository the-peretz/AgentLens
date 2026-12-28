import { useTelemetry } from "../lib/telemetry";
import { useEffect, useState, type ReactNode } from "react";
import { ArrowDown, ArrowUp, SlidersHorizontal, Trash2 } from "lucide-react";
import { useSearchParams } from "react-router";
import { useGroups } from "../api/hooks";
import {
  defaultLayout,
  labels,
  loadPreferences,
  savePreferences,
  type Layout,
  type Section,
  type View,
} from "../lib/dashboardViews";
import { useDateRange } from "../lib/useDateRange";
import { useGroupFilter } from "../lib/useGroupFilter";
import { useViewer } from "../lib/viewer";

const button =
  "inline-flex items-center justify-center gap-1.5 rounded-md border border-hairline bg-card px-2 py-1.5 text-primary hover:bg-card-alt disabled:opacity-40";
const icon =
  "rounded p-1.5 text-muted hover:bg-card-alt hover:text-primary disabled:opacity-30";

type Props = {
  viewerKey: string | null;
  checkingCoverage: boolean;
  coverageFailed: boolean;
  filter: ReactNode;
  children: Record<Section, ReactNode>;
};

export function DashboardViews({ viewerKey, filter, children, checkingCoverage, coverageFailed }: Props) {
  const { isAdmin, isLoading } = useViewer();
  const { from, to } = useDateRange();
  const { group } = useGroupFilter();
  const groups = useGroups();
  const [params, setSearchParams] = useSearchParams();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [notice, setNotice] = useState("");
  const [{ preferences, persistent }, setState] = useState(() =>
    loadPreferences(viewerKey),
  );
  const { layout, views } = preferences;
  const { pending, signalsFailed, has } = useTelemetry();
  const sections = layout.order.filter(
    (id) => (isAdmin || id !== "operations") && !!children[id],
  );
  const visible = sections.filter((id) => !layout.hidden.includes(id));

  useEffect(() => {
    if (!viewerKey || !persistent) return;
    function sync(event: StorageEvent) {
      if (event.key !== viewerKey && event.key !== null) return;
      const latest = loadPreferences(viewerKey);
      if (latest.persistent) setState(latest);
    }
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, [viewerKey, persistent]);

  function update(
    change: { layout: Layout } | { add: View } | { remove: string },
    message = "",
  ) {
    // A storage event from another tab may still be queued at click time.
    const latest = persistent ? loadPreferences(viewerKey) : null;
    const next = { ...(latest?.persistent ? latest.preferences : preferences) };
    if ("layout" in change) next.layout = change.layout;
    else if ("remove" in change) {
      next.views = next.views.filter((view) => view.name !== change.remove);
    } else if (next.views.some((view) => view.name === change.add.name)) {
      setState({ preferences: next, persistent });
      return false;
    } else {
      next.views = [...next.views, change.add];
    }
    setState({
      preferences: next,
      persistent: savePreferences(viewerKey, next),
    });
    setNotice(message);
    return true;
  }

  function move(id: Section, offset: number) {
    const order = [...layout.order];
    const target = sections[sections.indexOf(id) + offset];
    const a = order.indexOf(id);
    const b = order.indexOf(target);
    [order[a], order[b]] = [order[b], order[a]];
    update({ layout: { ...layout, order } });
  }

  function toggle(id: Section) {
    const hidden = layout.hidden.includes(id)
      ? layout.hidden.filter((item) => item !== id)
      : [...layout.hidden, id];
    update({ layout: { ...layout, hidden } });
  }

  function apply(view: View) {
    const next = new URLSearchParams(params);
    next.set("from", view.from);
    next.set("to", view.to);
    const missing =
      view.group && !groups.data?.groups.some((g) => g.name === view.group);
    if (view.group && !missing) next.set("group", view.group);
    else next.delete("group");
    update(
      { layout: view.layout },
      missing
        ? "Saved group unavailable. Showing all groups."
        : `Applied ${view.name}.`,
    );
    setSearchParams(next);
  }

  const trimmed = name.trim();
  const duplicate = views.some((v) => v.name === trimmed);

  return (
    <div className="flex w-full max-w-[1400px] flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <button
          className={button}
          disabled={isLoading || !sections.length}
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          <SlidersHorizontal size={14} aria-hidden /> Customize
        </button>
        {filter}
      </div>
      {open && (
        <div className="grid gap-5 rounded-xl border border-hairline bg-card p-4 text-xs text-primary md:grid-cols-2">
          <div>
            <div className="mb-2 flex items-center justify-between">
              <h2 className="font-semibold">Sections</h2>
              <button
                className="text-accent"
                onClick={() => update({ layout: defaultLayout })}
              >
                Reset layout
              </button>
            </div>
            {sections.map((id, index) => (
              <div
                key={id}
                className="flex items-center gap-1 border-t border-hairline py-1"
              >
                <label className="flex flex-1 items-center gap-2">
                  <input
                    type="checkbox"
                    checked={visible.includes(id)}
                    onChange={() => toggle(id)}
                  />
                  {id === "rankings" && !has("models") ? "Top skills" :
                    id === "rankings" && !has("skills") ? "Top models" : labels[id]}
                </label>
                {[-1, 1].map((delta) => (
                  <button
                    key={delta}
                    className={icon}
                    aria-label={`Move ${labels[id]} ${delta < 0 ? "up" : "down"}`}
                    disabled={!sections[index + delta]}
                    onClick={() => move(id, delta)}
                  >
                    {delta < 0 ? (
                      <ArrowUp size={15} />
                    ) : (
                      <ArrowDown size={15} />
                    )}
                  </button>
                ))}
              </div>
            ))}
          </div>
          <div className="min-w-0">
            <h2 className="font-semibold">Saved views</h2>
            <p className="mt-1 text-muted">
              Save this layout, date range and group in this browser.
            </p>
            <form
              className="my-3 flex gap-2"
              onSubmit={(event) => {
                event.preventDefault();
                if (!trimmed || duplicate) return;
                const added = update({
                  add: { name: trimmed, layout, from, to, group: group || null },
                });
                if (added) setName("");
              }}
            >
              <input
                aria-label="View name"
                placeholder="View name"
                value={name}
                maxLength={64}
                className="min-w-0 flex-1 rounded-md border border-hairline bg-card-alt px-2"
                onChange={(event) => setName(event.target.value)}
              />
              <button className={button} disabled={!trimmed || duplicate}>
                Save view
              </button>
            </form>
            {duplicate && (
              <p className="text-muted">Choose a different name.</p>
            )}
            {views.map((view) => (
              <div
                className="flex items-center gap-2 border-t border-hairline py-2"
                key={view.name}
              >
                <div className="min-w-0 flex-1 break-words">
                  {view.name}
                  <p className="text-[11px] text-muted">
                    {view.from} – {view.to} · {view.group || "All groups"}
                  </p>
                </div>
                <button
                  className={button}
                  disabled={!!view.group && groups.isPending}
                  aria-label={`Apply ${view.name}`}
                  onClick={() => apply(view)}
                >
                  Apply
                </button>
                <button
                  className={icon}
                  aria-label={`Delete ${view.name}`}
                  onClick={() => update({ remove: view.name })}
                >
                  <Trash2 size={15} />
                </button>
              </div>
            ))}
            <div role="status" className="text-muted">
              {notice}
              {!persistent && <p>Changes last until you leave Overview.</p>}
            </div>
          </div>
        </div>
      )}
      {!pending && !checkingCoverage && (signalsFailed || coverageFailed || (!children.native && !has("users"))) && (
        <p role="status" className="rounded-lg border border-hairline p-4 text-sm text-muted">
          {signalsFailed || coverageFailed ? "Couldn’t check telemetry availability." :
            "No CLI activity rollups yet. Analytics appear as matching telemetry arrives."}
        </p>
      )}
      {sections.length > 0 && visible.length === 0 && (
        <button
          className={button}
          onClick={() => update({ layout: defaultLayout })}
        >
          Show all sections
        </button>
      )}
      {visible.map((id) => (
        <div
          key={id}
          data-dashboard-section={id}
          className="flex min-w-0 flex-col gap-4"
        >
          {children[id]}
        </div>
      ))}
    </div>
  );
}

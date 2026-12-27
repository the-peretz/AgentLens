import type { SecurityHeatmap, SecurityHeatmapCell } from "../../api/types";

const NO_TEAM = "No team";

/** Log-scale step for a call count: 0, 1-9, 10-99, 100-399, 400+. Exported for the boundary tests. */
export function shade(calls: number): 0 | 1 | 2 | 3 | 4 {
  if (calls <= 0) return 0;
  if (calls < 10) return 1;
  if (calls < 100) return 2;
  if (calls < 400) return 3;
  return 4;
}

const SHADE_CLASS: Record<0 | 1 | 2 | 3 | 4, string> = {
  0: "bg-card",
  1: "bg-[color-mix(in_srgb,var(--accent)_10%,transparent)]",
  2: "bg-[color-mix(in_srgb,var(--accent)_25%,transparent)]",
  3: "bg-[color-mix(in_srgb,var(--accent)_45%,transparent)]",
  4: "bg-[color-mix(in_srgb,var(--accent)_70%,transparent)]",
};

function columnLabel(family: string) {
  return family === "security" ? "keychain" : family;
}

function cellLabel(
  cell: SecurityHeatmapCell,
  team: string,
  members: number,
): string {
  if (cell.calls === 0) return `${cell.family}, ${team}: 0 calls`;
  const base = `${cell.family}, ${team}: ${cell.calls} calls, ${cell.users} of ${members} people`;
  return cell.outlier ? `${base}, unusual for this team` : base;
}

export function TeamHeatmap({
  heatmap,
  noTeamUsers,
  onSelectTeam,
}: {
  heatmap: SecurityHeatmap;
  noTeamUsers: number;
  onSelectTeam: (team: string) => void;
}) {
  return (
    <div className="overflow-x-auto">
      <table
        aria-label="Team by sensitive command"
        className="border-separate border-spacing-0.5 text-[11.5px]"
      >
        <thead>
          <tr>
            <td />
            {heatmap.families.map((family) => (
              <th
                key={family}
                scope="col"
                className="px-1 pb-1 text-left font-medium text-muted"
              >
                {columnLabel(family)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {heatmap.rows.map((row) => {
            const team = row.team ?? NO_TEAM;
            const members = row.team === null ? noTeamUsers : row.members;
            return (
              <tr key={team}>
                <th
                  scope="row"
                  className="whitespace-nowrap pr-2 text-left font-normal text-primary"
                >
                  {row.team === null
                    ? `${NO_TEAM} · ${noTeamUsers} people`
                    : row.team}
                </th>
                {row.cells.map((cell) => {
                  const label = cellLabel(cell, team, members);
                  const classes = [
                    "h-9 min-w-16 rounded-card border text-center align-middle",
                    SHADE_CLASS[shade(cell.calls)],
                    cell.outlier
                      ? "border-warning outline outline-2 outline-warning"
                      : "border-hairline",
                  ].join(" ");
                  if (cell.calls === 0)
                    return (
                      <td
                        key={cell.family}
                        aria-label={label}
                        className={classes}
                      >
                        <span aria-hidden="true" className="text-faint">
                          ·
                        </span>
                      </td>
                    );
                  const body = (
                    <span className="flex flex-col leading-tight">
                      <span className="font-medium text-primary">
                        {cell.calls}
                      </span>
                      <span className="text-faint">
                        {cell.users}/{members}
                      </span>
                    </span>
                  );
                  if (row.team === null)
                    return (
                      <td
                        key={cell.family}
                        aria-label={label}
                        className={classes}
                      >
                        {body}
                      </td>
                    );
                  return (
                    <td key={cell.family} className={classes}>
                      <button
                        type="button"
                        aria-label={label}
                        onClick={() => onSelectTeam(team)}
                        className="h-full w-full hover:bg-[color-mix(in_srgb,var(--panel2)_60%,transparent)]"
                      >
                        {body}
                      </button>
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

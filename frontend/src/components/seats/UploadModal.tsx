import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { apiGet, apiUpload, ApiError } from "../../api/client";
import type {
  SeatsOrgsResponse,
  SeatsUploadPreviewResponse,
  SeatsUploadResponse,
  SeatsUploadResultResponse,
} from "../../api/types";

export interface UploadModalProps {
  onClose: () => void;
  onCommitted: (result: SeatsUploadResultResponse) => void;
  opener: HTMLElement | null;
}

interface UploadSnapshot {
  file: File;
  organization: string;
}

/** Accessible two-step CSV import dialog. The commit always uses the preview snapshot. */
export function UploadModal({
  onClose,
  onCommitted,
  opener,
}: UploadModalProps) {
  const [file, setFile] = useState<File | null>(null);
  const [organization, setOrganization] = useState("");
  const [knownOrgs, setKnownOrgs] = useState<string[]>([]);
  const [preview, setPreview] = useState<
    (SeatsUploadPreviewResponse & { snapshot: UploadSnapshot }) | null
  >(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const dialog = useRef<HTMLElement>(null);
  const previewResult = useRef<HTMLDivElement>(null);

  useEffect(() => {
    fileInput.current?.focus();
    return () => opener?.focus();
  }, [opener]);

  useEffect(() => {
    let cancelled = false;
    void apiGet<SeatsOrgsResponse>("/api/seats/orgs")
      .then((data) => {
        if (!cancelled) setKnownOrgs(data.orgs);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (preview) previewResult.current?.focus();
  }, [preview]);

  useEffect(() => {
    function retainFocus(event: FocusEvent) {
      if (!dialog.current?.contains(event.target as Node))
        (submitting ? dialog.current : fileInput.current)?.focus();
    }
    document.addEventListener("focusin", retainFocus);
    return () => document.removeEventListener("focusin", retainFocus);
  }, [submitting]);

  const trimmedOrg = organization.trim();
  const isNewOrg =
    trimmedOrg !== "" &&
    knownOrgs.length > 0 &&
    !knownOrgs.includes(trimmedOrg);

  function setSelectedFile(nextFile: File | null) {
    if (submitting) return;
    setFile(nextFile);
    setPreview(null);
    setError(null);
  }

  function setSelectedOrganization(nextOrganization: string) {
    if (submitting) return;
    setOrganization(nextOrganization);
    setPreview(null);
    setError(null);
  }

  async function upload(snapshot: UploadSnapshot, commit: boolean) {
    setSubmitting(true);
    setError(null);
    const form = new FormData();
    form.set("file", snapshot.file);
    form.set("org_name", snapshot.organization);
    form.set("commit", String(commit));
    try {
      const response = await apiUpload<SeatsUploadResponse>(
        "/api/seats/upload",
        form,
      );
      if (commit) onCommitted(response as SeatsUploadResultResponse);
      else if ("preview" in response)
        setPreview({
          ...response,
          sample: response.sample.slice(0, 5),
          snapshot,
        });
    } catch (err) {
      setError(
        err instanceof ApiError ? err.detail : "Couldn’t upload member CSV",
      );
    } finally {
      setSubmitting(false);
    }
  }

  function trapFocus(event: KeyboardEvent<HTMLElement>) {
    if (event.key === "Escape" && !submitting) return onClose();
    if (event.key !== "Tab") return;
    const focusable = Array.from(
      dialog.current?.querySelectorAll<HTMLElement>(
        'button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])',
      ) ?? [],
    );
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (!first || !last) {
      event.preventDefault();
      dialog.current?.focus();
      return;
    }
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    }
    if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !submitting) onClose();
      }}
    >
      <section
        ref={dialog}
        role="dialog"
        aria-modal="true"
        aria-labelledby="upload-members-title"
        aria-describedby="upload-members-description"
        tabIndex={submitting ? 0 : -1}
        className="w-full max-w-xl rounded-card border border-hairline bg-card p-5 shadow-2xl"
        onKeyDown={trapFocus}
      >
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2
              id="upload-members-title"
              className="text-base font-semibold text-primary"
            >
              Upload members CSV
            </h2>
            <p
              id="upload-members-description"
              className="mt-1 text-[12px] text-muted"
            >
              Preview a CSV before it is imported. The CSV is not saved until
              you confirm.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            className="rounded px-2 py-1 text-sm text-muted hover:bg-card-alt hover:text-primary"
            aria-label="Close upload dialog"
          >
            ×
          </button>
        </div>
        <form
          className="mt-5 flex flex-col gap-4"
          onSubmit={(event) => event.preventDefault()}
        >
          <div>
            <label
              htmlFor="seat-organization"
              className="text-[12px] font-medium text-primary"
            >
              Organization
            </label>
            <input
              id="seat-organization"
              list="seat-organization-options"
              value={organization}
              disabled={submitting}
              onChange={(event) => setSelectedOrganization(event.target.value)}
              required
              autoComplete="off"
              className="mt-1 w-full rounded border border-hairline bg-surface px-3 py-2 text-sm text-primary disabled:opacity-60"
            />
            <datalist id="seat-organization-options">
              {knownOrgs.map((org) => (
                <option key={org} value={org} />
              ))}
            </datalist>
            {isNewOrg && (
              <p role="status" className="mt-1 text-[11.5px] text-warning">
                New organization — this creates a separate team plan rather than
                updating an existing one.
              </p>
            )}
          </div>
          <div>
            <label
              htmlFor="seat-csv"
              className="text-[12px] font-medium text-primary"
            >
              CSV file
            </label>
            <input
              ref={fileInput}
              id="seat-csv"
              aria-label="CSV file"
              type="file"
              accept=".csv,text/csv"
              required
              disabled={submitting}
              onChange={(event) =>
                setSelectedFile(event.target.files?.[0] ?? null)
              }
              className="mt-1 block w-full text-sm text-muted file:mr-3 file:rounded file:border-0 file:bg-accent-bg file:px-3 file:py-2 file:text-sm file:font-medium file:text-accent disabled:opacity-60"
            />
            <button
              type="button"
              disabled={submitting}
              onClick={() => fileInput.current?.click()}
              onDragOver={(event) => event.preventDefault()}
              onDrop={(event) => {
                event.preventDefault();
                setSelectedFile(event.dataTransfer.files[0] ?? null);
              }}
              className="mt-2 w-full rounded border border-dashed border-hairline-strong bg-surface px-3 py-4 text-center text-sm text-muted hover:border-accent hover:text-primary disabled:opacity-60"
            >
              Drop CSV file here or browse
            </button>
            {file && (
              <p className="mt-1 text-[11.5px] text-muted">
                Selected: {file.name}
              </p>
            )}
          </div>
          {error && (
            <p
              role="alert"
              className="rounded border border-danger/30 bg-danger-bg px-3 py-2 text-sm text-danger"
            >
              {error}
            </p>
          )}
          {preview && (
            <div
              ref={previewResult}
              role="status"
              aria-label="CSV preview"
              aria-live="polite"
              tabIndex={-1}
              className="rounded border border-hairline bg-surface p-3 outline-none"
            >
              <p className="font-medium text-primary">
                {preview.rows} rows ready to import
              </p>
              <p className="mt-1 text-[11.5px] text-muted">
                Previewing the first{" "}
                {Math.min(preview.rows, preview.sample.length, 5)} rows.
              </p>
              <div className="mt-2 overflow-x-auto">
                <table
                  aria-label="CSV preview rows"
                  className="w-full text-left text-[12px] text-muted"
                >
                  <thead className="border-b border-hairline text-[10.5px] uppercase tracking-wider text-faint">
                    <tr>
                      <th className="py-1.5 pr-3">Name</th>
                      <th className="py-1.5 pr-3">Email</th>
                      <th className="py-1.5 pr-3">Status</th>
                      <th className="py-1.5">Tier</th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.sample.slice(0, 5).map((member) => (
                      <tr
                        key={member.email}
                        className="border-b border-hairline last:border-0"
                      >
                        <td className="py-1.5 pr-3 text-primary">
                          {member.name || member.email}
                        </td>
                        <td className="py-1.5 pr-3">{member.email}</td>
                        <td className="py-1.5 pr-3">{member.status}</td>
                        <td className="py-1.5">{member.seat_tier}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              disabled={submitting}
              className="rounded px-3 py-2 text-sm text-muted hover:bg-card-alt"
            >
              Cancel
            </button>
            {preview ? (
              <button
                type="button"
                disabled={submitting}
                onClick={() => void upload(preview.snapshot, true)}
                className="rounded bg-accent px-3 py-2 text-sm font-medium text-[color:var(--accent-foreground)] disabled:opacity-60"
              >
                Import {preview.rows} members
              </button>
            ) : (
              <button
                type="button"
                disabled={!file || !organization.trim() || submitting}
                onClick={() => {
                  if (file && organization.trim())
                    void upload(
                      { file, organization: organization.trim() },
                      false,
                    );
                }}
                className="rounded bg-accent px-3 py-2 text-sm font-medium text-[color:var(--accent-foreground)] disabled:opacity-60"
              >
                Preview import
              </button>
            )}
          </div>
        </form>
      </section>
    </div>
  );
}

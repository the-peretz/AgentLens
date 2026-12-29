import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import { Card } from "../components/ui/Card";
import { usePageTitle } from "../lib/usePageHeader";
import { useViewer } from "../lib/viewer";

const field = "mt-1 block w-full rounded-md border border-hairline bg-card-alt p-2 text-primary";
const button = "rounded-md border border-hairline bg-card-alt px-3 py-2 text-accent disabled:opacity-50";

function PersonalGitHub() {
  const [profile, setProfile] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);

  async function connect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const token = String(new FormData(form).get("pat")).trim();
    form.reset();
    setBusy(true);
    setError(false);
    try {
      const response = await fetch("https://api.github.com/user", {
        headers: { Authorization: "Bearer " + token },
        credentials: "omit", redirect: "error", referrerPolicy: "no-referrer",
        cache: "no-store", signal: AbortSignal.timeout(15000),
      });
      if (!response.ok) throw new Error();
      const { login } = await response.json();
      if (!login || typeof login !== "string") throw new Error();
      setProfile(login);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  return <Card title="Personal GitHub account">
    <p className="text-muted">Verify your profile with a personal access token (PAT). This tab sends it
      directly to GitHub once and keeps only your username. This grants no team access.</p>
    {profile ? <div className="flex items-center justify-between">
      <strong>Verified @{profile}</strong>
      <button className={button} onClick={() => setProfile("")}>Forget profile</button>
    </div> : <form method="post" autoComplete="off" onSubmit={connect} className="flex items-end gap-3">
      <label className="flex-1">Personal access token
        <input className={field} required type="password" name="pat" autoComplete="off" />
      </label>
      <button className={button} disabled={busy}>{busy ? "Checking…" : "Verify GitHub"}</button>
    </form>}
    {error && <p role="alert">Couldn’t verify this account. Check your token and connection.</p>}
  </Card>;
}

const providers = { github: "GitHub App", google: "Google", oidc: "OpenID Connect" };

function TeamSetup() {
  const [provider, setProvider] = useState<keyof typeof providers>("github");
  const [base, setBase] = useState("");
  const [message, setMessage] = useState("");

  function download(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const value = (name: string) => String(data.get(name) ?? "").trim();
    const domain = value("domain").toLowerCase();
    const admin = value("admin").toLowerCase();
    const secret = value("secret");
    const origin = base.trim().replace(/\/$/, "");
    const issuer = value("issuer");
    try {
      const url = new URL(origin);
      if (url.protocol !== "https:" || url.origin !== origin) throw new Error();
      if (issuer) {
        const idp = new URL(issuer);
        if (idp.protocol !== "https:" || idp.username || idp.password || idp.search || idp.hash) throw new Error();
      }
    } catch {
      return setMessage("Use an HTTPS dashboard origin without a path and a valid HTTPS issuer for OIDC.");
    }
    if (!admin.endsWith("@" + domain) || !/^[a-z0-9-]+(\.[a-z0-9-]+)+$/.test(domain)) {
      return setMessage("Enter one organization domain matching the administrator email.");
    }
    if ((provider === "oidc" && !issuer) || !secret || !value("client") || /^(github_pat_|gh[pousr]_)/i.test(secret)) {
      return setMessage("Enter an OAuth client ID and client secret. Personal tokens cannot configure team sign-in.");
    }
    const cookie = btoa(String.fromCharCode(...crypto.getRandomValues(new Uint8Array(32))))
      .replaceAll("+", "-").replaceAll("/", "_");
    const settings = {
      AUTH_PROVIDER: provider, PUBLIC_BASE_URL: origin, GITHUB_ORG: value("org"),
      OIDC_CLIENT_ID: value("client"), OIDC_CLIENT_SECRET: secret, OIDC_ISSUER_URL: issuer,
      OIDC_EMAIL_DOMAIN: domain, ADMIN_EMAILS: admin, SECURITY_INTERNAL_DOMAINS: domain,
      MONTHLY_CLI_BUDGET_USD: value("budget") || "0",
      RETENTION_DAYS: value("retention"), COOKIE_SECRET: cookie,
    };
    if (Object.values(settings).some(v => /[\s'\\$]/.test(v))) {
      return setMessage("These values require manual team.env setup. Check for spaces, quotes, backslashes or dollar signs.");
    }
    const text = Object.entries(settings).map(([key, v]) => key + "='" + v + "'\n").join("");
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    link.download = "team.env";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    (form.elements.namedItem("secret") as HTMLInputElement).value = "";
    setMessage("Keep team.env private. Move it to the project root on the host and run chmod 600 team.env before starting the team stack.");
  }

  return <Card title="Team sign-in">
    <p className="text-muted">Choose one provider for a new deployment. The browser creates a private
      Compose configuration locally. Existing installations should merge settings manually to preserve integrations and secrets.</p>
    <div className="flex flex-wrap gap-2">
      {Object.entries(providers).map(([id, name]) =>
        <button key={id} aria-pressed={provider === id} className={button + " aria-pressed:border-accent aria-pressed:text-primary"}
          onClick={() => { setProvider(id as keyof typeof providers); setMessage(""); }}>{name}</button>)}
    </div>
    <form method="post" key={provider} autoComplete="off" onSubmit={download} className="grid gap-4 sm:grid-cols-2">
      <label className="sm:col-span-2">Dashboard URL
        <input className={field} required type="url" placeholder="https://dashboard.example.org"
          value={base} onChange={e => setBase(e.target.value)} />
        <span className="mt-2 block break-all text-xs text-muted">Register the callback <code>{base.replace(/\/$/, "") || "https://dashboard.example.org"}/oauth2/callback</code></span>
      </label>
      <label>Allowed email domain<input className={field} name="domain" placeholder="example.org" required /></label>
      <label>Administrator email<input className={field} name="admin" type="email" required /></label>
      {provider === "github" && <label className="sm:col-span-2">GitHub organization
        <input className={field} name="org" required pattern="[A-Za-z0-9]([A-Za-z0-9\-]{0,37}[A-Za-z0-9])?" />
        <span className="text-xs text-muted">Install the app in this organization with read access to members and user email addresses. Use the client ID, not the numeric App ID.</span>
      </label>}
      {provider === "oidc" && <label className="sm:col-span-2">Issuer URL<input className={field} name="issuer" type="url" required /></label>}
      <label>{providers[provider]} client ID<input className={field} name="client" required /></label>
      <label>Client secret<input className={field} name="secret" required type="password" autoComplete="new-password" /></label>
      <label>Monthly CLI budget (USD)
        <input className={field} type="number" min={0} step="0.01" defaultValue={0} name="budget" />
        <span className="text-xs text-muted">Optional. Overview warns at 80% and 100%. Zero turns warnings off.</span>
      </label>
      <label>Server history retention in days
        <input className={field} type="number" min={0} max={3650} required defaultValue={0} name="retention" />
        <span className="text-xs text-muted">0 keeps history. Values from 1 to 3650 permanently delete older usage and uploaded history on startup and daily at midnight UTC. Today counts as one day.</span>
      </label>
      <div className="sm:col-span-2"><button className={button}>Download private team.env</button></div>
      {message && <p role="status" className="sm:col-span-2">{message}</p>}
    </form>
  </Card>;
}

export function Connections() {
  usePageTitle("Connections", "Account and access");
  const { demo, isAdmin } = useViewer();
  return <div className="grid max-w-3xl gap-4 text-sm">
    {isAdmin && !demo && <Card title="Workspace" actions={<Link to="/workspace" className="text-accent">Open workspace →</Link>}>
      <p className="text-muted">Check telemetry, set a budget and schedule team reports.</p>
    </Card>}
    <Card title="Background collection" actions={<Link to="/personal" className="text-accent">Personal usage →</Link>}>
      <p className="text-muted">Schedule local Claude Code, Codex and Cursor reports. Team users can pair a device to sync daily totals.</p>
    </Card>
    {window.isSecureContext ? <>
      <PersonalGitHub />
      {(demo || isAdmin) && <TeamSetup />}
    </> : <p>Open AgentLens on localhost or over HTTPS to configure credentials.</p>}
  </div>;
}

import { hueFromEmail, initials } from "../../lib/format";

export interface AvatarProps {
  /** Used to derive the stable per-identity hue (DESIGN-NOTES §1: `hsl(hue(email) 42% 30%)`, same formula both themes). */
  email: string;
  /** Display name when present; falls back to `email` for initials when omitted. */
  name?: string;
  size?: number;
  className?: string;
}

/**
 * Circular initials avatar with a stable hash-derived hue per email — the
 * "7th, per-identity color" from DESIGN-NOTES §1, independent of the active
 * theme (same fixed 42%/30% saturation/lightness in both dark and light).
 */
export function Avatar({ email, name, size = 28, className }: AvatarProps) {
  const hue = hueFromEmail(email);
  const label = initials(name || email);
  return (
    <span
      className={[
        "inline-flex flex-none items-center justify-center rounded-full font-semibold",
        className ?? "",
      ].join(" ")}
      style={{
        width: size,
        height: size,
        fontSize: Math.round(size * 0.36),
        background: `hsl(${hue} 42% 30%)`,
        color: "#eef4f8",
      }}
      aria-hidden="true"
    >
      {label}
    </span>
  );
}

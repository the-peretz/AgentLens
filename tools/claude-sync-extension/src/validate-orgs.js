function normalized(value) {
  return (value ?? "").trim().toLowerCase();
}

export function validateOrgs(orgs) {
  if (orgs.some((org) => !normalized(org.uuid)))
    return "Every organization mapping needs a Claude organization UUID.";
  for (const [field, label] of [
    ["seatsName", "seats"],
    ["extraUsageName", "extra-usage"],
  ]) {
    const names = orgs.map((org) => normalized(org[field])).filter(Boolean);
    if (new Set(names).size !== names.length)
      return `Duplicate ${label} organization mapping.`;
  }
  return null;
}

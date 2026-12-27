export function utcToday(now) {
  return now.toISOString().slice(0, 10);
}

export function windowStart(today, windowDays) {
  const [year, month, day] = today.split("-").map(Number);
  const date = new Date(Date.UTC(year, month - 1, day - (windowDays - 1)));
  return date.toISOString().slice(0, 10);
}

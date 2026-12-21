export default async function handler(req: any, res: any) {
  const apiUrl = (process.env.RENDER_API_URL || process.env.VITE_API_BASE_URL || "")
    .replace(/\/+$/, "")
    .replace(/\/api\/v1$/, "");
  const secret = process.env.CRON_SECRET || "";
  if (!apiUrl || !secret) {
    return res.status(500).json({ error: "RENDER_API_URL or CRON_SECRET not configured on Vercel" });
  }

  const incomingAuth = req.headers?.authorization || "";
  if (incomingAuth !== `Bearer ${secret}`) {
    return res.status(401).json({ error: "Unauthorized" });
  }

  const tier = typeof req.query?.tier === "string" ? req.query.tier : "rss";
  const upstream = await fetch(`${apiUrl}/api/cron/sync?tier=${encodeURIComponent(tier)}`, {
    method: "POST",
    headers: { Authorization: `Bearer ${secret}` },
  });
  const text = await upstream.text();
  return res.status(upstream.status).send(text);
}

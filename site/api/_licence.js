// Shared helpers for the licence endpoints (Vercel Node functions, no dependencies).
const crypto = require("node:crypto");

const API = process.env.POLAR_API || "https://api.polar.sh";
const PASS_DAYS = 90;

// Polar's public licence-key endpoints (no API token needed; made for desktop apps).
async function polar(action, fields) {
  let r;
  try {
    r = await fetch(API + "/v1/customer-portal/license-keys/" + action, {
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      body: JSON.stringify(Object.assign({ organization_id: process.env.POLAR_ORG_ID }, fields)),
    });
  } catch (e) {
    return { status: 0, body: { detail: "Couldn't reach the licence service. Try again in a minute." } };
  }
  let j = {};
  try { j = await r.json(); } catch (e) { /* 204 or not JSON */ }
  return { status: r.status, body: j };
}

function detail(body, fallback) {
  return typeof body.detail === "string" ? body.detail : fallback;
}

// Optional: only accept keys from this licence-key benefit (i.e. the Wrenchlight product).
function benefitAllowed(lk) {
  const want = process.env.POLAR_BENEFIT_ID;
  return !want || (lk && String(lk.benefit_id) === String(want));
}

// A key is usable while Polar says "granted" and it has no expiry in the past.
function keyUsable(lk) {
  return !!lk && lk.status === "granted" && (!lk.expires_at || Date.parse(lk.expires_at) > Date.now());
}

function b64url(buf) {
  return Buffer.from(buf).toString("base64").replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

// A pass is base64url(JSON payload) + "." + base64url(RSA-SHA256 signature over the first part).
function signPass({ key, device, instance, email }) {
  const now = Math.floor(Date.now() / 1000);
  const payload = {
    v: 1,
    k: crypto.createHash("sha256").update(key.trim()).digest("hex").slice(0, 32),
    d: device,
    i: instance,
    e: email || "",
    iat: now,
    exp: now + PASS_DAYS * 86400,
  };
  const head = b64url(JSON.stringify(payload));
  const pem = (process.env.LICENCE_PRIVATE_KEY || "").replace(/\\n/g, "\n");
  const sig = crypto.sign("sha256", Buffer.from(head), { key: pem, padding: crypto.constants.RSA_PKCS1_PADDING });
  return head + "." + b64url(sig);
}

async function readBody(req) {
  if (req.body && typeof req.body === "object") return req.body;
  const chunks = [];
  for await (const c of req) chunks.push(c);
  try { return JSON.parse(Buffer.concat(chunks).toString("utf8") || "{}"); } catch (e) { return {}; }
}

function send(res, code, obj) {
  res.statusCode = code;
  res.setHeader("Content-Type", "application/json");
  res.setHeader("Cache-Control", "no-store");
  res.end(JSON.stringify(obj));
}

// True once the signing key and Polar organization are configured on Vercel.
function ready() { return !!(process.env.LICENCE_PRIVATE_KEY && process.env.POLAR_ORG_ID); }

function clean(s, max) { return String(s || "").trim().slice(0, max); }

module.exports = { polar, detail, benefitAllowed, keyUsable, signPass, readBody, send, clean, ready };

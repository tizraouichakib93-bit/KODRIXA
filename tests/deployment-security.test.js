const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = path.resolve(__dirname, "..");
const read = (name) => fs.readFileSync(path.join(root, name), "utf8");

test("only the HTTPS edge publishes public host ports", () => {
  const compose = read("compose.yaml");
  const serviceStart = (name) => compose.indexOf("\n  " + name + ":\n") + 1;
  const appStart = serviceStart("app");
  const redisStart = serviceStart("redis");
  const caddyStart = serviceStart("caddy");
  const app = compose.slice(appStart, redisStart);
  const redis = compose.slice(redisStart, caddyStart);
  const caddy = compose.slice(caddyStart, compose.indexOf("\nnetworks:"));

  assert.match(app, /expose:\s*\n\s*- "8000"/);
  assert.match(app, /headers=\{\x27Host\x27: os\.environ\[\x27KODRIXA_DOMAIN\x27\]\}/, "the internal health check must use an allowlisted Host header");
  assert.match(compose, /volume-init:[\s\S]*chown -R 10001:10001 \/app-data \/redis-data/);
  assert.match(app, /volume-init:[\s\S]*service_completed_successfully/);
  assert.match(redis, /user: "10001:10001"/);
  assert.match(redis, /volume-init:[\s\S]*service_completed_successfully/);
  assert.doesNotMatch(app, /^\s+ports:/m, "the API must not publish port 8000");
  assert.doesNotMatch(redis, /^\s+ports:/m, "Redis must not publish port 6379");
  assert.match(redis, /internal: true|ipv4_address: 172\.31\.0\.4/);
  assert.doesNotMatch(redis, /KODRIXA_API_KEY|KODRIXA_SMTP_PASSWORD|KODRIXA_MFA_ENCRYPTION_KEY/);
  assert.match(caddy, /"80:80"/);
  assert.match(caddy, /"443:443"/);
  assert.match(caddy, /"443:443\/udp"/);
  assert.match(caddy, /user: "10001:10001"/);
  assert.match(caddy, /read_only: true/);
  assert.match(caddy, /cap_add:[\s\S]*- NET_BIND_SERVICE/);
  assert.match(compose, /chown -R 10001:10001[\s\S]*caddy-data \/caddy-config/);
});

test("Redis uses a private ACL file and only the commands needed by the limiter", () => {
  const compose = read("compose.yaml");
  assert.match(compose, /--aclfile \/tmp\/users\.acl/);
  assert.match(compose, /image: redis:7\.4-alpine/);
  assert.match(compose, /user default reset on/);
  assert.match(compose, /-@all/);
  assert.match(compose, /~kodrixa:limits:\*/);
  const aclLine = compose.split("\n").find((line) => line.includes("printf 'user default"));
  const slashN = String.fromCharCode(92) + "n";
  const doubleSlashN = String.fromCharCode(92, 92) + "n";
  assert.ok(aclLine.includes("pexpire" + slashN + "'"), "ACL file must end with a real newline escape");
  assert.ok(!aclLine.includes("pexpire" + doubleSlashN + "'"), "ACL file must not contain a literal backslash-n suffix");
  assert.match(compose, /-@all/);
  assert.match(compose, /~kodrixa:limits:\*/);
  assert.match(compose, /REDISCLI_AUTH:/);
  assert.ok(compose.includes('"$$KODRIXA_REDIS_PASSWORD"'), "Compose must defer secret expansion to the container shell");
  assert.doesNotMatch(compose, /redis-cli --user default -a/);
  assert.doesNotMatch(compose, /--requirepass/);
  assert.match(compose, /tmpfs:[\s\S]*\/tmp:rw,noexec,nosuid,nodev/);
});

test("Caddy terminates TLS and overwrites client forwarding metadata", () => {
  const caddy = read("Caddyfile");
  assert.match(caddy, /reverse_proxy app:8000/);
  assert.match(caddy, /header_up X-Forwarded-For \{http\.request\.remote\.host\}/);
  assert.match(caddy, /header_down -Strict-Transport-Security/);
  assert.match(caddy, /Strict-Transport-Security "max-age=31536000"/);
  assert.match(caddy, /X-Content-Type-Options "nosniff"/);
  assert.match(caddy, /Referrer-Policy "no-referrer"/);
});

test("production image is non-root, read-only at runtime and drops Linux capabilities", () => {
  const dockerfile = read("Dockerfile");
  const compose = read("compose.yaml");
  assert.match(dockerfile, /USER 10001:10001/);
  assert.match(compose, /read_only: true/);
  assert.match(compose, /cap_drop:[\s\S]*- ALL/);
  assert.match(compose, /no-new-privileges:true/);
});

test("environment secrets are excluded from Git and the container build context", () => {
  const ignore = read(".gitignore");
  const dockerignore = read(".dockerignore");
  assert.match(ignore, /^\.env$/m);
  assert.match(dockerignore, /^\.env$/m);
  assert.doesNotMatch(dockerignore, /!\.env$/m);
});

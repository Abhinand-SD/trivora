// Browser talks only to Next; /api/* is proxied to the ops brain (no CORS needed).
module.exports = { async rewrites() { return [{ source: "/api/:p*", destination: `${process.env.OPS_URL || "http://localhost:9000"}/:p*` }]; } };

import https from "node:https";

export function getStatus(host) {
  return new Promise((resolve, reject) => {
    https
      .get({ host, path: "/status", timeout: 3000, rejectUnauthorized: false }, (res) => resolve(res.statusCode))
      .on("error", reject);
  });
}

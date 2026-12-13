const UUID = "[0-9a-fA-F-]{36}";

export type Route =
  | { name: "login" }
  | { name: "home" }
  | { name: "workspaces" }
  | { name: "account" }
  | { name: "design" }
  | { name: "workspace"; id: string }
  | { name: "workbook"; id: string }
  | { name: "chart"; id: string; chartId: string }
  | { name: "shared"; token: string };

const SHARED = /^\/s\/([A-Za-z0-9_-]{16,100})$/;

/** A read-only shared link: opens without signing in. */
export const isSharedPath = (path: string): boolean => SHARED.test(path);

export function parseRoute(path: string): Route {
  const sh = SHARED.exec(path);
  if (sh?.[1]) return { name: "shared", token: sh[1] };
  const ws = new RegExp(`^/workspaces/(${UUID})$`).exec(path);
  if (ws?.[1]) return { name: "workspace", id: ws[1] };
  const ch = new RegExp(`^/workbooks/(${UUID})/charts/(${UUID})$`).exec(path);
  if (ch?.[1] && ch[2]) return { name: "chart", id: ch[1], chartId: ch[2] };
  const wb = new RegExp(`^/workbooks/(${UUID})$`).exec(path);
  if (wb?.[1]) return { name: "workbook", id: wb[1] };
  if (path === "/login") return { name: "login" };
  if (path === "/account") return { name: "account" };
  if (path === "/design") return { name: "design" };
  if (path === "/workspaces") return { name: "workspaces" };
  return { name: "home" };
}

export const isKnownSignedInPath = (path: string): boolean =>
  path === "/home" || path === "/design" || path === "/workspaces" || path === "/account" || /^\/workspaces\/[0-9a-fA-F-]{36}$/.test(path) || /^\/workbooks\/[0-9a-fA-F-]{36}$/.test(path) || /^\/workbooks\/[0-9a-fA-F-]{36}\/charts\/[0-9a-fA-F-]{36}$/.test(path);

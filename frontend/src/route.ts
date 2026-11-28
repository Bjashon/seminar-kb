/** Where on the site she is, as a link of its own: the part of the address after "#".
 *
 *    #/dashboard  #/index  #/trainer  #/projects/<slug>  #/projects/<slug>/text
 *
 *  So a page can be bookmarked or sent, and the browser's Back and Forward
 *  move between tabs, projects and a project's text. A hash and not a path:
 *  the server answers /projects/... itself (the API) and serves the built
 *  app as static files, so a path would need a fallback there. An address
 *  without a hash is the dashboard; "#import=<code>" (cards sent from a
 *  course on claude.ai) is not a place and is read by App itself. */

export type Mode = "reader" | "index" | "trainer" | "projects";

export interface Route {
  mode: Mode;
  /** The project open in «Статьи»; null in the other tabs, or «Статьи» before a project is chosen. */
  project: string | null;
  /** The project's own text (projects/<slug>/text.html) instead of its page. */
  text: boolean;
}

const PATHS: [Mode, string][] = [
  ["reader", "dashboard"],
  ["index", "index"],
  ["trainer", "trainer"],
  ["projects", "projects"],
];

export const HOME: Route = { mode: "reader", project: null, text: false };

export function parseRoute(hash: string): Route | null {
  if (hash === "" || hash === "#" || hash === "#/") return HOME;
  const m = /^#\/([a-z]+)(?:\/([^/]+)(\/text)?)?\/?$/.exec(hash);
  if (!m) return null;
  const found = PATHS.find(([, path]) => path === m[1]);
  if (!found) return null;
  const mode = found[0];
  if (mode !== "projects" || !m[2]) return { mode, project: null, text: false };
  try {
    return { mode, project: decodeURIComponent(m[2]), text: !!m[3] };
  } catch {
    return null;
  }
}

export function routeHash(r: Route): string {
  const base = "#/" + PATHS.find(([mode]) => mode === r.mode)![1];
  if (r.mode !== "projects" || !r.project) return base;
  return `${base}/${encodeURIComponent(r.project)}${r.text ? "/text" : ""}`;
}

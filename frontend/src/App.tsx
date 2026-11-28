import { useCallback, useEffect, useRef, useState } from "react";
import type { Board, CanvasEdge, CanvasNode, EntityDetail, EntitySummary, Lang } from "./types";
import { api } from "./api";
import { Canvas, type FocusRequest } from "./Canvas";
import { partLabel } from "./dates";
import { IndexPage } from "./IndexPage";
import { Trainer, type Deletion } from "./Trainer";
import { ProjectsPage } from "./ProjectsPage";
import { ImportCards } from "./ImportCards";
import { SourcePanel } from "./SourcePanel";
import { installExternalLinkMenu } from "./externalLinks";
import { HOME, parseRoute, routeHash, type Mode, type Route } from "./route";

const TAB_TITLES: Record<Mode, string> = { reader: "Дашборд", index: "Указатель", trainer: "Тренажёр", projects: "Статьи" };

// New-card spawn positions cycle through a small grid anchored near the
// canvas origin, instead of drifting indefinitely (fromNode.x + 470 forever,
// or 60 + prev.length * 30 forever) -- that used to walk cards off the edge
// of whatever's currently scrolled into view, making them look "invisible".
const SPAWN_ORIGIN_X = 60;
const SPAWN_ORIGIN_Y = 60;
const SPAWN_STEP_X = 470;
const SPAWN_STEP_Y = 260;
const SPAWN_COLS = 3;
const SPAWN_ROWS = 3;

/** The summary card a board opens with. Not a real entity (nothing to fetch,
 *  no /entities/ row) -- just shaped like one so NodeCard can render it,
 *  which also makes every entity title mentioned in it a clickable link. */
function briefDetail(slug: string, brief: NonNullable<Board["brief"]>): EntityDetail {
  const parts = brief.parts.map((p) => partLabel(p.episode_code, p.date)).join(", ");
  const withCitation = (text: string) => (brief.bibliography ? `${text}\n\n*${brief.bibliography}*` : text);
  return {
    slug,
    kind: "brief",
    title_ru: brief.title,
    title_en: brief.title,
    statement_ru: withCitation(brief.brief_ru),
    statement_en: withCitation(brief.brief_en ?? brief.brief_ru),
    proof_ru: null,
    proof_en: null,
    aliases: [],
    links: [],
    topic: null,
    source: { label: parts, document: null, page: null, episode_code: null, citation: null },
    uses: [],
    used_by: [],
  };
}

export default function App() {
  const [entities, setEntities] = useState<EntitySummary[]>([]);
  const [details, setDetails] = useState<Record<string, EntityDetail>>({});
  // The tab (and in «Статьи» the project and its text) is the address after "#" (route.ts):
  // every move writes it, and Back / Forward or a pasted link set the page from it.
  const [route, setRoute] = useState<Route>(() => parseRoute(window.location.hash) ?? HOME);
  const mode = route.mode;
  const navigate = useCallback((r: Route, replace = false) => {
    const hash = routeHash(r);
    if (window.location.hash !== hash) {
      if (replace) window.history.replaceState(null, "", hash);
      else window.history.pushState(null, "", hash);
    }
    setRoute(r);
  }, []);
  const setMode = useCallback((m: Mode) => navigate({ mode: m, project: null, text: false }), [navigate]);
  useEffect(() => {
    const follow = () => {
      const r = parseRoute(window.location.hash);
      if (r) setRoute(r);
    };
    window.addEventListener("popstate", follow);
    window.addEventListener("hashchange", follow);
    return () => {
      window.removeEventListener("popstate", follow);
      window.removeEventListener("hashchange", follow);
    };
  }, []);
  // The tab's name in the browser's title (bookmarks, history); «Статьи» names the project itself.
  useEffect(() => {
    if (mode !== "projects") document.title = `${TAB_TITLES[mode]} — Seminar KB`;
  }, [mode]);
  const navigateProject = useCallback(
    (p: { project: string; text: boolean }, replace = false) => navigate({ mode: "projects", ...p }, replace),
    [navigate]
  );
  const [nodes, setNodes] = useState<CanvasNode[]>([]);
  const [edges, setEdges] = useState<CanvasEdge[]>([]);
  const [sourceSlug, setSourceSlug] = useState<string | null>(null);
  const [pendingLayout, setPendingLayout] = useState<string[] | null>(null);
  const [focus, setFocus] = useState<FocusRequest | null>(null);
  // A project page asking the trainer to drill its cards: switches to the
  // trainer tab with that talk already picked (see Trainer's `request`).
  const [trainerRequest, setTrainerRequest] = useState<{ talkId: number | null; seq: number } | null>(null);
  const openTrainer = useCallback((talkId: number | null) => {
    setTrainerRequest((prev) => ({ talkId, seq: (prev?.seq ?? 0) + 1 }));
    setMode("trainer");
  }, [setMode]);

  const reloadEntities = useCallback(() => {
    api.listEntities().then(setEntities);
  }, []);
  useEffect(reloadEntities, [reloadEntities]);

  // Cards made in a course on claude.ai arrive as a link "…/#import=<code>"
  // (or are pasted on a project page); nothing is added until she says so.
  const [importing, setImporting] = useState<{ code: string | null } | null>(() =>
    window.location.hash.startsWith("#import=") ? { code: window.location.hash.slice("#import=".length) } : null
  );
  useEffect(() => {
    if (window.location.hash.startsWith("#import=")) {
      window.history.replaceState(null, "", window.location.pathname + window.location.search);
    }
  }, []);
  const onImported = useCallback(
    (talkId: number | null) => {
      setImporting(null);
      reloadEntities();
      openTrainer(talkId);
    },
    [reloadEntities, openTrainer]
  );
  useEffect(() => installExternalLinkMenu(), []);

  // Stable across renders (functional state updates only) so that
  // NodeCard, wrapped in React.memo, doesn't re-render -- and stomp on
  // MathJax's already-typeset DOM -- every time a sibling card changes.
  const ensureDetail = useCallback((slug: string) => {
    setDetails((prev) => {
      if (prev[slug]) return prev;
      api.getEntity(slug).then((d) => setDetails((p) => ({ ...p, [slug]: d })));
      return prev;
    });
  }, []);

  const gotoFromCard = useCallback(
    (fromSlug: string | null, toSlug: string) => {
      ensureDetail(toSlug);
      setFocus({ slug: toSlug, n: Date.now() });
      setNodes((prev) => {
        if (prev.some((n) => n.slug === toSlug)) return prev;
        const fromNode = fromSlug ? prev.find((n) => n.slug === fromSlug) : null;
        let x: number, y: number;
        if (fromNode) {
          const col = Math.round((fromNode.x - SPAWN_ORIGIN_X) / SPAWN_STEP_X);
          const nextCol = (col + 1) % SPAWN_COLS;
          x = SPAWN_ORIGIN_X + nextCol * SPAWN_STEP_X;
          y = nextCol === 0 ? SPAWN_ORIGIN_Y : fromNode.y;
        } else {
          const i = prev.length % (SPAWN_COLS * SPAWN_ROWS);
          x = SPAWN_ORIGIN_X + (i % SPAWN_COLS) * SPAWN_STEP_X;
          y = SPAWN_ORIGIN_Y + Math.floor(i / SPAWN_COLS) * SPAWN_STEP_Y;
        }
        return [...prev, { slug: toSlug, x, y, lang: "ru" as Lang, proofOpen: false, scale: 1 }];
      });
      if (fromSlug && fromSlug !== toSlug) {
        setEdges((prev) =>
          prev.some((e) => (e.from === fromSlug && e.to === toSlug) || (e.from === toSlug && e.to === fromSlug))
            ? prev
            : [...prev, { from: fromSlug, to: toSlug }]
        );
      }
    },
    [ensureDetail]
  );

  const moveNode = useCallback((slug: string, x: number, y: number) => {
    setNodes((prev) => prev.map((n) => (n.slug === slug ? { ...n, x, y } : n)));
  }, []);
  const placeMany = useCallback((positions: Record<string, { x: number; y: number }>) => {
    setNodes((prev) => prev.map((n) => (positions[n.slug] ? { ...n, ...positions[n.slug] } : n)));
  }, []);
  const layoutDone = useCallback(() => setPendingLayout(null), []);

  // A paper's board replaces whatever was on the canvas: every entity of the
  // paper at once, linked, in dependency order (the backend sorts it; Canvas
  // packs it into rows once the cards have rendered and can be measured).
  const openBoard = useCallback(
    (talkId: number) => {
      api.getBoard(talkId).then((board: Board) => {
        board.slugs.forEach(ensureDetail);
        let slugs = board.slugs;
        if (board.brief) {
          const briefSlug = `brief-${talkId}`;
          const brief = briefDetail(briefSlug, board.brief);
          setDetails((prev) => ({ ...prev, [briefSlug]: brief }));
          slugs = [briefSlug, ...slugs];
        }
        setNodes(slugs.map((slug, i) => ({ slug, x: 40, y: 40 + i * 4, lang: "ru" as Lang, proofOpen: false, scale: 1 })));
        setEdges(board.edges.map((e) => ({ from: e.from_slug, to: e.to_slug })));
        setPendingLayout(slugs);
        setMode("reader");
      });
    },
    [ensureDetail, setMode]
  );
  const closeNode = useCallback((slug: string) => {
    setNodes((prev) => prev.filter((n) => n.slug !== slug));
    setEdges((prev) => prev.filter((e) => e.from !== slug && e.to !== slug));
  }, []);
  const setNodeLang = useCallback((slug: string, lang: Lang) => {
    setNodes((prev) => prev.map((n) => (n.slug === slug ? { ...n, lang } : n)));
  }, []);
  const setNodeScale = useCallback((slug: string, scale: number) => {
    setNodes((prev) => prev.map((n) => (n.slug === slug ? { ...n, scale } : n)));
  }, []);
  const toggleProof = useCallback((slug: string) => {
    setNodes((prev) => prev.map((n) => (n.slug === slug ? { ...n, proofOpen: !n.proofOpen } : n)));
  }, []);
  // The violet bookmark: shown at once, and taken back if the server refuses,
  // so a card never looks saved when it is not.
  const setBookmark = useCallback((slug: string, on: boolean) => {
    const apply = (value: boolean) =>
      setDetails((prev) => (prev[slug] ? { ...prev, [slug]: { ...prev[slug], bookmarked: value } } : prev));
    apply(on);
    api.bookmark(slug, on).then((card) => apply(card.bookmarked)).catch(() => apply(!on));
  }, []);
  // Deleting a card (any card, from the board or the trainer) only hides it
  // on the server. The last one deleted can be brought back from the note at
  // the bottom for a few seconds -- to the board too, if it was open there --
  // and any one later from the trainer's "Удалённые". The trainer hears of
  // every deletion and return (`deletion`): it takes the card out of the deck
  // on screen and puts it back.
  const [deletion, setDeletion] = useState<Deletion | null>(null);
  const [undo, setUndo] = useState<{ slug: string; node?: CanvasNode; edges: CanvasEdge[] } | null>(null);
  const nodesRef = useRef(nodes);
  nodesRef.current = nodes;
  const edgesRef = useRef(edges);
  edgesRef.current = edges;
  const modeRef = useRef(mode);
  modeRef.current = mode;
  const deleteCard = useCallback(
    async (slug: string, title: string) => {
      if (!window.confirm(`Удалить карточку «${title}»? Её можно будет вернуть.`)) return;
      try {
        await api.deleteEntity(slug);
      } catch {
        window.alert("Не получилось удалить карточку: нет связи с сервером. Попробуй ещё раз.");
        return;
      }
      setUndo({
        slug,
        node: nodesRef.current.find((n) => n.slug === slug),
        edges: edgesRef.current.filter((e) => e.from === slug || e.to === slug),
      });
      setEntities((prev) => prev.filter((e) => e.slug !== slug));
      setDetails((prev) => {
        const rest = { ...prev };
        delete rest[slug];
        return rest;
      });
      closeNode(slug);
      setDeletion({ slug, deleted: true, seq: Date.now() });
    },
    [closeNode]
  );
  // Brought back (from the note, or from "Удалённые"): in the lists again,
  // and its terms are links again in the other cards' texts. A note still
  // offering to bring it back has nothing left to do.
  const restored = useCallback(
    (d: EntityDetail) => {
      setUndo((u) => (u?.slug === d.slug ? null : u));
      setDetails((prev) => ({ ...prev, [d.slug]: d }));
      reloadEntities();
      setDeletion({ slug: d.slug, deleted: false, seq: Date.now() });
    },
    [reloadEntities]
  );
  const undoDelete = useCallback(() => {
    if (!undo) return;
    const { slug, node, edges: nodeEdges } = undo;
    setUndo(null);
    api
      .undeleteEntity(slug)
      .then((d) => {
        restored(d);
        if (!node) return;
        setNodes((prev) => (prev.some((n) => n.slug === slug) ? prev : [...prev, node]));
        setEdges((prev) => [...prev, ...nodeEdges.filter((e) => !prev.some((p) => p.from === e.from && p.to === e.to))]);
        if (modeRef.current === "reader") setFocus({ slug, n: Date.now() });
      })
      .catch(() => window.alert("Не получилось вернуть карточку. Она есть в тренажёре, в списке «Удалённые»."));
  }, [undo, restored]);
  useEffect(() => {
    if (!undo) return;
    const t = setTimeout(() => setUndo(null), 8000);
    return () => clearTimeout(t);
  }, [undo]);
  // She rewrote a card on the site (or brought its original back): the new
  // text everywhere at once, and the titles anew -- texts link the terms
  // they mention by the cards' titles.
  const applyEdit = useCallback(
    (d: EntityDetail) => {
      setDetails((prev) => ({ ...prev, [d.slug]: d }));
      reloadEntities();
    },
    [reloadEntities]
  );
  const openSource = useCallback((d: EntityDetail) => setSourceSlug(d.slug), []);
  const closeSource = useCallback(() => setSourceSlug(null), []);

  const openFromIndex = useCallback(
    (slug: string) => {
      gotoFromCard(null, slug);
      setMode("reader");
    },
    [gotoFromCard, setMode]
  );

  const openFromTrainer = useCallback(
    (slug: string) => {
      gotoFromCard(null, slug);
      setMode("reader");
    },
    [gotoFromCard, setMode]
  );

  const openSourceFromIndex = useCallback(
    (slug: string) => {
      ensureDetail(slug);
      setSourceSlug(slug);
    },
    [ensureDetail]
  );

  const sourceDetail = sourceSlug ? details[sourceSlug] : null;

  return (
    <>
      <div className="topbar">
        <button className="brand-link" onClick={() => setMode("index")}>Seminar KB</button>
        <nav className="top-nav">
          <span className="hint-small" style={{ visibility: mode === "reader" ? "visible" : "hidden" }}>
            тащи карточки за верхнюю плашку
          </span>
          <button aria-selected={mode === "reader"} onClick={() => setMode("reader")}>Дашборд</button>
          <button aria-selected={mode === "index"} onClick={() => setMode("index")}>Указатель</button>
          <button aria-selected={mode === "trainer"} onClick={() => setMode("trainer")}>Тренажёр</button>
          <button aria-selected={mode === "projects"} onClick={() => setMode("projects")}>Статьи</button>
        </nav>
      </div>
      <div className="layout">
        <main className="main">
          {/* All three views stay mounted (just hidden, never unmounted) so
              switching tabs neither loses state (Trainer's queue/index) nor
              drags one view's scroll position onto another -- each pane
              keeps its own native scroll offset and is exactly as you left
              it when you come back. */}
          <div className="main-pane no-scroll" hidden={mode !== "reader"}>
            <Canvas
              nodes={nodes}
              edges={edges}
              details={details}
              allEntities={entities}
              pendingLayout={pendingLayout}
              focus={focus}
              onPlaceMany={placeMany}
              onLayoutDone={layoutDone}
              onResize={setNodeScale}
              onMove={moveNode}
              onClose={closeNode}
              onSetLang={setNodeLang}
              onToggleProof={toggleProof}
              onSetBookmark={setBookmark}
              onGoto={gotoFromCard}
              onOpenSource={openSource}
              onEdited={applyEdit}
              onDelete={deleteCard}
            />
          </div>
          <div className="main-pane" hidden={mode !== "index"}>
            <IndexPage entities={entities} onOpen={openFromIndex} onOpenSource={openSourceFromIndex} />
          </div>
          <div className="main-pane" hidden={mode !== "trainer"}>
            <div className="main-inner trainer-pane">
              <Trainer
                allEntities={entities}
                details={details}
                ensureDetail={ensureDetail}
                onOpenCard={openFromTrainer}
                onOpenBoard={openBoard}
                onSetBookmark={setBookmark}
                request={trainerRequest}
                active={mode === "trainer"}
                onDelete={deleteCard}
                onRestored={restored}
                deletion={deletion}
                onEdited={applyEdit}
              />
            </div>
          </div>
          <div className="main-pane" hidden={mode !== "projects"}>
            <ProjectsPage
              allEntities={entities}
              onOpen={openFromIndex}
              onOpenBoard={openBoard}
              onOpenTrainer={openTrainer}
              onImportCards={() => setImporting({ code: null })}
              route={route}
              active={mode === "projects"}
              onNavigate={navigateProject}
            />
          </div>
        </main>
        {sourceDetail && <SourcePanel detail={sourceDetail} onClose={closeSource} />}
      </div>
      {importing && (
        <ImportCards code={importing.code} entities={entities} onClose={() => setImporting(null)} onAdded={onImported} />
      )}
      {undo && (
        <div className="undo-toast" role="status">
          Карточка удалена ·{" "}
          <button onClick={undoDelete}>Вернуть</button>
        </div>
      )}
    </>
  );
}

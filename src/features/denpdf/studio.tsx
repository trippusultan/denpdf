import { useCallback, useEffect, useRef, useState } from "react";
import {
  Archive,
  ArrowLeft,
  ArrowLeftRight,
  Check,
  ChevronLeft,
  ChevronRight,
  Combine,
  Download,
  Eraser,
  FilePlus,
  FileText,
  Highlighter,
  History,
  Loader2,
  Minimize2,
  MoreHorizontal,
  PenLine,
  RotateCw,
  ScanText,
  Scissors,
  Signature,
  Stamp,
  Trash2,
  Upload,
  AlertTriangle,
} from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { api } from "./api";
import { EngineError, type DocumentRecord, type EngineEvent, type ReadyInfo } from "./types";

type Panel = "split" | "watermark" | "note" | "redact" | "sign" | "history" | "backup" | "menu" | null;

const OP_LABEL: Record<string, string> = {
  merge: "Combined",
  split: "Split",
  rotate: "Rotated",
  reorder: "Reversed",
  compress: "Smaller copy",
  watermark: "Watermark",
  redact: "Covered",
  annotate: "Note",
  ocr: "Searchable",
  sign: "Named",
  seal: "Sealed",
  convert: "Converted",
  compose: "Blank",
};

function formatBytes(n: number) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

function formatWhen(iso?: string | null) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function isPdfFile(file: File) {
  return file.type === "application/pdf" || /\.pdf$/i.test(file.name);
}

function pagesOf(doc: DocumentRecord) {
  return doc.versions?.[0]?.page_count ?? doc.page_count;
}

function sizeOf(doc: DocumentRecord) {
  return doc.versions?.[0]?.byte_size ?? doc.byte_size;
}

function latestVersionId(doc: DocumentRecord) {
  return doc.versions?.[0]?.id;
}

export function Studio() {
  const [docs, setDocs] = useState<DocumentRecord[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [combining, setCombining] = useState(false);
  const [page, setPage] = useState(1);
  const [panel, setPanel] = useState<Panel>(null);
  const [ready, setReady] = useState<ReadyInfo | null>(null);
  const [engineDown, setEngineDown] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [log, setLog] = useState<EngineEvent[]>([]);
  const [invite, setInvite] = useState<Record<string, unknown> | null>(null);
  const [dragDepth, setDragDepth] = useState(0);
  const fileRef = useRef<HTMLInputElement>(null);
  const activeIdRef = useRef<string | null>(null);

  const active = docs.find((d) => d.id === activeId) ?? null;
  const pageCount = active ? Math.max(1, pagesOf(active)) : 1;
  const currentPage = Math.min(page, pageCount);
  activeIdRef.current = activeId;

  const refresh = useCallback(async (keepId?: string | null) => {
    try {
      const [readyInfo, list] = await Promise.all([api.ready(), api.list()]);
      setReady(readyInfo);
      setEngineDown(null);
      let next = list.documents;
      const id = keepId === undefined ? activeIdRef.current : keepId;
      if (id) {
        try {
          const res = await api.get(id);
          next = next.map((d) => (d.id === id ? { ...d, ...res.document } : d));
          if (!next.some((d) => d.id === id)) next = [res.document, ...next];
        } catch {
          /* list is enough */
        }
      }
      setDocs(next);
      const events = await api.events();
      setLog(events.events);
    } catch (err) {
      const message = err instanceof EngineError ? err.message : "Can't reach the PDF engine.";
      setEngineDown(message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    const params = new URLSearchParams(window.location.search);
    const token = params.get("invite");
    if (token) {
      api
        .getInvite(token)
        .then((res) => setInvite(res.invite))
        .catch((err) => toast.error(err.message));
    }
  }, [refresh]);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape" && activeId && !panel && !combining) setActiveId(null);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [activeId, panel, combining]);

  async function run(label: string, work: () => Promise<unknown>, stayOn?: string | null) {
    setBusy(true);
    try {
      await work();
      toast.success(label);
      await refresh(stayOn === undefined ? activeId : stayOn);
    } catch (err) {
      const message = err instanceof EngineError ? err.message : "Something went wrong";
      toast.error(message);
    } finally {
      setBusy(false);
    }
  }

  async function onFiles(files: FileList | File[]) {
    const list = Array.from(files);
    if (!list.length) return;
    await run(
      list.length === 1 ? `Added ${list[0].name}` : `Added ${list.length} files`,
      async () => {
        let last: DocumentRecord | null = null;
        for (const file of list) {
          const res = isPdfFile(file) ? await api.upload(file) : await api.convert(file);
          last = res.document;
        }
        if (last && !combining) {
          setActiveId(last.id);
          setPage(1);
        }
      },
      combining ? null : undefined,
    );
  }

  async function openDoc(id: string) {
    if (combining) {
      setSelected((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]));
      return;
    }
    setActiveId(id);
    setPage(1);
    setPanel(null);
    try {
      const res = await api.get(id);
      setDocs((cur) => cur.map((d) => (d.id === id ? { ...d, ...res.document } : d)));
    } catch {
      /* listed record is enough to open */
    }
  }

  function startCombine() {
    setActiveId(null);
    setCombining(true);
    setSelected(docs.length === 2 ? docs.map((d) => d.id) : []);
  }

  function stopCombine() {
    setCombining(false);
    setSelected([]);
  }

  const dragging = dragDepth > 0;

  return (
    <div
      className="relative min-h-dvh overflow-x-hidden bg-background text-foreground"
      onDragEnter={(e) => {
        e.preventDefault();
        setDragDepth((n) => n + 1);
      }}
      onDragOver={(e) => e.preventDefault()}
      onDragLeave={() => setDragDepth((n) => Math.max(0, n - 1))}
      onDrop={(e) => {
        e.preventDefault();
        setDragDepth(0);
        if (e.dataTransfer.files.length) void onFiles(e.dataTransfer.files);
      }}
    >
      <header className="sticky top-0 z-20 border-b border-border bg-background/90 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-6xl items-center gap-2 px-4">
          {active ? (
            <Button
              variant="ghost"
              size="sm"
              className="-ml-2"
              onClick={() => {
                setActiveId(null);
                setPanel(null);
              }}
            >
              <ArrowLeft className="size-4" />
              Files
            </Button>
          ) : (
            <div className="flex items-baseline gap-2">
              <span className="font-display text-2xl italic tracking-tight">den</span>
              <span className="font-sans text-lg font-semibold tracking-[0.18em]">PDF</span>
            </div>
          )}

          {active && (
            <h1 className="min-w-0 flex-1 truncate text-sm font-medium md:text-base">{active.safe_name}</h1>
          )}

          <div className={cn("ml-auto flex items-center gap-2", active && "shrink-0")}>
            {engineDown && (
              <span className="hidden text-xs text-danger sm:inline">Offline</span>
            )}
            {active ? (
              <Button size="sm" asChild>
                <a href={api.downloadUrl(active.id)}>
                  <Download className="size-4" />
                  <span className="hidden sm:inline">Download</span>
                </a>
              </Button>
            ) : (
              <>
                {docs.length >= 2 && (
                  <Button
                    variant={combining ? "secondary" : "outline"}
                    size="sm"
                    onClick={() => (combining ? stopCombine() : startCombine())}
                  >
                    <Combine className="size-4" />
                    {combining ? "Cancel" : "Combine"}
                  </Button>
                )}
                <Button size="sm" onClick={() => fileRef.current?.click()}>
                  <Upload className="size-4" />
                  Add
                </Button>
                <Button
                  variant="ghost"
                  size="icon"
                  className="size-9"
                  aria-label="More"
                  onClick={() => setPanel("menu")}
                >
                  <MoreHorizontal className="size-5" />
                </Button>
              </>
            )}
            <input
              ref={fileRef}
              type="file"
              accept="application/pdf,.pdf,.doc,.docx,.ppt,.pptx,.xls,.xlsx,.txt,.md,.png,.jpg,.jpeg"
              multiple
              className="hidden"
              onChange={(e) => {
                if (e.target.files) void onFiles(e.target.files);
                e.target.value = "";
              }}
            />
          </div>
        </div>
      </header>

      <main className="desk mx-auto min-h-[calc(100dvh-3.5rem)] max-w-6xl px-4 py-5 md:py-8">
        {engineDown ? (
          <ErrorState message={engineDown} onRetry={() => void refresh()} />
        ) : loading ? (
          <LoadingState />
        ) : active ? (
          <DocumentView
            doc={active}
            page={currentPage}
            pageCount={pageCount}
            busy={busy}
            onPage={setPage}
            onPanel={setPanel}
            onRotate={() =>
              run("Rotated", async () => {
                await api.rotate(active.id, 90);
              })
            }
            onCompress={() =>
              run("Saved a smaller copy", async () => {
                await api.compress(active.id);
              })
            }
          />
        ) : docs.length === 0 ? (
          <EmptyState
            onFiles={onFiles}
            onBlank={() =>
              run(
                "Created a blank PDF",
                async () => {
                  const res = await api.blank("Untitled");
                  setActiveId(res.document.id);
                  setPage(1);
                },
                null,
              )
            }
          />
        ) : (
          <FilesHome
            docs={docs}
            combining={combining}
            selected={selected}
            onOpen={openDoc}
          />
        )}
      </main>

      {combining && !active && docs.length > 0 && (
        <div className="fixed inset-x-0 bottom-0 z-20 border-t border-border bg-card/95 px-4 py-3 safe-bottom backdrop-blur">
          <div className="mx-auto flex max-w-6xl items-center gap-3">
            <p className="flex-1 text-sm text-muted-foreground">
              {selected.length < 2
                ? "Tap files to combine them into one PDF."
                : `${selected.length} files selected`}
            </p>
            <Button
              disabled={selected.length < 2 || busy}
              onClick={() =>
                run(
                  "Combined into one PDF",
                  async () => {
                    const res = await api.merge(selected);
                    stopCombine();
                    setActiveId(res.document.id);
                    setPage(1);
                  },
                  null,
                )
              }
            >
              Combine {selected.length > 1 ? `${selected.length} files` : "files"}
            </Button>
          </div>
        </div>
      )}

      <ToolDialogs
        panel={panel}
        onPanel={setPanel}
        active={active}
        ready={ready}
        log={log}
        busy={busy}
        onClose={() => setPanel(null)}
        onSplit={(ranges) =>
          active &&
          run("Saved those pages", async () => {
            await api.split(active.id, ranges);
            setPanel(null);
          })
        }
        onWatermark={(text) =>
          active &&
          run("Watermark added", async () => {
            await api.watermark(active.id, text);
            setPanel(null);
          })
        }
        onNote={(text) =>
          active &&
          run("Note added", async () => {
            await api.annotate(active.id, [{ page: currentPage - 1, x: 0.08, y: 0.78, text, kind: "note" }]);
            setPanel(null);
          })
        }
        onRedact={() =>
          active &&
          run("Covered a region on page 1", async () => {
            await api.redact(active.id, [{ page: 0, x: 0.1, y: 0.7, w: 0.4, h: 0.08 }]);
            setPanel(null);
          })
        }
        onInvite={(name) =>
          active &&
          run("Name field added", async () => {
            const res = await api.invite(active.id, name);
            await api.addField(active.id, {
              page: 0,
              x: 0.12,
              y: 0.12,
              w: 0.36,
              h: 0.1,
              label: name,
            });
            toast.message("Share this local link", { description: res.invite.invite_path });
            setPanel(null);
          })
        }
        onSeal={() =>
          active &&
          run("Copy locked", async () => {
            await api.seal(active.id);
            setPanel(null);
          })
        }
        onBackup={() =>
          run("Backup downloaded", async () => {
            const res = await api.backup();
            window.location.href = api.backupUrl(res.backup.id);
            setPanel(null);
          })
        }
        onBlank={() =>
          run(
            "Created a blank PDF",
            async () => {
              const res = await api.blank("Untitled");
              setActiveId(res.document.id);
              setPage(1);
              setPanel(null);
            },
            null,
          )
        }
        onReorder={() =>
          active &&
          run("Pages reversed", async () => {
            const order = Array.from({ length: pagesOf(active) }, (_, i) => pagesOf(active) - 1 - i);
            await api.reorder(active.id, order);
            setPanel(null);
          })
        }
        onOcr={() =>
          active &&
          run("Text made searchable", async () => {
            await api.ocr(active.id);
            setPanel(null);
          })
        }
        onDelete={() =>
          active &&
          run(
            "Deleted",
            async () => {
              await api.remove(active.id);
              setActiveId(null);
              setPanel(null);
            },
            null,
          )
        }
      />

      {invite && (
        <ConsentSheet
          invite={invite}
          onClose={() => setInvite(null)}
          onConsent={async (name) => {
            await api.consent(String(invite.token), name);
            toast.success("Name recorded");
            setInvite(null);
            await refresh();
          }}
        />
      )}

      {busy && (
        <div className="pointer-events-none fixed bottom-4 right-4 z-30 flex items-center gap-2 rounded-lg bg-ink px-3 py-2 text-sm text-paper shadow-lg">
          <Loader2 className="size-4 animate-spin" />
          Working…
        </div>
      )}

      {dragging && (
        <div className="pointer-events-none fixed inset-0 z-40 flex items-center justify-center bg-primary/80">
          <div className="rounded-xl bg-card px-8 py-6 text-center shadow-xl">
            <Upload className="mx-auto mb-2 size-8 text-primary" />
            <p className="font-display text-2xl">Drop to add</p>
          </div>
        </div>
      )}
    </div>
  );
}

function LoadingState() {
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-4">
      {Array.from({ length: 8 }).map((_, i) => (
        <Skeleton key={i} className="aspect-[3/4] rounded-xl" />
      ))}
    </div>
  );
}

function ErrorState({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="mx-auto max-w-md rounded-xl bg-card p-8 text-center shadow-[var(--shadow-border)]">
      <AlertTriangle className="mx-auto mb-3 size-8 text-warn" />
      <h2 className="font-display text-2xl">Can't open files right now</h2>
      <p className="mt-2 text-sm text-muted-foreground">{message}</p>
      <Button className="mt-6" onClick={onRetry}>
        Try again
      </Button>
    </div>
  );
}

function EmptyState({
  onFiles,
  onBlank,
}: {
  onFiles: (f: FileList) => void;
  onBlank: () => void;
}) {
  return (
    <label className="mx-auto flex min-h-[70vh] max-w-xl cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed border-border bg-card/90 px-6 py-12 text-center shadow-[var(--shadow-border)]">
      <FilePlus className="mb-4 size-10 text-primary" />
      <h2 className="font-display text-3xl">Add a PDF</h2>
      <p className="mt-2 max-w-sm text-sm text-muted-foreground">
        Drop a file here, or choose one. Word, Excel, and images become PDFs too.
      </p>
      <span className="mt-6 inline-flex h-11 items-center rounded-md bg-primary px-5 text-sm font-medium text-primary-foreground">
        Choose files
      </span>
      <button
        type="button"
        className="mt-4 text-sm text-muted-foreground underline-offset-2 hover:text-foreground hover:underline"
        onClick={(e) => {
          e.preventDefault();
          e.stopPropagation();
          onBlank();
        }}
      >
        or start from a blank page
      </button>
      <input
        type="file"
        accept="application/pdf,.pdf,.doc,.docx,.ppt,.pptx,.xls,.xlsx,.txt,.png,.jpg,.jpeg"
        multiple
        className="hidden"
        onChange={(e) => e.target.files && onFiles(e.target.files)}
      />
    </label>
  );
}

function FilesHome({
  docs,
  combining,
  selected,
  onOpen,
}: {
  docs: DocumentRecord[];
  combining: boolean;
  selected: string[];
  onOpen: (id: string) => void;
}) {
  return (
    <div className={combining ? "pb-24" : undefined}>
      <div className="mb-5 flex items-end justify-between gap-3">
        <div>
          <h1 className="font-display text-3xl tracking-tight">Your files</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {combining ? "Pick the files to combine." : "Tap a file to open it."}
          </p>
        </div>
        <p className="hidden text-sm tabular-nums text-muted-foreground sm:block">
          {docs.length} {docs.length === 1 ? "file" : "files"}
        </p>
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-4">
        {docs.map((doc) => {
          const picked = selected.includes(doc.id);
          return (
            <button
              key={doc.id}
              type="button"
              onClick={() => onOpen(doc.id)}
              className={cn(
                "group relative rounded-xl bg-card p-2 text-left shadow-[var(--shadow-border)] transition-[box-shadow,transform] duration-[var(--motion-quick)] ease-[var(--ease-out)] hover:shadow-[var(--shadow-border-hover)]",
                picked && "ring-2 ring-ring",
              )}
            >
              <div className="overflow-hidden rounded-lg bg-muted">
                <img
                  src={api.pageUrl(doc.id, 1, latestVersionId(doc))}
                  alt=""
                  className="paper-preview aspect-[3/4] w-full object-cover object-top"
                />
              </div>
              <div className="px-1 pb-1 pt-2">
                <h3 className="truncate text-sm font-medium">{doc.safe_name}</h3>
                <p className="mt-0.5 text-xs tabular-nums text-muted-foreground">
                  {pagesOf(doc)} {pagesOf(doc) === 1 ? "page" : "pages"} · {formatBytes(sizeOf(doc))}
                </p>
              </div>
              {combining && (
                <span
                  className={cn(
                    "absolute right-3 top-3 flex size-7 items-center justify-center rounded-full border border-border bg-card shadow-sm",
                    picked && "border-primary bg-primary text-primary-foreground",
                  )}
                >
                  {picked && <Check className="size-4" />}
                </span>
              )}
            </button>
          );
        })}
      </div>
      <p className="mt-8 text-center text-xs text-muted-foreground">Files stay on this device.</p>
    </div>
  );
}

function DocumentView({
  doc,
  page,
  pageCount,
  busy,
  onPage,
  onPanel,
  onRotate,
  onCompress,
}: {
  doc: DocumentRecord;
  page: number;
  pageCount: number;
  busy: boolean;
  onPage: (n: number) => void;
  onPanel: (p: Panel) => void;
  onRotate: () => void;
  onCompress: () => void;
}) {
  const versions = doc.versions || [];
  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-5 pb-8">
      <div className="rounded-xl bg-card p-3 shadow-[var(--shadow-border)] md:p-5">
        <div className="overflow-hidden rounded-lg bg-muted">
          <img
            key={`${latestVersionId(doc) || "orig"}-${page}`}
            src={api.pageUrl(doc.id, page, latestVersionId(doc))}
            alt={`Page ${page} of ${doc.safe_name}`}
            className="paper-preview preview-sheet mx-auto w-full bg-paper object-contain"
          />
        </div>
        <div className="mt-3 flex items-center justify-center gap-3">
          <Button
            variant="ghost"
            size="icon"
            className="size-11"
            disabled={page <= 1}
            aria-label="Previous page"
            onClick={() => onPage(page - 1)}
          >
            <ChevronLeft className="size-5" />
          </Button>
          <p className="w-24 text-center text-sm tabular-nums text-muted-foreground">
            {page} of {pageCount}
          </p>
          <Button
            variant="ghost"
            size="icon"
            className="size-11"
            disabled={page >= pageCount}
            aria-label="Next page"
            onClick={() => onPage(page + 1)}
          >
            <ChevronRight className="size-5" />
          </Button>
        </div>
      </div>

      <div className="flex gap-2 overflow-x-auto no-scrollbar pb-1 md:flex-wrap md:justify-center md:overflow-visible">
          <ActionChip icon={RotateCw} label="Rotate" disabled={busy} onClick={onRotate} />
          <ActionChip icon={Scissors} label="Split" disabled={busy} onClick={() => onPanel("split")} />
          <ActionChip icon={Minimize2} label="Shrink" disabled={busy} onClick={onCompress} />
          <ActionChip icon={Stamp} label="Watermark" disabled={busy} onClick={() => onPanel("watermark")} />
          <ActionChip icon={Highlighter} label="Note" disabled={busy} onClick={() => onPanel("note")} />
          <ActionChip icon={MoreHorizontal} label="More" disabled={busy} onClick={() => onPanel("menu")} />
      </div>

      {versions.length > 0 && (
        <details className="rounded-xl bg-card p-4 shadow-[var(--shadow-border)]">
          <summary className="cursor-pointer text-sm font-medium">Earlier copies</summary>
          <ul className="mt-3 space-y-2">
            {versions.map((v) => (
              <li key={v.id} className="flex items-center justify-between gap-2 text-sm">
                <span className="text-muted-foreground">
                  {OP_LABEL[v.operation] || v.operation} · {formatWhen(v.created_at)}
                </span>
                <a className="text-primary underline-offset-2 hover:underline" href={api.downloadUrl(doc.id, v.id)}>
                  Download
                </a>
              </li>
            ))}
            <li className="flex items-center justify-between gap-2 text-sm">
              <span className="text-muted-foreground">Original · {formatWhen(doc.created_at)}</span>
              <a
                className="text-primary underline-offset-2 hover:underline"
                href={api.downloadUrl(doc.id, undefined, true)}
              >
                Download
              </a>
            </li>
          </ul>
        </details>
      )}
    </div>
  );
}

function ActionChip({
  icon: Icon,
  label,
  onClick,
  disabled,
}: {
  icon: typeof FileText;
  label: string;
  onClick: () => void;
  disabled?: boolean;
}) {
  return (
    <Button variant="outline" className="shrink-0" disabled={disabled} onClick={onClick}>
      <Icon className="size-4" />
      {label}
    </Button>
  );
}

function ToolDialogs({
  panel,
  onPanel,
  active,
  ready,
  log,
  busy,
  onClose,
  onSplit,
  onWatermark,
  onNote,
  onRedact,
  onInvite,
  onSeal,
  onBackup,
  onBlank,
  onReorder,
  onOcr,
  onDelete,
}: {
  panel: Panel;
  onPanel: (p: Panel) => void;
  active: DocumentRecord | null;
  ready: ReadyInfo | null;
  log: EngineEvent[];
  busy: boolean;
  onClose: () => void;
  onSplit: (ranges: string) => void;
  onWatermark: (text: string) => void;
  onNote: (text: string) => void;
  onRedact: () => void;
  onInvite: (name: string) => void;
  onSeal: () => void;
  onBackup: () => void;
  onBlank: () => void;
  onReorder: () => void;
  onOcr: () => void;
  onDelete: () => void;
}) {
  const [ranges, setRanges] = useState("1");
  const [mark, setMark] = useState("");
  const [note, setNote] = useState("");
  const [signer, setSigner] = useState("");

  useEffect(() => {
    if (panel === "split" && active) setRanges(pagesOf(active) > 1 ? `1-${Math.min(2, pagesOf(active))}` : "1");
    if (panel === "watermark") setMark("");
    if (panel === "note") setNote("");
    if (panel === "sign") setSigner("");
  }, [panel, active]);

  return (
    <Dialog open={panel !== null} onOpenChange={(v) => !v && onClose()}>
      <DialogContent>
        {panel === "split" && active && (
          <>
            <DialogHeader>
              <DialogTitle>Keep some pages</DialogTitle>
              <DialogDescription>
                This file has {pagesOf(active)} {pagesOf(active) === 1 ? "page" : "pages"}. Example: 1-3 or 1,4,7
              </DialogDescription>
            </DialogHeader>
            <Label htmlFor="ranges">Pages to keep</Label>
            <Input
              id="ranges"
              className="mt-2"
              value={ranges}
              onChange={(e) => setRanges(e.target.value)}
              placeholder="1-2"
            />
            <Button className="mt-5 w-full" disabled={!ranges.trim() || busy} onClick={() => onSplit(ranges)}>
              Keep these pages
            </Button>
          </>
        )}

        {panel === "watermark" && (
          <>
            <DialogHeader>
              <DialogTitle>Add a watermark</DialogTitle>
              <DialogDescription>Stamped diagonally across every page.</DialogDescription>
            </DialogHeader>
            <Label htmlFor="wm">Text</Label>
            <Input
              id="wm"
              className="mt-2"
              value={mark}
              onChange={(e) => setMark(e.target.value)}
              placeholder="Confidential"
            />
            <Button className="mt-5 w-full" disabled={!mark.trim() || busy} onClick={() => onWatermark(mark.trim())}>
              Add watermark
            </Button>
          </>
        )}

        {panel === "note" && (
          <>
            <DialogHeader>
              <DialogTitle>Add a note</DialogTitle>
              <DialogDescription>Written on the page you are looking at.</DialogDescription>
            </DialogHeader>
            <Label htmlFor="note">Note</Label>
            <Textarea
              id="note"
              className="mt-2"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Please review this page"
            />
            <Button className="mt-5 w-full" disabled={!note.trim() || busy} onClick={() => onNote(note.trim())}>
              Add note
            </Button>
          </>
        )}

        {panel === "redact" && (
          <>
            <DialogHeader>
              <DialogTitle>Cover a region</DialogTitle>
              <DialogDescription>Places a black box on a sample area of page 1. Original stays untouched.</DialogDescription>
            </DialogHeader>
            <Button variant="danger" className="mt-2 w-full" disabled={busy} onClick={onRedact}>
              Cover sample area
            </Button>
          </>
        )}

        {panel === "sign" && (
          <>
            <DialogHeader>
              <DialogTitle>Add your name</DialogTitle>
              <DialogDescription>This writes a name on the file. It is not a legal electronic signature.</DialogDescription>
            </DialogHeader>
            <Label htmlFor="signer">Name</Label>
            <Input
              id="signer"
              className="mt-2"
              value={signer}
              onChange={(e) => setSigner(e.target.value)}
              placeholder="Your name"
            />
            <div className="mt-5 grid gap-2">
              <Button disabled={!signer.trim() || busy} onClick={() => onInvite(signer.trim())}>
                Place name field
              </Button>
              <Button variant="outline" disabled={busy} onClick={onSeal}>
                Lock this copy
              </Button>
            </div>
          </>
        )}

        {panel === "history" && <HistoryBody log={log} />}

        {panel === "backup" && (
          <>
            <DialogHeader>
              <DialogTitle>Download a backup</DialogTitle>
              <DialogDescription>A zip of every file on this device. Keep it somewhere you control.</DialogDescription>
            </DialogHeader>
            <Button className="mt-2 w-full" disabled={busy} onClick={onBackup}>
              <Archive className="size-4" />
              Download backup
            </Button>
          </>
        )}

        {panel === "menu" && !active && (
          <>
            <DialogHeader>
              <DialogTitle>More</DialogTitle>
              <DialogDescription>Extra tools for your library.</DialogDescription>
            </DialogHeader>
            <div className="grid gap-2">
              <Button variant="outline" className="w-full justify-start" onClick={onBlank}>
                <FilePlus className="size-4" />
                New blank PDF
              </Button>
              <Button variant="outline" className="w-full justify-start" onClick={() => onPanel("history")}>
                <History className="size-4" />
                Activity
              </Button>
              <Button variant="outline" className="w-full justify-start" onClick={() => onPanel("backup")}>
                <Archive className="size-4" />
                Download backup
              </Button>
            </div>
          </>
        )}

        {panel === "menu" && active && (
          <>
            <DialogHeader>
              <DialogTitle>More</DialogTitle>
              <DialogDescription>Less common actions for this file.</DialogDescription>
            </DialogHeader>
            <div className="grid gap-2">
              <Button variant="outline" className="w-full justify-start" disabled={busy} onClick={() => onPanel("redact")}>
                <Eraser className="size-4" />
                Cover a region
              </Button>
              <Button variant="outline" className="w-full justify-start" disabled={busy} onClick={onReorder}>
                <ArrowLeftRight className="size-4" />
                Reverse page order
              </Button>
              <Button variant="outline" className="w-full justify-start" disabled={busy} onClick={onOcr}>
                <ScanText className="size-4" />
                Make text searchable
              </Button>
              {!ready?.tesseract && (
                <p className="px-1 text-xs text-muted-foreground">Uses any text already in the file if OCR is not installed.</p>
              )}
              <Button variant="outline" className="w-full justify-start" disabled={busy} onClick={() => onPanel("sign")}>
                <Signature className="size-4" />
                Add your name
              </Button>
              <Button variant="danger" className="w-full justify-start" disabled={busy} onClick={onDelete}>
                <Trash2 className="size-4" />
                Delete
              </Button>
            </div>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}

function HistoryBody({ log }: { log: EngineEvent[] }) {
  if (!log.length) {
    return (
      <>
        <DialogHeader>
          <DialogTitle>Activity</DialogTitle>
          <DialogDescription>Nothing yet. Actions you take will show up here.</DialogDescription>
        </DialogHeader>
      </>
    );
  }
  return (
    <>
      <DialogHeader>
        <DialogTitle>Activity</DialogTitle>
        <DialogDescription>Recent changes on this device.</DialogDescription>
      </DialogHeader>
      <ul className="max-h-72 space-y-2 overflow-y-auto">
        {log.slice(0, 40).map((row) => (
          <li key={row.id} className="flex items-baseline justify-between gap-3 border-b border-border py-2 text-sm last:border-0">
            <span className="capitalize">{row.action.replace(/-/g, " ")}</span>
            <span className="shrink-0 tabular-nums text-xs text-muted-foreground">{formatWhen(row.at)}</span>
          </li>
        ))}
      </ul>
    </>
  );
}

function ConsentSheet({
  invite,
  onClose,
  onConsent,
}: {
  invite: Record<string, unknown>;
  onClose: () => void;
  onConsent: (name: string) => Promise<void>;
}) {
  const [name, setName] = useState(String(invite.name || ""));
  const [agreed, setAgreed] = useState(false);
  const [busy, setBusy] = useState(false);
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-ink/40 p-4 md:items-center">
      <div className="w-full max-w-md rounded-xl border border-border bg-card p-6 shadow-xl">
        <h2 className="font-display text-2xl">Add your name</h2>
        <p className="mt-2 text-sm text-muted-foreground">
          {String(invite.consent_copy || "This writes a name on the file. It is not a legal signature.")}
        </p>
        <div className="mt-4 space-y-2">
          <Label htmlFor="typed">Your name</Label>
          <Input id="typed" value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <label className="mt-4 flex items-start gap-3 text-sm">
          <Checkbox checked={agreed} onCheckedChange={(v) => setAgreed(Boolean(v))} />
          <span>I understand this is just a name on the file.</span>
        </label>
        <div className="mt-6 flex gap-2">
          <Button
            disabled={!agreed || !name || busy}
            onClick={async () => {
              setBusy(true);
              try {
                await onConsent(name);
              } finally {
                setBusy(false);
              }
            }}
          >
            <PenLine className="size-4" />
            Save
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </div>
    </div>
  );
}

import { ShieldAlert, Trash2, Upload } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { Button, Card, Empty, ErrorBanner, Loading, PageHeader, StatTile, Status, Table, Unavailable, humanise } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { api, getUser } from "../services/api";
import type { KnowledgeDocument, SearchHit } from "../types";

export function Knowledge() {
  const user = getUser();
  const documents = usePoll(() => api.get<KnowledgeDocument[]>("/knowledge/documents"), null);
  const stats = usePoll(() => api.get<{ documents: number; chunks: number; vectors: number; quarantined: number }>("/knowledge/stats"), null);
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [license, setLicense] = useState("project-authored");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const file = useRef<HTMLInputElement>(null);

  async function search(event: FormEvent) {
    event.preventDefault();
    setSearching(true);
    setError(null);
    try {
      setHits(await api.post<SearchHit[]>("/knowledge/search", { query, k: 5 }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search failed");
    } finally {
      setSearching(false);
    }
  }

  async function upload(event: FormEvent) {
    event.preventDefault();
    const chosen = file.current?.files?.[0];
    if (!chosen) return;
    const form = new FormData();
    form.append("file", chosen);
    form.append("license", license);
    setUploading(true);
    setError(null);
    setNotice(null);
    try {
      const document = await api.post<KnowledgeDocument>("/knowledge/documents", form);
      setNotice(document.status === "quarantined" ? `"${document.title}" was quarantined and will not be retrieved: ${document.quarantine_reason}` : `"${document.title}" added, ${document.chunks} chunks.`);
      if (file.current) file.current.value = "";
      await Promise.all([documents.refresh(), stats.refresh()]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  }

  async function remove(document: KnowledgeDocument) {
    if (!window.confirm(`Delete "${document.title}" from the knowledge base?`)) return;
    try {
      await api.del(`/knowledge/documents/${document.id}`);
      await Promise.all([documents.refresh(), stats.refresh()]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    }
  }

  return (
    <>
      <PageHeader title="Knowledge base" subtitle="Documents the AI can retrieve and cite" />
      <ErrorBanner message={error || documents.error} />
      {notice && <div role="status" className="mb-4 flex items-start gap-2 rounded-md border border-line bg-raised px-3 py-2 text-sm"><ShieldAlert size={16} className="mt-0.5 shrink-0" aria-hidden />{notice}</div>}
      <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile label="Documents" value={stats.data?.documents ?? "—"} />
        <StatTile label="Chunks" value={stats.data?.chunks ?? "—"} />
        <StatTile label="Vectors" value={stats.data?.vectors ?? "—"} hint="MiniLM on ONNX Runtime, in FAISS" />
        <StatTile label="Quarantined" value={stats.data?.quarantined ?? "—"} hint="Never retrieved" />
      </div>

      <div className="mb-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card title="Try a search">
          <form onSubmit={search} className="mb-3 flex gap-2">
            <input aria-label="Search query" required minLength={2} placeholder="e.g. container killed exit code 137" className="min-w-0 flex-1" value={query} onChange={(e) => setQuery(e.target.value)} />
            <Button type="submit" busy={searching}>Search</Button>
          </form>
          {hits && (hits.length ? (
            <ol className="space-y-2">
              {hits.map((hit) => (
                <li key={hit.chunk_id} className="rounded-md border border-line p-2">
                  <div className="flex flex-wrap justify-between gap-2 text-sm"><span className="font-medium">{hit.title}{hit.heading ? ` › ${hit.heading}` : ""}</span><span className="tabular text-xs text-muted">similarity {hit.score}</span></div>
                  <p className="mt-1 line-clamp-3 text-xs text-ink2">{hit.text}</p>
                  <p className="mt-1 text-xs text-muted">{hit.source}</p>
                </li>
              ))}
            </ol>
          ) : <Empty>Nothing relevant found. The search returns nothing rather than a poor match.</Empty>)}
        </Card>
        <Card title="Add a document">
          {user?.role === "viewer" ? <p className="text-ink2">Engineers and admins can add documents.</p> : (
            <form onSubmit={upload} className="space-y-3">
              <label className="block"><span className="mb-1 block text-xs font-medium text-ink2">File (.md or .txt, up to 512 KB)</span><input ref={file} type="file" accept=".md,.txt" required className="w-full" /></label>
              <label className="block"><span className="mb-1 block text-xs font-medium text-ink2">Licence of this content</span><input required maxLength={64} value={license} onChange={(e) => setLicense(e.target.value)} className="w-full" /></label>
              <Button type="submit" variant="primary" busy={uploading}><Upload size={14} aria-hidden /> Upload</Button>
              <p className="text-xs text-muted">Text that looks like instructions to the AI is quarantined, not indexed.</p>
            </form>
          )}
        </Card>
      </div>

      <Card title="Documents">
        {documents.loading && !documents.data ? <Loading /> : documents.data?.length ? (
          <Table headers={["Title", "Kind", "Chunks", "Licence", "Status", ""]}>
            {documents.data.map((document) => (
              <tr key={document.id}>
                <td><div className="font-medium">{document.title}</div><div className="text-xs text-muted">{document.source}</div>{document.quarantine_reason && <div className="text-xs text-critical">{document.quarantine_reason}</div>}</td>
                <td className="text-ink2">{humanise(document.kind)}</td>
                <td className="tabular">{document.chunks}</td>
                <td className="text-ink2">{document.license}</td>
                <td><Status tone={document.status === "active" ? "good" : "critical"} label={document.status} /></td>
                <td>{user?.role === "admin" && <button type="button" aria-label={`Delete ${document.title}`} className="text-ink2 hover:text-critical" onClick={() => remove(document)}><Trash2 size={15} /></button>}</td>
              </tr>
            ))}
          </Table>
        ) : documents.error ? <Unavailable /> : <Empty>No documents yet.</Empty>}
      </Card>
    </>
  );
}

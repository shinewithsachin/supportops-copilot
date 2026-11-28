import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { formatDate } from "../lib/format";
import type { KnowledgeDocument, SearchHit } from "../lib/types";

export function Knowledge() {
  const { me } = useAuth();
  const queryClient = useQueryClient();
  const canEdit = me?.role === "owner" || me?.role === "admin";
  const docs = useQuery({ queryKey: ["documents"], queryFn: () => api.get<KnowledgeDocument[]>("/documents") });
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["documents"] });

  const [mode, setMode] = useState<"text" | "file">("text");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [query, setQuery] = useState("");

  const addDoc = useMutation({
    mutationFn: () => {
      if (mode === "file" && file) {
        const form = new FormData();
        form.append("file", file);
        if (title) form.append("title", title);
        return api.upload<KnowledgeDocument>("/documents/upload", form);
      }
      return api.post<KnowledgeDocument>("/documents/text", { title, content });
    },
    onSuccess: () => {
      setTitle("");
      setContent("");
      setFile(null);
      refresh();
    },
  });
  const remove = useMutation({ mutationFn: (id: string) => api.del(`/documents/${id}`), onSuccess: refresh });
  const reindex = useMutation({ mutationFn: () => api.post("/documents/reindex"), onSuccess: refresh });
  const search = useMutation({ mutationFn: (q: string) => api.post<SearchHit[]>("/documents/search", { query: q, k: 4 }) });

  function onAdd(e: FormEvent) {
    e.preventDefault();
    addDoc.mutate();
  }

  function onSearch(e: FormEvent) {
    e.preventDefault();
    if (query.trim().length >= 2) search.mutate(query.trim());
  }

  return (
    <div className="stack" style={{ gap: 16 }}>
      <div className="page-head">
        <div>
          <h1>Knowledge base</h1>
          <p>Policies, FAQs and care guides the agent answers from. Documents are split into chunks, embedded and searched with hybrid (vector + keyword) retrieval.</p>
        </div>
        {canEdit && (
          <button className="btn" onClick={() => reindex.mutate()} disabled={reindex.isPending} title="Re-embed all documents after changing the embeddings provider">
            {reindex.isPending ? "Re-indexing..." : "Re-index all"}
          </button>
        )}
      </div>

      <div className="grid grid-2">
        {canEdit && (
          <form className="card stack" onSubmit={onAdd}>
            <div className="card-head" style={{ marginBottom: 0 }}>
              <h2>Add a document</h2>
              <div className="tabs">
                <button type="button" className={`tab ${mode === "text" ? "active" : ""}`} onClick={() => setMode("text")}>
                  Paste text
                </button>
                <button type="button" className={`tab ${mode === "file" ? "active" : ""}`} onClick={() => setMode("file")}>
                  Upload file
                </button>
              </div>
            </div>
            <label className="field">
              Title {mode === "file" && <span className="muted">(optional)</span>}
              <input className="input" value={title} onChange={(e) => setTitle(e.target.value)} required={mode === "text"} placeholder="e.g. Shipping Policy" />
            </label>
            {mode === "text" ? (
              <label className="field">
                Content
                <textarea className="textarea" value={content} onChange={(e) => setContent(e.target.value)} required minLength={10} placeholder="Paste the policy or FAQ text. Markdown headings (##) help chunking." />
              </label>
            ) : (
              <label className="field">
                File (.md, .txt or .pdf, up to 5 MB)
                <input className="input" type="file" accept=".md,.markdown,.txt,.pdf" onChange={(e) => setFile(e.target.files?.[0] ?? null)} required />
              </label>
            )}
            {addDoc.isError && <div className="error">{(addDoc.error as Error).message}</div>}
            <button className="btn btn-primary" disabled={addDoc.isPending}>
              {addDoc.isPending ? "Embedding..." : "Add to knowledge base"}
            </button>
          </form>
        )}

        <form className="card stack" onSubmit={onSearch}>
          <h2>Test retrieval</h2>
          <p className="small muted" style={{ margin: 0 }}>
            See exactly which chunks the agent would read for a question, and whether they came from vector or keyword search.
          </p>
          <div className="row" style={{ flexWrap: "nowrap" }}>
            <input className="input" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="e.g. can I use the handi on induction?" />
            <button className="btn">Search</button>
          </div>
          {search.data?.map((hit, i) => (
            <div key={i} className="card" style={{ padding: 12, boxShadow: "none" }}>
              <div className="row small" style={{ justifyContent: "space-between" }}>
                <strong>{hit.title}</strong>
                <span className="muted">
                  RRF {hit.score.toFixed(4)} · vector #{hit.vector_rank ?? "-"} · keyword #{hit.keyword_rank ?? "-"}
                </span>
              </div>
              <div className="small" style={{ whiteSpace: "pre-wrap", marginTop: 6 }}>
                {hit.content.length > 400 ? `${hit.content.slice(0, 400)}...` : hit.content}
              </div>
            </div>
          ))}
          {search.data?.length === 0 && <div className="small muted">No matching chunks.</div>}
        </form>
      </div>

      <div className="card table-wrap">
        <div className="card-head">
          <h2>Documents ({docs.data?.length ?? 0})</h2>
        </div>
        <table className="table">
          <thead>
            <tr>
              <th>Title</th>
              <th>Source</th>
              <th>Chunks</th>
              <th>Embedding model</th>
              <th>Added</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {docs.data?.map((d) => (
              <tr key={d.id}>
                <td>{d.title}</td>
                <td>
                  <span className="chip">{d.source}</span>
                </td>
                <td>{d.chunk_count}</td>
                <td className="mono">{d.embedding_model}</td>
                <td className="muted small">{formatDate(d.created_at)}</td>
                <td>
                  {canEdit && (
                    <button
                      className="btn btn-sm btn-danger"
                      onClick={() => {
                        if (window.confirm(`Delete "${d.title}"?`)) remove.mutate(d.id);
                      }}
                    >
                      Delete
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {docs.data?.length === 0 && <div className="empty">No documents yet. Add your policies and FAQs above.</div>}
      </div>
    </div>
  );
}

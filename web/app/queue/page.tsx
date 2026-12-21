"use client";

import { useState } from "react";
import Link from "next/link";
import { AuthoredIntake } from "@/components/authored-intake";
import { LessonEditor } from "@/components/lesson-editor";
import { AppShell } from "@/components/app-shell";
import { Loading, Notice, PageHeader, postJson, useApi } from "@/components/ui";
import type { EpisodeAngle } from "@/app/api/ideation/route";

type Book = { id: string; title: string; author: string; category: string; status: string; editorial_notes?: string; requires_disclaimer?: boolean; parts_done?: number; [key: string]: unknown };
type QueueResponse = { books: { queue?: Book[]; [key: string]: unknown } | null; lessons: unknown;
  queueRevision?: string; lessonsRevision?: string; promotionReview?: unknown };

export default function QueuePage() {
  const { data, error, loading, refresh } = useApi<QueueResponse>("/api/drive?action=queue");
  const [notice, setNotice] = useState("");
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState({ title: "", author: "", category: "", editorial_notes: "", requires_disclaimer: false });
  const [lessonsText, setLessonsText] = useState<string | null>(null);
  const [editingId, setEditingId] = useState("");
  const [editDraft, setEditDraft] = useState({ title: "", author: "", category: "", editorial_notes: "" });
  const [ideating, setIdeating] = useState(false);
  const [ideas, setIdeas] = useState<{ input: string; model: string; angles: EpisodeAngle[] } | null>(null);
  const queue = data?.books?.queue || [];
  const brief = { title: draft.title, author: draft.author, category: draft.category, brief: draft.editorial_notes };
  const briefKey = JSON.stringify(brief);
  const currentIdeas = ideas?.input === briefKey ? ideas : null;

  async function saveQueue(next: Book[]) {
    if (!data?.books) return;
    setBusy(true); setNotice(""); setFailed(false);
    try { await postJson("/api/drive", { action: "saveQueue", queueRevision: data.queueRevision, books: { ...data.books, queue: next } }); await refresh(); setNotice("Book queue saved to Drive."); return true; }
    catch (cause) { setFailed(true); setNotice(cause instanceof Error ? cause.message : "Could not save queue"); return false; }
    finally { setBusy(false); }
  }
  async function saveLessons() {
    setBusy(true); setNotice(""); setFailed(false);
    try {
      const lessons = JSON.parse(lessonsText ?? JSON.stringify(data?.lessons ?? [], null, 2));
      await postJson("/api/drive", { action: "saveLessons", lessons, ...(data?.lessonsRevision ? { revision: data.lessonsRevision } : {}) }); await refresh(); setLessonsText(null); setNotice("Editorial lessons saved to Drive.");
    } catch (cause) { setFailed(true); setNotice(cause instanceof Error ? cause.message : "Lessons must be valid JSON"); }
    finally { setBusy(false); }
  }
  function move(index: number, offset: number) {
    if (index + offset < 0 || index + offset >= queue.length) return;
    const updated = [...queue]; [updated[index], updated[index + offset]] = [updated[index + offset], updated[index]];
    void saveQueue(updated);
  }
  async function addBook(event: React.FormEvent) {
    event.preventDefault();
    const id = `book_${Date.now().toString(36)}`;
    if (await saveQueue([...queue, { ...draft, id, status: "pending", parts_total: 1, parts_done: 0 }])) {
      setDraft({ title: "", author: "", category: "", editorial_notes: "", requires_disclaimer: false });
    }
  }
  async function generateIdeas() {
    setIdeating(true); setNotice(""); setFailed(false);
    try {
      const result = await postJson("/api/ideation", brief) as { model: string; angles: EpisodeAngle[] };
      setIdeas({ input: briefKey, ...result });
    } catch (cause) {
      setFailed(true); setNotice(cause instanceof Error ? cause.message : "Could not generate ideas.");
    } finally { setIdeating(false); }
  }
  function copyAngleToNotes(angle: EpisodeAngle) {
    const picked = [`Angle — ${angle.title}`, `Hook — ${angle.hook}`, `Beats — ${angle.beats.join(" / ")}`,
      `Verify — ${angle.researchQuestions.join(" / ")}`].join("\n");
    setDraft({ ...draft, editorial_notes: [draft.editorial_notes.trim(), picked].filter(Boolean).join("\n\n") });
  }

  return <AppShell>
    <PageHeader eyebrow="PIPELINE INPUTS" title="Content queue & lessons" detail="Prioritize book narration and authored episodes, and manage editorial rules." />
    {notice && <Notice tone={failed ? "error" : "success"}>{notice}</Notice>}
    {loading ? <Loading rows={4} /> : error ? <Notice tone="error">{error}</Notice> : <>
      <section className="section-block">
        <div className="section-heading"><div><div className="eyebrow">BOOKS.JSON · QUEUE</div><h2>Production priority</h2></div><span className="count-chip">{queue.length} entries</span></div>
        {!data?.books ? <Notice tone="error">books.json was not found. Run M0 to initialize Drive state.</Notice> :
          <div className="queue-list">{queue.map((book, index) => <article className="queue-row panel" key={book.id}>
            <span className="queue-rank">{String(index + 1).padStart(2, "0")}</span>
            <div className="queue-book">{editingId === book.id ? <>
              <input aria-label="Book title" value={editDraft.title} onChange={(event) => setEditDraft({ ...editDraft, title: event.target.value })} />
              <input aria-label="Book author" value={editDraft.author} onChange={(event) => setEditDraft({ ...editDraft, author: event.target.value })} />
              <input aria-label="Book category" value={editDraft.category} onChange={(event) => setEditDraft({ ...editDraft, category: event.target.value })} />
              <input aria-label="Editorial notes" value={editDraft.editorial_notes} onChange={(event) => setEditDraft({ ...editDraft, editorial_notes: event.target.value })} />
            </> : <><b>{book.title}</b><small>{book.author} · {book.category}</small>{book.editorial_notes && <p>{book.editorial_notes}</p>}
              {book.status === "pending" && !busy && (book.parts_done ?? 0) < Number(book.parts_total ?? 1) &&
                <Link className="text-link small" href={`/commands?m1_episode=${encodeURIComponent(`ep_${book.id}_p${(book.parts_done ?? 0) + 1}`)}`}>Select for M1 →</Link>}
            </>}</div>
            {editingId === book.id ? <button className="button secondary compact" disabled={busy} onClick={() => {
              const next = [...queue]; next[index] = { ...book, ...editDraft }; void saveQueue(next).then((saved) => { if (saved) setEditingId(""); });
            }}>Save</button> : <button className="icon-button" aria-label="Edit book" disabled={busy} onClick={() => {
              setEditingId(book.id); setEditDraft({ title: book.title, author: book.author, category: book.category, editorial_notes: book.editorial_notes || "" });
            }}>✎</button>}
            <select className="status-select" disabled={busy} value={book.status || "pending"} onChange={(event) => {
              const next = [...queue]; next[index] = { ...book, status: event.target.value }; void saveQueue(next);
            }}><option value="pending">Pending</option><option value="skipped">Skipped</option><option value="buffered">Buffered</option><option value="published">Published</option></select>
            <button aria-label="Move up" className="icon-button" disabled={index === 0 || busy} onClick={() => move(index, -1)}>↑</button>
            <button aria-label="Move down" className="icon-button" disabled={index === queue.length - 1 || busy} onClick={() => move(index, 1)}>↓</button>
          </article>)}</div>}
      </section>
      <section className="section-block"><AuthoredIntake onSave={refresh} /></section>
      <section className="two-column section-block">
        <form className="panel form-panel" onSubmit={addBook}>
          <div className="eyebrow">ADD TO THE PIPELINE</div><h2>New book</h2>
          <label className="field-label">Title<input required value={draft.title} onChange={(event) => setDraft({ ...draft, title: event.target.value })} /></label>
          <label className="field-label">Author<input required value={draft.author} onChange={(event) => setDraft({ ...draft, author: event.target.value })} /></label>
          <label className="field-label">Category<input required value={draft.category} onChange={(event) => setDraft({ ...draft, category: event.target.value })} /></label>
          <label className="field-label">Editorial notes or episode brief<textarea rows={3} value={draft.editorial_notes} onChange={(event) => setDraft({ ...draft, editorial_notes: event.target.value })} /></label>
          <label className="check-field"><input type="checkbox" checked={draft.requires_disclaimer} onChange={(event) => setDraft({ ...draft, requires_disclaimer: event.target.checked })} /> Requires disclaimer</label>
          <button className="button primary" disabled={busy || !data?.books}>Add book</button>
          <button type="button" className="button secondary" disabled={ideating || !!currentIdeas || (!brief.title.trim() && !brief.brief.trim())}
            onClick={() => void generateIdeas()}>{ideating ? "Developing ideas…" : "Generate episode ideas"}</button>
          {currentIdeas && <section aria-label="Episode ideas">
            <h3>Episode ideas</h3><p className="muted small">{currentIdeas.model}</p>
            {currentIdeas.angles.map((angle, index) => <div className="finding" key={index}>
              <b>{angle.title}</b><span>{angle.hook}</span><p>{angle.audiencePayoff}</p>
              <ol>{angle.beats.map((beat, i) => <li key={i}>{beat}</li>)}</ol>
              <b>Research to verify</b><ul>{angle.researchQuestions.map((question, i) => <li key={i}>{question}</li>)}</ul>
              <button type="button" className="button secondary compact" onClick={() => copyAngleToNotes(angle)}>Use in notes</button>
            </div>)}
          </section>}
        </form>
        <div className="panel form-panel">
          <div className="eyebrow">PERSISTENT LEARNING</div><h2>Editorial lessons</h2>
          {data?.lessonsRevision && lessonsText === null && <LessonEditor lessons={data.lessons} revision={data.lessonsRevision}
            review={data.promotionReview} refresh={refresh} />}
          <p className="muted small">Only approved lessons matching the format and language guide new drafts. Editing approved text requires fresh approval.</p>
          <textarea className="json-editor" spellCheck={false} rows={17} value={lessonsText ?? JSON.stringify(data?.lessons ?? [], null, 2)} onChange={(event) => setLessonsText(event.target.value)} />
          <button className="button secondary" disabled={busy} onClick={() => void saveLessons()}>Save lessons</button>
        </div>
      </section>
    </>}
  </AppShell>;
}

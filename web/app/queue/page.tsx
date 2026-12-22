"use client";

import { useState } from "react";
import Link from "next/link";
import { AuthoredIntake } from "@/components/authored-intake";
import { LessonEditor } from "@/components/lesson-editor";
import { AppShell } from "@/components/app-shell";
import { Loading, Notice, PageHeader, postJson, TabList, TabPanel, useApi, useTabs } from "@/components/ui";
import { presets } from "@/lib/channel-profile";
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

  const pending = queue.filter((book) => book.status === "pending").length;
  const tabItems = [
    { id: "queue", label: "Queue", badge: queue.length },
    { id: "episode", label: "Add episode" },
    { id: "book", label: "Add book" },
    { id: "lessons", label: "Editorial lessons" },
  ];
  const tabs = useTabs(tabItems);
  function chips(book: Book) {
    const submission = (book.content_submission || {}) as { preset?: string; input_kind?: string;
      story_profile?: { series_id?: string; episode_number?: number; genre?: string } };
    const story = submission.story_profile;
    return <span className="chip-row">
      <span className="chip">{submission.preset ? (presets as Record<string, string>)[submission.preset] || submission.preset : "Book"}</span>
      {submission.input_kind === "brief" && <span className="chip">Brief</span>}
      {story?.genre && <span className="chip accent">{story.genre.replaceAll("_", " ")}</span>}
      {story?.series_id && <span className="chip accent">{story.series_id}{story.episode_number ? ` · E${story.episode_number}` : ""}</span>}
      {Number(book.parts_total ?? 1) > 1 && <span className="chip">Part {(book.parts_done ?? 0) + 1}/{String(book.parts_total)}</span>}
    </span>;
  }

  return <AppShell>
    <PageHeader eyebrow="PIPELINE INPUTS" title="Content queue" detail="Prioritize what M1 drafts next, add authored episodes or books, and manage editorial lessons." />
    {notice && <Notice tone={failed ? "error" : "success"}>{notice}</Notice>}
    {loading ? <Loading rows={4} /> : error ? <Notice tone="error">{error}</Notice> : <>
      <TabList items={tabItems} tabs={tabs} label="Content queue sections" />
      <TabPanel id="queue" tabs={tabs}>
        <div className="section-heading"><div><div className="eyebrow">BOOKS.JSON · QUEUE</div><h2>Production priority</h2></div>
          <span className="count-chip">{pending} pending · {queue.length} total</span></div>
        {!data?.books ? <Notice tone="error">books.json was not found. Run M0 to initialize Drive state.</Notice> :
          !queue.length ? <div className="empty-state panel">The queue is empty. Add an episode or a book to get started.</div> :
          <div className="queue-list">{queue.map((book, index) => <article className="queue-row panel" key={book.id}>
            <span className="queue-rank">{String(index + 1).padStart(2, "0")}</span>
            <div className="queue-book">{editingId === book.id ? <div className="queue-edit">
              <input aria-label="Book title" value={editDraft.title} onChange={(event) => setEditDraft({ ...editDraft, title: event.target.value })} />
              <input aria-label="Book author" value={editDraft.author} onChange={(event) => setEditDraft({ ...editDraft, author: event.target.value })} />
              <input aria-label="Book category" value={editDraft.category} onChange={(event) => setEditDraft({ ...editDraft, category: event.target.value })} />
              <input aria-label="Editorial notes" value={editDraft.editorial_notes} onChange={(event) => setEditDraft({ ...editDraft, editorial_notes: event.target.value })} />
            </div> : <><b>{book.title}</b><small>{book.author} · {book.category}</small>{chips(book)}{book.editorial_notes && <p>{book.editorial_notes}</p>}
              {book.status === "pending" && !busy && (book.parts_done ?? 0) < Number(book.parts_total ?? 1) &&
                <Link className="text-link small" href={`/commands?m1_episode=${encodeURIComponent(`ep_${book.id}_p${(book.parts_done ?? 0) + 1}`)}`}>Select for M1 →</Link>}
            </>}</div>
            <div className="queue-actions">
              {editingId === book.id ? <>
                <button className="button primary compact" disabled={busy} onClick={() => {
                  const next = [...queue]; next[index] = { ...book, ...editDraft }; void saveQueue(next).then((saved) => { if (saved) setEditingId(""); });
                }}>Save</button>
                <button className="button secondary compact" disabled={busy} onClick={() => setEditingId("")}>Cancel</button>
              </> : <button className="icon-button" aria-label={`Edit ${book.title}`} title="Edit" disabled={busy} onClick={() => {
                setEditingId(book.id); setEditDraft({ title: book.title, author: book.author, category: book.category, editorial_notes: book.editorial_notes || "" });
              }}>✎</button>}
              <select className="status-select" aria-label={`Status of ${book.title}`} disabled={busy} value={book.status || "pending"} onChange={(event) => {
                const next = [...queue]; next[index] = { ...book, status: event.target.value }; void saveQueue(next);
              }}><option value="pending">Pending</option><option value="skipped">Skipped</option><option value="buffered">Buffered</option><option value="published">Published</option></select>
              <button aria-label="Move up" title="Move up" className="icon-button" disabled={index === 0 || busy} onClick={() => move(index, -1)}>↑</button>
              <button aria-label="Move down" title="Move down" className="icon-button" disabled={index === queue.length - 1 || busy} onClick={() => move(index, 1)}>↓</button>
            </div>
          </article>)}</div>}
      </TabPanel>
      <TabPanel id="episode" tabs={tabs}><AuthoredIntake onSave={refresh} /></TabPanel>
      <TabPanel id="book" tabs={tabs}>
        <form className="panel form-panel" onSubmit={addBook}>
          <div className="panel-heading"><div><div className="eyebrow">BOOK NARRATION</div><h2>New book</h2>
            <p>M1 ranks books by story, audience fit and available sources, then writes a story-led episode.</p></div></div>
          <div className="field-grid three">
            <label className="field-label">Title<input required value={draft.title} onChange={(event) => setDraft({ ...draft, title: event.target.value })} /></label>
            <label className="field-label">Author<input required value={draft.author} onChange={(event) => setDraft({ ...draft, author: event.target.value })} /></label>
            <label className="field-label">Category<input required value={draft.category} onChange={(event) => setDraft({ ...draft, category: event.target.value })} /></label>
          </div>
          <label className="field-label">Editorial notes or episode brief<textarea rows={3} value={draft.editorial_notes} onChange={(event) => setDraft({ ...draft, editorial_notes: event.target.value })} /></label>
          <label className="check-field"><input type="checkbox" checked={draft.requires_disclaimer} onChange={(event) => setDraft({ ...draft, requires_disclaimer: event.target.checked })} /> Requires disclaimer</label>
          <div className="form-actions">
            <button className="button primary" disabled={busy || !data?.books}>Add book</button>
            <button type="button" className="button secondary" disabled={ideating || !!currentIdeas || (!brief.title.trim() && !brief.brief.trim())}
              onClick={() => void generateIdeas()}>{ideating ? "Developing ideas…" : "Generate episode ideas"}</button>
          </div>
          {currentIdeas && <section className="form-panel" aria-label="Episode ideas">
            <h3>Episode ideas</h3><p className="muted small">{currentIdeas.model}</p>
            {currentIdeas.angles.map((angle, index) => <div className="finding" key={index}>
              <b>{angle.title}</b><span>{angle.hook}</span><p>{angle.audiencePayoff}</p>
              <ol>{angle.beats.map((beat, i) => <li key={i}>{beat}</li>)}</ol>
              <b>Research to verify</b><ul>{angle.researchQuestions.map((question, i) => <li key={i}>{question}</li>)}</ul>
              <button type="button" className="button secondary compact" onClick={() => copyAngleToNotes(angle)}>Use in notes</button>
            </div>)}
          </section>}
        </form>
      </TabPanel>
      <TabPanel id="lessons" tabs={tabs}>
        <div className="panel form-panel">
          <div className="panel-heading"><div><div className="eyebrow">PERSISTENT LEARNING</div><h2>Editorial lessons</h2>
            <p>Only approved lessons matching the format, language and genre guide new drafts. Editing approved text requires fresh approval.</p></div></div>
          {data?.lessonsRevision && lessonsText === null && <LessonEditor lessons={data.lessons} revision={data.lessonsRevision}
            review={data.promotionReview} refresh={refresh} />}
          <details open={lessonsText !== null}>
            <summary>Advanced · edit lessons JSON</summary>
            <textarea className="json-editor" spellCheck={false} rows={17} value={lessonsText ?? JSON.stringify(data?.lessons ?? [], null, 2)} onChange={(event) => setLessonsText(event.target.value)} />
            <div className="form-actions">
              <button className="button secondary" disabled={busy} onClick={() => void saveLessons()}>Save lessons</button>
              {lessonsText !== null && <button type="button" className="button secondary" disabled={busy} onClick={() => setLessonsText(null)}>Discard JSON edits</button>}
            </div>
          </details>
        </div>
      </TabPanel>
    </>}
  </AppShell>;
}

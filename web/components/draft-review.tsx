type Match = { field: string; previous_episode?: string; previous_scene?: number; current: string;
  previous?: string; similarity: number; intentional: boolean };
type Outline = { promise: string; scenes: { scene_id: number; beat: string; source_id?: string; support?: string }[] };
type Choice = { reason: string; candidates: string[]; selected: number };
export type DraftReviewData = {
  variation_review?: Match[];
  script?: { format_outline?: Outline; opening_selection?: Choice; short_edit_note?: string;
    short_story?: { scene_id: number; narration: string }[] };
};

export function hasDraftReview(episode: DraftReviewData) {
  return !!(episode.script?.format_outline || episode.script?.opening_selection || episode.variation_review?.length);
}

export function DraftReview({ episode }: { episode: DraftReviewData }) {
  const choice = episode.script?.opening_selection;
  const outline = episode.script?.format_outline;
  const matches = episode.variation_review || [];
  if (!hasDraftReview(episode)) return null;
  return <section className="panel form-panel">
    <div className="panel-heading"><div><h2>Writing decisions</h2>
      <p>These comparisons describe the initial draft. Review the final narration and source passages before approving the preview.</p></div>
      <span className="count-chip">{matches.length} similar</span></div>
    {episode.script?.short_edit_note && <p>{episode.script.short_edit_note}</p>}
    {outline && Array.isArray(episode.script?.short_story) && <div className="subtle-panel">
      <h3>Standalone Short</h3>
      {episode.script.short_story.map((beat) => <p key={beat.scene_id}>Scene {beat.scene_id} · {beat.narration}</p>)}
    </div>}
    {outline && <div className="subtle-panel">
      <h3>Format outline</h3>
      <p>{outline.promise}</p>
      <ol>{outline.scenes.map((scene) => <li key={scene.scene_id}>{scene.beat}
        {scene.source_id && <blockquote>{scene.source_id} · {scene.support}</blockquote>}
      </li>)}</ol>
    </div>}
    {choice && <div className="subtle-panel">
      <h3>Opening selected during writing</h3><p>{choice.reason}</p>
      {choice.candidates.map((candidate, i) => <p key={i}><b>{choice.selected === i ? "Selected" : "Alternative"}</b> · {candidate}</p>)}
    </div>}
    {matches.length > 0 && <h3>Similar passages or frames</h3>}
    {matches.map((match, i) => <div className="finding" key={i}>
      <b>{match.field} · {Math.round(match.similarity * 100)}% · {match.intentional ? "Kept for series" : "Check repetition"}</b>
      <span>{match.current}</span>
      <small>{match.previous_episode || `Scene ${match.previous_scene}`} {match.previous}</small>
    </div>)}
  </section>;
}

import { assetLabel, issueLabels, type SceneVisualChecks, type VisualIssue } from "@/lib/visual-checks";

function IssueList({ items }: { items: VisualIssue[] }) {
  return <ul>{items.map((item, index) => <li key={index}><b>{issueLabels[item.kind] ?? item.kind}</b>{item.detail ? ` · ${item.detail}` : ""}</li>)}</ul>;
}

/** Prompt corrections made before the art and the image check of each new frame, for one scene. */
export function VisualChecks({ corrections, qa }: SceneVisualChecks) {
  if (!corrections.length && !qa.length) return null;
  return <div className="subtle-panel visual-checks">
    {corrections.map((row, index) => <div className="finding" key={`fix-${index}`}>
      <b>Picture prompt corrected{row.visual_id ? ` · ${row.visual_id}` : ""}</b>
      <IssueList items={row.issues} />
      <details><summary>Writer’s original prompt</summary><small>{row.original}</small></details>
    </div>)}
    {qa.map((row) => <div className={`finding ${row.verdict !== "pass" && row.action !== "regenerated" ? "warning" : ""}`} key={row.file}>
      <b>{row.asset ? `${assetLabel(row.asset)} · image check` : "Image check"} · {row.verdict === "pass" ? "passed"
        : row.verdict === "unchecked" ? "not checked" : row.action === "regenerated" ? "regenerated once" : "flagged"}
        {row.visual_id ? ` · ${row.visual_id}` : ""}</b>
      {row.problems.length > 0 && <IssueList items={row.problems} />}
      {row.action && row.action !== "regenerated" && <small>{row.action}</small>}
      {row.retry_problems && row.retry_problems.length > 0 && <small>Retry still showed: {row.retry_problems.map((item) => issueLabels[item.kind] ?? item.kind).join(", ")}</small>}
    </div>)}
  </div>;
}

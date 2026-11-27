/** Small leaf presentational atoms of the chat timeline. */

export function UserMessageBubble({ content }: { content: string }) {
  return (
    <div className="flex justify-end">
      <div className="bubble-user-soft">{content}</div>
    </div>
  );
}

export function StreamActivityRow({ label }: { label: string }) {
  return (
    <div className="flex items-center gap-2 text-xs text-muted px-2 py-1">
      <span className="inline-flex gap-1">
        <span className="activity-dot [animation-delay:0ms]" />
        <span className="activity-dot [animation-delay:150ms]" />
        <span className="activity-dot [animation-delay:300ms]" />
      </span>
      <span>{label}</span>
    </div>
  );
}

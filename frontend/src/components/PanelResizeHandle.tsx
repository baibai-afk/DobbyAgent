type PanelResizeHandleProps = {
  edge?: "left" | "right";
  variant?: "overlay" | "inline";
  onBeginResize: (clientX: number) => void;
  label?: string;
};

export function PanelResizeHandle({
  edge = "right",
  variant = "overlay",
  onBeginResize,
  label = "Drag to resize width",
}: PanelResizeHandleProps) {
  const begin = (clientX: number) => {
    onBeginResize(clientX);
  };

  if (variant === "inline") {
    return (
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label={label}
        title={label}
        className="panel-resize-handle panel-resize-handle-inline shrink-0 self-stretch cursor-col-resize touch-none"
        onMouseDown={(event) => {
          event.preventDefault();
          event.stopPropagation();
          begin(event.clientX);
        }}
        onTouchStart={(event) => {
          if (event.touches.length === 0) return;
          event.preventDefault();
          begin(event.touches[0].clientX);
        }}
      >
        <div className="panel-resize-handle-line" aria-hidden />
      </div>
    );
  }

  const positionClass =
    edge === "left"
      ? "absolute left-0 top-0 bottom-0 z-40 w-3 -translate-x-1/2"
      : "absolute right-0 top-0 bottom-0 z-40 w-3 translate-x-1/2";

  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      title={label}
      className={`panel-resize-handle ${positionClass} cursor-col-resize touch-none group`}
      onMouseDown={(event) => {
        event.preventDefault();
        event.stopPropagation();
        begin(event.clientX);
      }}
      onTouchStart={(event) => {
        if (event.touches.length === 0) return;
        begin(event.touches[0].clientX);
      }}
    >
      <div className="panel-resize-handle-line absolute inset-y-0 left-1/2 -translate-x-1/2" aria-hidden />
    </div>
  );
}
